import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..llm import tasks as ai
from ..models import CommunityMembership, CommunityMessage, Creator, now
from ..normalise import strip_accents
from .notify import add_task, close_tasks, notify

GUIDANCE = json.loads((Path(__file__).parent.parent / "guidance.json").read_text("utf-8"))


def retrieve_guidance(body: str, k: int = 2) -> list[dict]:
    plain = strip_accents(body).lower()
    scored = sorted(((sum(w in plain for w in g["keywords"]), n) for n, g in enumerate(GUIDANCE)), key=lambda x: (-x[0], x[1]))
    return [{"title": GUIDANCE[n]["title"], "text": GUIDANCE[n]["text"]} for s, n in scored[:k] if s]


def ingest_message(db: Session, *, platform: str, external_id: str, handle: str, body: str, channel=None, posted_at=None, simulated=False, use_ai=True) -> tuple[CommunityMessage, bool]:
    old = db.scalar(select(CommunityMessage).where(CommunityMessage.platform == platform, CommunityMessage.external_id == external_id))
    if old:
        return old, False
    creator_id = db.scalar(select(CommunityMembership.creator_id).where(CommunityMembership.platform == platform, func.lower(CommunityMembership.handle) == handle.lower()))
    guidance = retrieve_guidance(body)
    res, by = ai.classify_community(db, body, guidance, use_ai)
    m = CommunityMessage(platform=platform, external_id=external_id, handle=handle, body=body, channel=channel, creator_id=creator_id, posted_at=posted_at or now(),
                         category=res.category, needs_response=res.needs_response, suggestion=res.suggestion or None, guidance=guidance if res.category == "writing_support" else [], classified_by=by,
                         status="open" if res.needs_response else "resolved", simulated=simulated)
    db.add(m)
    db.flush()
    if res.needs_response:
        add_task(db, "community", f"Answer {handle} on {platform.title()}", creator_id, message_id=m.id, due_days=1)
    return m, True


def respond(db: Session, m: CommunityMessage, text: str):
    """Records the answer a team member posted. CreatorScout does not post to communities itself."""
    m.response, m.responded_at, m.status = text, now(), "answered"


def resolve(db: Session, m: CommunityMessage):
    m.status = "resolved"
    close_tasks(db, message_id=m.id)


def alert_unanswered(db: Session, hours: int = 24) -> int:
    rows = list(db.scalars(select(CommunityMessage).where(CommunityMessage.status == "open", CommunityMessage.needs_response,
                                                          CommunityMessage.posted_at < now() - timedelta(hours=hours))))
    for m in rows:
        notify(db, "unanswered", f"{m.handle} has waited over {hours} hours for an answer", "/community", f"unanswered:{m.id}")
    return len(rows)


def engagement(db: Session) -> list[dict]:
    """Onboarded creators, quietest first."""
    last = select(func.max(CommunityMessage.posted_at)).where(CommunityMessage.creator_id == Creator.id).scalar_subquery()
    count = select(func.count(CommunityMessage.id)).where(CommunityMessage.creator_id == Creator.id).scalar_subquery()
    rows = db.execute(select(Creator.id, Creator.name, Creator.stage, last, count).where(Creator.stage.in_(["onboarding", "onboarded", "active"]))
                      .order_by(last.asc().nulls_first())).all()
    return [{"id": r[0], "name": r[1], "stage": r[2], "last_message_at": r[3], "messages": r[4]} for r in rows]
