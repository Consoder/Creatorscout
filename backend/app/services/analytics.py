"""Every number here is counted from stored events at request time."""
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import Numeric, case, cast, func, select
from sqlalchemy.orm import Session

from ..llm import tasks as ai
from ..models import (CampaignCreator, CommunityMessage, Conversation, Creator, CreatorWork, LLMCall, OutreachDraft, OutreachEvent, PipelineEvent, Report, Task, User, now)
from ..pipeline import ORDER

FUNNEL = ["discovered", "researching", "qualified", "approved", "contacted", "replied", "interested", "meeting", "onboarding", "onboarded"]


def _mine(q, campaign_id=None):
    """Limit a query over creators to the living records, and to one campaign if asked."""
    q = q.where(Creator.merged_into_id.is_(None))
    return q.join(CampaignCreator, (CampaignCreator.creator_id == Creator.id) & (CampaignCreator.campaign_id == campaign_id)) if campaign_id else q


def _reach(campaign_id=None):
    """One row for each creator: the furthest stage reached at all, through simulated events, and through real ones."""
    rank = case({s: n for s, n in ORDER.items() if s != "rejected"}, value=PipelineEvent.to_stage)
    return _mine(select(Creator.id.label("id"), func.coalesce(func.max(rank), 0).label("far"), func.coalesce(func.max(rank).filter(PipelineEvent.simulated), -1).label("sim"),
                        func.coalesce(func.max(rank).filter(PipelineEvent.simulated.is_(False)), -1).label("real"))
                 .select_from(Creator).outerjoin(PipelineEvent, PipelineEvent.creator_id == Creator.id), campaign_id).group_by(Creator.id).subquery()


def _rate(a, b):
    return round(100 * a / b, 1) if b else None


def funnel(db: Session, campaign_id=None) -> list[dict]:
    """Creators who reached at least each stage. Someone who skipped 'meeting' still counts as having passed it.

    The database returns a small histogram (how many creators share the same furthest stages), however many creators
    there are. "Reached at least this stage" is then a running total from the far end."""
    r = _reach(campaign_id)
    size = len(ORDER) + 1
    far, sim = [0] * size, [0] * size
    for f, s, real, n in db.execute(select(r.c.far, r.c.sim, r.c.real, func.count()).group_by(r.c.far, r.c.sim, r.c.real)):
        far[f] += n
        if s > real:  # simulated events alone took them from `real` + 1 to `s`
            sim[s] += n
            if real >= 0:
                sim[real] -= n
    for k in range(size - 2, -1, -1):
        far[k] += far[k + 1]
        sim[k] += sim[k + 1]
    out, prev = [], None
    for s in FUNNEL:
        n = far[ORDER[s]]
        out.append({"stage": s, "count": n, "simulated": sim[ORDER[s]], "from_previous": _rate(n, prev) if prev is not None else None})
        prev = n
    return out


def home(db: Session) -> dict:
    """What is waiting in each of the four jobs."""
    found, waiting = db.execute(_mine(select(func.count(), func.count().filter(Creator.stage == "researching", Creator.priority.in_(["high", "medium", "low"]))).select_from(Creator))).one()
    last = select(Conversation.direction, Conversation.simulated).distinct(Conversation.creator_id).order_by(Conversation.creator_id, Conversation.id.desc()).subquery()
    replies, simulated = db.execute(select(func.count().filter(last.c.direction == "in"), func.coalesce(func.bool_or(last.c.simulated), False))).one()
    return {"found": found, "waiting": waiting, "drafts": db.scalar(select(func.count(OutreachDraft.id)).where(OutreachDraft.status == "pending")), "replies": replies, "simulated": simulated}


def overview(db: Session, campaign_id=None) -> dict:
    f = {x["stage"]: x for x in funnel(db, campaign_id)}
    total, researched, reviewing = db.execute(_mine(select(func.count(), func.count().filter(Creator.research_status == "enriched"), func.count().filter(Creator.stage == "researching")).select_from(Creator), campaign_id)).one()
    day = func.date(func.timezone("UTC", Creator.created_at))
    found = {d.isoformat(): n for d, n in db.execute(_mine(select(day, func.count()).select_from(Creator), campaign_id).where(Creator.created_at >= now() - timedelta(days=31)).group_by(day))}
    days = [(now() - timedelta(days=n)).date().isoformat() for n in range(29, -1, -1)]
    who = func.count(func.distinct(OutreachEvent.creator_id))
    sent, replies, sim_sent, sim_replies = db.execute(_mine(select(
        func.count().filter(OutreachEvent.event == "sent"), who.filter(OutreachEvent.event == "replied"),
        func.count().filter(OutreachEvent.event == "sent", OutreachEvent.simulated), who.filter(OutreachEvent.event == "replied", OutreachEvent.simulated))
        .select_from(OutreachEvent).join(Creator, Creator.id == OutreachEvent.creator_id), campaign_id)).one()
    open_tasks, overdue = db.execute(select(func.count(), func.count().filter(Task.due_at < now())).select_from(Task).where(Task.status == "open")).one()
    return {
        "metrics": {
            "discovered": total, "researched": researched, "qualified": f["qualified"]["count"], "approved": f["approved"]["count"], "sent": sent, "replies": replies,
            "interested": f["interested"]["count"], "meetings": f["meeting"]["count"], "onboarded": f["onboarded"]["count"],
        },
        "simulated": {"sent": sim_sent, "replies": sim_replies},
        "priorities": {p or "unscored": n for p, n in db.execute(_mine(select(Creator.priority, func.count()).select_from(Creator), campaign_id).group_by(Creator.priority))},
        "discovered_by_day": [{"day": d, "count": found.get(d, 0)} for d in days],
        "funnel": list(f.values()),
        "queues": {
            "pending_drafts": db.scalar(select(func.count(OutreachDraft.id)).where(OutreachDraft.status == "pending")),
            "to_review": reviewing, "open_tasks": open_tasks, "overdue_tasks": overdue,
            "unanswered": db.scalar(select(func.count(CommunityMessage.id)).where(CommunityMessage.status == "open")),
        },
    }


def breakdown(db: Session, campaign_id=None) -> dict:
    """One pass over the creators gives a small cube (country x source x first two genres). The three tables are sums of it."""
    r = _reach(campaign_id)
    did = select(OutreachEvent.creator_id.label("id"), func.bool_or(OutreachEvent.event == "sent").label("sent"), func.bool_or(OutreachEvent.event == "replied").label("replied")).group_by(OutreachEvent.creator_id).subquery()
    country, source = func.coalesce(func.nullif(Creator.country, ""), "unknown"), Creator.first_source
    first, second = Creator.genres.op("->>")(0), Creator.genres.op("->>")(1)
    cube = db.execute(select(country, source, first, second, func.count(), func.count().filter(r.c.far >= ORDER["qualified"]), func.count().filter(did.c.sent), func.count().filter(did.c.sent, did.c.replied),
                             func.coalesce(func.sum(cast(Creator.fit_score, Numeric(9, 1))), 0), func.count(Creator.fit_score))
                      .select_from(Creator).join(r, r.c.id == Creator.id).outerjoin(did, did.c.id == Creator.id).group_by(country, source, first, second)).all()

    def group(keys):
        g = defaultdict(lambda: [0] * 6)
        for *where, n, good, sent, replied, points, scored in cube:
            for k in keys(*where):
                g[k] = [a + b for a, b in zip(g[k], (n, good, sent, replied, points, scored))]
        rows = [{"key": k, "discovered": n, "qualified": good, "qualified_rate": _rate(good, n), "contacted": sent, "replied": replied, "reply_rate": _rate(replied, sent),
                 "average_score": float(round(points / scored, 1)) if scored else None} for k, (n, good, sent, replied, points, scored) in g.items()]
        return sorted(rows, key=lambda x: (-x["qualified"], -x["discovered"], x["key"]))

    # A creator counts under both of their first two genres.
    return {"country": group(lambda c, s, a, b: [c]), "genre": group(lambda c, s, a, b: [a or "unknown"] + ([b] if b else [])), "source": group(lambda c, s, a, b: [s])}


def experiments(db: Session) -> list[dict]:
    """First-message performance by variant and language. Each creator counts once."""
    replied, positive = set(), set()
    for cid, cat in db.execute(select(Conversation.creator_id, Conversation.category).where(Conversation.direction == "in")):
        replied.add(cid)
        if cat in ("interested", "requests_meeting", "requests_info"):
            positive.add(cid)
    g = defaultdict(set)
    for v, lang, cid in db.execute(select(OutreachDraft.variant, OutreachDraft.language, OutreachDraft.creator_id).where(OutreachDraft.status == "sent", OutreachDraft.kind == "initial")):
        g[(v, lang)].add(cid)
    return [{"variant": v, "language": lang, "sent": len(ids), "replied": len(ids & replied), "positive": len(ids & positive), "reply_rate": _rate(len(ids & replied), len(ids)),
             "enough_data": len(ids) >= 30} for (v, lang), ids in sorted(g.items())]


def durations(db: Session, campaign_id=None) -> dict:
    """Median days between one step and the next, and from the first step to joining."""
    mine = _mine(select(Creator.id), campaign_id).subquery()
    order = dict(partition_by=PipelineEvent.creator_id, order_by=(PipelineEvent.created_at, PipelineEvent.id))
    days = lambda a, b: func.extract("epoch", b - a) / 86400.0  # noqa: E731
    step = select(PipelineEvent.to_stage.label("stage"), days(PipelineEvent.created_at, func.lead(PipelineEvent.created_at).over(**order)).label("days")).join(mine, mine.c.id == PipelineEvent.creator_id).subquery()
    half = lambda x: func.percentile_cont(0.5).within_group(x)  # noqa: E731
    steps = db.execute(select(step.c.stage, half(step.c.days), func.count()).where(step.c.days.is_not(None)).group_by(step.c.stage)).all()
    whole = select(days(func.min(PipelineEvent.created_at), func.min(PipelineEvent.created_at).filter(PipelineEvent.to_stage == "onboarded")).label("days")).join(mine, mine.c.id == PipelineEvent.creator_id).group_by(PipelineEvent.creator_id).subquery()
    total, joined = db.execute(select(half(whole.c.days), func.count(whole.c.days))).one()
    return {"stages": [{"stage": s, "median_days": round(float(d), 1), "moves": n} for s, d, n in sorted(steps, key=lambda x: ORDER[x[0]])],
            "onboarding_median_days": round(float(total), 1) if joined else None, "onboarded": joined}


def bottleneck(rows: list[dict]) -> dict | None:
    steps = [(r["from_previous"], p["stage"], r["stage"], p["count"]) for p, r in zip(rows, rows[1:]) if r["from_previous"] is not None and p["count"] >= 5 and r["count"] < p["count"]]
    if not steps:
        return None
    rate, a, b, n = min(steps)
    return {"from": a, "to": b, "rate": rate, "waiting": n}


def workload(db: Session) -> list[dict]:
    week = now() - timedelta(days=7)
    tasks = {u: rest for u, *rest in db.execute(select(Task.assignee_id, func.count().filter(Task.status == "open"), func.count().filter(Task.status == "open", Task.due_at < now()),
                                                       func.count().filter(Task.status == "done", Task.completed_at >= week)).group_by(Task.assignee_id))}
    reviews = dict(db.execute(select(OutreachDraft.reviewed_by, func.count()).group_by(OutreachDraft.reviewed_by)).all())
    return [{"id": u.id, "name": u.name, "role": u.role, **dict(zip(("open", "overdue", "done_7_days"), tasks.get(u.id, (0, 0, 0)))), "reviews": reviews.get(u.id, 0)}
            for u in db.scalars(select(User).where(User.active).order_by(User.name))]


def ai_usage(db: Session) -> list[dict]:
    rows = db.execute(select(LLMCall.task, LLMCall.model, func.count(), func.sum(LLMCall.input_tokens), func.sum(LLMCall.output_tokens), func.sum(LLMCall.cost_usd),
                             func.avg(LLMCall.latency_ms), func.count().filter(LLMCall.ok.is_(False))).group_by(LLMCall.task, LLMCall.model)).all()
    return [dict(zip(("task", "model", "calls", "input_tokens", "output_tokens", "cost_usd", "latency_ms", "failures"), r)) for r in rows]


def data_quality(db: Session) -> dict:
    full = lambda f: func.count().filter(f.is_not(None), f != "")  # noqa: E731
    some = lambda f: func.count().filter(func.json_array_length(f) > 0)  # noqa: E731
    n, enriched, country, website, language, genre = db.execute(_mine(select(
        func.count(), func.count().filter(Creator.research_status == "enriched"), full(Creator.country), full(Creator.website), some(Creator.languages), some(Creator.genres)).select_from(Creator))).one()
    claim = _mine(select(func.json_array_elements(Creator.research.op("->")("claims")).label("c")).where(func.json_typeof(Creator.research.op("->")("claims")) == "array")).subquery()
    fact = claim.c.c.op("->>")("kind") == "fact"
    claims, facts, proved = db.execute(select(func.count(), func.count().filter(fact), func.count().filter(fact, func.json_array_length(claim.c.c.op("->")("evidence_ids")) > 0)).select_from(claim)).one()
    return {"creators": n, "enriched": enriched, "with_country": country, "with_language": language, "with_genre": genre, "with_works": db.scalar(select(func.count(func.distinct(CreatorWork.creator_id)))),
            "with_website": website, "facts": facts, "facts_with_evidence": proved, "inferences": claims - facts}


def build_report(db: Session, period: str, today: datetime | None = None) -> Report:
    """Idempotent: one report per period start."""
    end = (today or now()).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=1 if period == "daily" else 7)
    key = start.date().isoformat()
    old = db.scalar(select(Report).where(Report.period == period, Report.starts_on == key))
    if old:
        return old
    span = lambda m: (m.created_at >= start, m.created_at < end)
    moves = {s: n for s, n in db.execute(select(PipelineEvent.to_stage, func.count(func.distinct(PipelineEvent.creator_id))).where(*span(PipelineEvent)).group_by(PipelineEvent.to_stage))}
    sent, sim = db.execute(select(func.count(), func.count().filter(OutreachEvent.simulated)).where(OutreachEvent.event == "sent", *span(OutreachEvent))).one()
    rows = funnel(db)
    data = {"from": key, "to": end.date().isoformat(), "entered_stage": moves, "messages_sent": sent, "messages_simulated": sim, "bottleneck": bottleneck(rows), "funnel": rows,
            "top_countries": breakdown(db)["country"][:5]}
    b = data["bottleneck"]
    text = (f"From {key} to {data['to']}: {moves.get('discovered', 0)} creators discovered, {moves.get('qualified', 0)} qualified, {sent} messages recorded"
            + (f" ({sim} simulated)" if sim else "") + f", {moves.get('replied', 0)} replies and {moves.get('onboarded', 0)} onboarded."
            + (f" The largest drop-off overall is {b['from']} to {b['to']}, where {b['rate']}% continue." if b else ""))
    story, by = ai.report_narrative(db, data, text)
    r = Report(period=period, starts_on=key, data=data, narrative=story, generated_by=by)
    db.add(r)
    db.flush()
    return r
