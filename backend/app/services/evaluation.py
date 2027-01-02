"""Does a high score really mean a better chance? Only real decisions and real letters count; practice ones never do.

Each writer is judged by the score they had *before* the outcome. Scores change afterwards, and using the later one
would let the answer leak into the question.
"""
import math

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Conversation, CreatorScore, OutreachDraft, OutreachEvent, PipelineEvent
from ..pipeline import ORDER
from ..scoring import FACTORS
from .creators import active_config

BANDS = (("70 to 100", 70, 101), ("45 to 69", 45, 70), ("0 to 44", 0, 45))
POSITIVE = ("interested", "requests_meeting", "requests_info")
ENOUGH, ENOUGH_EACH = 50, 10  # before a rate is worth reading
TO_LEARN, TO_LEARN_EACH = 100, 20  # before weights are worth suggesting


def wilson(yes: int, n: int) -> dict:
    """A rate with the range it could honestly be in (95%). Three of three is not "100%"."""
    if not n:
        return {"n": 0, "yes": 0, "rate": None, "low": None, "high": None}
    z, p = 1.96, yes / n
    mid, half, d = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)), 1 + z * z / n
    return {"n": n, "yes": yes, "rate": round(100 * p, 1), "low": round(100 * max(0, mid - half) / d, 1), "high": round(100 * min(1, (mid + half) / d), 1)}


def auc(scores, hit) -> float | None:
    """How often a writer who said yes had a higher score than one who didn't. 0.5 is a coin toss, 1 is perfect."""
    x, y = np.asarray(scores, float), np.asarray(hit, bool)
    yes, no = int(y.sum()), int((~y).sum())
    if not yes or not no:
        return None
    _, group, size = np.unique(x, return_inverse=True, return_counts=True)
    rank = (np.cumsum(size) - (size - 1) / 2)[group]  # equal scores share the middle rank
    return float((rank[y].sum() - yes * (yes + 1) / 2) / (yes * no))


def fit(x, y, l2=1.0, steps=50):
    """Logistic regression by Newton's method, held back by `l2` so a few rows can't produce wild weights."""
    a = np.c_[np.ones(len(x)), x]
    w, hold = np.zeros(a.shape[1]), np.diag([1e-6] + [l2] * x.shape[1])
    for _ in range(steps):
        p = 1 / (1 + np.exp(-np.clip(a @ w, -30, 30)))
        move = np.linalg.solve((a.T * (p * (1 - p))) @ a + hold, a.T @ (p - y) + hold @ w)
        w -= move
        if np.abs(move).max() < 1e-8:
            break
    return w


def _round_to_100(w) -> list[int]:
    w = 100 * np.asarray(w) / np.sum(w)
    out = np.floor(w).astype(int)
    for k in np.argsort(out - w)[:100 - out.sum()]:
        out[k] += 1
    return out.tolist()


def suggest(x, y, now_weights: dict) -> dict | None:
    """Weights learned from real answers, and only if they order unseen writers better than today's weights do."""
    x, y, old = np.asarray(x, float), np.asarray(y, float), np.array([now_weights[k] for k in FACTORS], float)
    if len(y) < TO_LEARN or min(y.sum(), len(y) - y.sum()) < TO_LEARN_EACH:
        return None

    def learn(a, b):
        up = np.clip(fit(a, b)[1:], 0, None)  # a good sign never costs points
        if not up.sum():
            return old
        trust = len(b) / (len(b) + 200)  # with few rows, stay close to what people chose
        return trust * 100 * up / up.sum() + (1 - trust) * old
    fold = np.empty(len(y), int)
    for side in (0, 1):  # every fifth gets its share of both answers
        at = np.flatnonzero(y == side)
        fold[at] = np.arange(len(at)) % 5
    unseen = np.empty(len(y))
    for k in range(5):
        unseen[fold == k] = x[fold == k] @ learn(x[fold != k], y[fold != k])
    before, after = auc(x @ old, y), auc(unseen, y)
    if after < before + 0.02:
        return None
    return {"weights": dict(zip(FACTORS, _round_to_100(learn(x, y)))), "before": round(before, 2), "after": round(after, 2), "writers": len(y)}


def _score_before(db: Session, firsts) -> dict[int, tuple[float, list]]:
    """The newest score of each writer that is older than their moment in `firsts`."""
    q = select(CreatorScore.creator_id, CreatorScore.total, CreatorScore.breakdown).join(firsts, firsts.c.cid == CreatorScore.creator_id).where(CreatorScore.created_at <= firsts.c.at)
    return {cid: (total, parts) for cid, total, parts in db.execute(q.distinct(CreatorScore.creator_id).order_by(CreatorScore.creator_id, CreatorScore.id.desc()))}


def _table(key: str, scores: dict, hit: set) -> dict:
    rows = [(s, cid in hit) for cid, (s, _) in scores.items()]
    yes = sum(h for _, h in rows)
    enough = len(rows) >= ENOUGH and min(yes, len(rows) - yes) >= ENOUGH_EACH
    right = auc(*zip(*rows)) if enough else None
    return {"key": key, **wilson(yes, len(rows)), "enough": enough, "orders_right": round(100 * right) if right is not None else None,
            "bands": [{"band": name, **wilson(sum(h for s, h in rows if lo <= s < hi), sum(lo <= s < hi for s, _ in rows))} for name, lo, hi in BANDS]}


def evaluate(db: Session) -> dict:
    ids = lambda q: set(db.scalars(q))  # noqa: E731
    event, real = PipelineEvent, PipelineEvent.simulated.is_(False)
    # A person looked at the writer and said yes or no. Opt-outs and rules of the system are not opinions about fit.
    judged = select(event.creator_id.label("cid"), func.min(event.created_at).label("at")).where(real, event.actor_id.is_not(None), event.to_stage.in_(["qualified", "rejected"]), event.from_stage.in_(["discovered", "researching"])).group_by(event.creator_id).subquery()
    passed = ids(select(event.creator_id).where(real, event.actor_id.is_not(None), event.to_stage == "qualified"))
    drafted = select(OutreachDraft.creator_id.label("cid"), func.min(OutreachDraft.created_at).label("at")).where(OutreachDraft.kind == "initial", OutreachDraft.reviewed_by.is_not(None)).group_by(OutreachDraft.creator_id).subquery()
    practice = ids(select(OutreachEvent.creator_id).where(OutreachEvent.simulated))
    approved = ids(select(OutreachDraft.creator_id).where(OutreachDraft.kind == "initial", OutreachDraft.status.in_(["approved", "sending", "unsure", "sent", "failed"])))
    sent = select(OutreachEvent.creator_id.label("cid"), func.min(OutreachEvent.created_at).label("at")).where(OutreachEvent.event == "sent", OutreachEvent.simulated.is_(False)).group_by(OutreachEvent.creator_id).subquery()
    answer = select(Conversation.creator_id).where(Conversation.direction == "in", Conversation.simulated.is_(False))
    reached = lambda s: ids(select(event.creator_id).where(real, event.to_stage.in_([k for k, n in ORDER.items() if n >= ORDER[s] and k != "rejected"])))  # noqa: E731
    reviewed, letters, contacted = _score_before(db, judged), _score_before(db, drafted), _score_before(db, sent)
    letters = {k: v for k, v in letters.items() if k not in practice}
    positive = ids(answer.where(Conversation.category.in_(POSITIVE)))
    tables = [_table("qualified", reviewed, passed), _table("approved", letters, approved), _table("replied", contacted, ids(answer)), _table("positive", contacted, positive),
              _table("meeting", contacted, reached("meeting")), _table("onboarded", contacted, reached("onboarded"))]
    rows = [([next((p["points"] / p["max"] for p in parts if p["factor"] == k and p["max"]), 0) for k in FACTORS], cid in positive) for cid, (_, parts) in contacted.items()]
    return {"outcomes": tables, "real_letters": len(contacted), "needed": {"to_read": ENOUGH, "to_learn": TO_LEARN},
            "suggestion": suggest([r[0] for r in rows], [r[1] for r in rows], active_config(db).weights) if rows else None}
