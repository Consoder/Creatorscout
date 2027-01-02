import json
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..llm import tasks as ai
from ..models import Conversation, Creator, CreatorWork, Delivery, OutreachDraft, User, now
from ..once import Once
from ..schemas import CategoryIn, DraftIn, DraftPatch, Note, ReplyIn, SettleIn
from ..security import Manager, Member, Viewer, audit, person_limit, rate_limit
from ..services import outreach as svc, post
from .common import Page, creator_brief, get_or_404, row

router = APIRouter(tags=["outreach"], route_class=Once)


def last_tries(db: Session, ids: list[int]) -> dict[int, dict]:
    newest = select(Delivery).where(Delivery.draft_id.in_(ids)).distinct(Delivery.draft_id).order_by(Delivery.draft_id, Delivery.id.desc())
    return {x.draft_id: {"state": x.state, "attempts": x.attempts, "next_try_at": x.next_try_at, "error": x.error, "provider": x.provider, "message_id": x.key} for x in db.scalars(newest)}


def view(db: Session, d: OutreachDraft, titles: list[str] | None = None, tries: dict | None = None):
    c = db.get(Creator, d.creator_id)
    return {**row(d), "creator": creator_brief(c), "has_contact": bool(c.contact_email), "delivery": (last_tries(db, [d.id]) if tries is None else tries).get(d.id),
            "warnings": ai.draft_warnings(d.subject, d.body, None if d.translation_stale else d.english_body, {"name": c.name}, svc.titles(db, c.id) if titles is None else titles)}


@router.get("/outreach/status")
def status(user: User = Viewer, db: Session = Depends(get_db)):
    s = get_settings()
    return {"mode": s.email_mode, "daily_limit": s.daily_send_limit, "sent_today": svc.sent_today(db)}


@router.get("/drafts")
def index(status: str | None = None, cut=Depends(Page(300, 500)), user: User = Viewer, db: Session = Depends(get_db)):
    q = select(OutreachDraft).order_by(OutreachDraft.id.desc())
    drafts = db.scalars(cut(db, q.where(OutreachDraft.status == status) if status else q)).all()
    # Load the authors and their titles in two queries, not two per draft.
    ids, titles = {d.creator_id for d in drafts}, defaultdict(list)
    held = db.scalars(select(Creator).where(Creator.id.in_(ids))).all()  # noqa: F841 - keeps them in the session for view()
    for cid, title in db.execute(select(CreatorWork.creator_id, CreatorWork.title).where(CreatorWork.creator_id.in_(ids)).order_by(CreatorWork.year.desc().nulls_last(), CreatorWork.id)):
        titles[cid].append(title)
    tries = last_tries(db, [d.id for d in drafts])
    return [view(db, d, titles[d.creator_id], tries) for d in drafts]


@router.post("/drafts", status_code=201, dependencies=[person_limit("draft", 20, 60)])
def create(body: DraftIn, user: User = Member, db: Session = Depends(get_db)):
    c = get_or_404(db, Creator, body.creator_id, "Creator")
    d = svc.generate(db, c, language=body.language, kind=body.kind, variant=body.variant)
    audit(db, user, "draft.create", "draft", d.id, creator=c.id, language=d.language)
    db.commit()
    return view(db, d)


@router.put("/drafts/{did}")
def edit(did: int, body: DraftPatch, user: User = Member, db: Session = Depends(get_db)):
    d = get_or_404(db, OutreachDraft, did, "Draft")
    if d.status not in ("pending", "approved"):
        raise HTTPException(409, f"A draft that is {d.status} can't be edited")
    if (d.subject, d.body) != (body.subject, body.body):
        d.subject, d.body, d.translation_stale = body.subject, body.body, True
        d.status, d.reviewed_by, d.reviewed_at = "pending", None, None  # approval covers the exact text that was read
        if "edited" not in d.generated_by:
            d.generated_by += ", edited"
        audit(db, user, "draft.edit", "draft", did)
    db.commit()
    return view(db, d)


@router.post("/drafts/{did}/approve")
def approve(did: int, user: User = Manager, db: Session = Depends(get_db)):
    d = get_or_404(db, OutreachDraft, did, "Draft")
    svc.approve(db, d, user.id)
    audit(db, user, "draft.approve", "draft", did)
    db.commit()
    return view(db, d)


@router.post("/drafts/{did}/reject")
def reject(did: int, body: Note, user: User = Manager, db: Session = Depends(get_db)):
    d = get_or_404(db, OutreachDraft, did, "Draft")
    if d.status not in ("pending", "approved", "failed"):
        raise HTTPException(409, f"A draft that is {d.status} can't be rejected")
    d.status, d.review_note, d.reviewed_by, d.reviewed_at = "rejected", body.note, user.id, now()
    audit(db, user, "draft.reject", "draft", did, note=body.note)
    db.commit()
    return view(db, d)


@router.post("/drafts/{did}/send", dependencies=[person_limit("send", 30, 60)])
def send(did: int, user: User = Manager, db: Session = Depends(get_db)):
    d = get_or_404(db, OutreachDraft, did, "Draft")
    audit(db, user, "draft.send", "draft", did, mode=get_settings().email_mode)
    svc.send(db, d, user.id)
    db.commit()
    return view(db, d)


@router.post("/drafts/{did}/settle")
def settle(did: int, body: SettleIn, user: User = Manager, db: Session = Depends(get_db)):
    """For a letter that may or may not have gone out: a person looked, and says which."""
    d = get_or_404(db, OutreachDraft, did, "Draft")
    svc.settle(db, d, body.arrived)
    audit(db, user, "draft.settle", "draft", did, arrived=body.arrived)
    db.commit()
    return view(db, d)


async def raw(request: Request) -> bytes:
    return await request.body()


@router.post("/mail/reports", status_code=204, dependencies=[rate_limit("mail-reports", 600, 60)])
def mail_report(request: Request, body: bytes = Depends(raw), db: Session = Depends(get_db)):
    """Delivery reports from the mail service, proved by their signature."""
    secret, h = get_settings().resend_webhook_secret, request.headers
    if not secret or not post.signed(secret, body, h.get("svix-id", ""), h.get("svix-timestamp", ""), h.get("svix-signature", "")):
        raise HTTPException(401, "This report is not signed by the mail service")
    x = json.loads(body)
    data, tags = x.get("data") or {}, (x.get("data") or {}).get("tags") or {}
    kind = {"email.delivered": "delivered", "email.bounced": "bounced", "email.complained": "complained"}.get(x.get("type"))
    if kind:
        svc.report(db, kind, tags.get("delivery") if isinstance(tags, dict) else None, data.get("email_id"), (data.get("bounce") or {}).get("message"))
        db.commit()


def in_english(m: Conversation, d: OutreachDraft | None) -> tuple[str | None, str | None]:
    """Subject and body in English. Ours come from the letter that was approved, unless it was edited after it was translated."""
    if m.direction == "in":
        return None, m.english
    if not d or d.language == "en":
        return m.subject, m.body if d else m.english
    return (None, m.english) if d.translation_stale or not d.english_body else (d.english_subject, d.english_body)


def said(m: Conversation, d: OutreachDraft | None) -> dict:
    subject, body = in_english(m, d)
    return {**row(m), "english": body, "english_subject": subject}


def to_english(db: Session, *texts: str) -> list[str]:
    out = [ai.translate(db, t, "en") for t in texts]
    db.commit()
    if not all(out):
        raise HTTPException(409, "The translator is not available right now. Try again in a minute")
    return out


@router.post("/conversations/messages/{mid}/translate", dependencies=[person_limit("translate", 20, 60)])
def translate_message(mid: int, user: User = Member, db: Session = Depends(get_db)):
    m = get_or_404(db, Conversation, mid, "Message")
    if not m.english:
        m.english = to_english(db, m.body)[0]
        db.commit()
    return row(m)


@router.post("/drafts/{did}/translate", dependencies=[person_limit("translate", 20, 60)])
def translate_draft(did: int, user: User = Member, db: Session = Depends(get_db)):
    """English for a letter that has none, or whose English is from before the last edit."""
    d = get_or_404(db, OutreachDraft, did, "Draft")
    if d.language != "en" and (d.translation_stale or not d.english_body):
        before = (d.subject, d.body)
        subject, body = to_english(db, *before)
        db.refresh(d)
        if (d.subject, d.body) != before:
            raise HTTPException(409, "The letter was edited while it was being translated. Try again")
        d.english_subject, d.english_body, d.translation_stale = subject[:300], body, False
        db.commit()
    return view(db, d)


@router.get("/conversations")
def threads(cut=Depends(Page(300, 1000)), user: User = Viewer, db: Session = Depends(get_db)):
    """The newest message of each conversation, newest first."""
    last = select(Conversation.creator_id, func.max(Conversation.id).label("mid")).group_by(Conversation.creator_id).subquery()
    rows = db.execute(cut(db, select(Creator, Conversation).join(last, last.c.creator_id == Creator.id).join(Conversation, Conversation.id == last.c.mid).order_by(Conversation.created_at.desc(), Conversation.id.desc())))
    return [{"creator": creator_brief(c), "last": row(m)} for c, m in rows]


@router.get("/conversations/{cid}")
def thread(cid: int, user: User = Viewer, db: Session = Depends(get_db)):
    c = get_or_404(db, Creator, cid, "Creator")
    return {"creator": creator_brief(c), "messages": [said(m, d) for m, d in db.execute(
        select(Conversation, OutreachDraft).outerjoin(OutreachDraft, OutreachDraft.id == Conversation.draft_id).where(Conversation.creator_id == cid).order_by(Conversation.created_at, Conversation.id))]}


@router.post("/conversations/reply", status_code=201, dependencies=[person_limit("reply", 30, 60)])
def reply(body: ReplyIn, user: User = Member, db: Session = Depends(get_db)):
    c = get_or_404(db, Creator, body.creator_id, "Creator")
    m = svc.record_reply(db, c, body.body, subject=body.subject, simulated=body.simulated, actor_id=user.id)
    audit(db, user, "reply.record", "creator", c.id, category=m.category, simulated=m.simulated)
    db.commit()
    return row(m)


@router.post("/conversations/messages/{mid}/category")
def recategorise(mid: int, body: CategoryIn, user: User = Member, db: Session = Depends(get_db)):
    m = get_or_404(db, Conversation, mid, "Message")
    if m.direction != "in":
        raise HTTPException(409, "Only replies have a category")
    before, m.category, m.classified_by, m.rationale = m.category, body.category, f"person:{user.name}", "Set by a team member"
    svc.apply_category(db, db.get(Creator, m.creator_id), body.category, actor_id=user.id, simulated=m.simulated)
    audit(db, user, "reply.recategorise", "creator", m.creator_id, before=before, after=body.category)
    db.commit()
    return row(m)
