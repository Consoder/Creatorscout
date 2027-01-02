"""Drafting, approving, sending and replies. Nothing leaves this module without a person's approval.

Email can't promise "exactly once". What this does instead: the decision to send is saved first, a letter that surely
didn't leave is tried again, and one that may have left is never repeated without a person or the mail service saying so.
"""
import random
import uuid
from datetime import timedelta

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import EVERYONE, SessionLocal, enter, one_at_a_time
from ..llm import tasks as ai
from ..models import Conversation, Creator, CreatorSource, CreatorWork, Delivery, OutreachDraft, OutreachEvent, Suppression, now
from ..normalise import COUNTRIES
from ..pipeline import ORDER, move
from . import post
from .creators import is_suppressed, latest_campaign, suppression_keys
from .notify import add_task, close_tasks, notify


class OutreachError(ValueError):
    pass


DRAFTABLE = {"initial": {"qualified", "approved"}, "followup": {"contacted"}, "reply": {"replied", "interested", "meeting", "onboarding"}}
TRIES, PAUSE = 5, 60  # tries for one letter, and seconds before the second one; four times longer before each one after that
CUT_OFF = timedelta(minutes=5)  # no try takes this long, so the server must have stopped
KEY_LASTS = timedelta(hours=23)  # Resend remembers a key for 24 hours


def default_language(c: Creator) -> str:
    local = COUNTRIES.get(c.country or "", (None, None, []))[2]
    return next((x for x in [*(y for y in c.languages if y in local), *c.languages, *local] if x in ai.T), "en")


def titles(db: Session, creator_id: int) -> list[str]:
    return list(db.scalars(select(CreatorWork.title).where(CreatorWork.creator_id == creator_id)
                           .order_by(CreatorWork.year.desc().nulls_last(), CreatorWork.id)))


def pick_work(db: Session, c: Creator, lang: str) -> CreatorWork | None:
    works = list(db.scalars(select(CreatorWork).where(CreatorWork.creator_id == c.id)))
    return max(works, key=lambda w: (lang in w.languages, len(w.title) < 70, w.year or 0, -w.id), default=None)


def generate(db: Session, c: Creator, *, language=None, kind="initial", variant=None) -> OutreachDraft:
    if is_suppressed(db, c):
        raise OutreachError("This creator opted out. No message can be drafted")
    if c.stage not in DRAFTABLE[kind]:
        raise OutreachError(f"A {kind} message needs a creator in: {', '.join(sorted(DRAFTABLE[kind]))}. {c.name} is in {c.stage}")
    lang = language or default_language(c)
    if lang not in ai.T:
        raise OutreachError("Drafts are available in English, French, German and Spanish")
    variant = variant or ("work_led" if c.id % 2 else "genre_led")  # stable split, so variants can be compared
    w = pick_work(db, c, lang)
    profile = {"name": c.name, "country": c.country, "genres": c.genres[:3], "description": c.description, "work": w.title if w else None,
               "sender": get_settings().sender_name}
    thread = [{"direction": m.direction, "body": m.body} for m in db.scalars(select(Conversation).where(Conversation.creator_id == c.id).order_by(Conversation.created_at))]
    d, by = ai.outreach(db, profile, lang, kind, variant, thread)
    evidence = [{"field": "work", "value": w.title, "url": w.url}] if w else []
    for f in ("genre", "country"):
        s = db.scalar(select(CreatorSource).where(CreatorSource.creator_id == c.id, CreatorSource.field == f).limit(1))
        if s:
            evidence.append({"field": f, "value": s.value, "url": s.url})
    camp = latest_campaign(db, c.id)
    row = OutreachDraft(creator_id=c.id, campaign_id=camp.id if camp else None, kind=kind, language=lang, variant=variant, subject=d.subject[:300], body=d.body,
                        english_subject=d.english_subject[:300], english_body=d.english_body, evidence=evidence, generated_by=by)
    db.add(row)
    db.flush()
    return row


def approve(db: Session, d: OutreachDraft, user_id: int):
    c = db.get(Creator, d.creator_id)
    if d.status != "pending":
        raise OutreachError(f"Only a pending draft can be approved. This one is {d.status}")
    if is_suppressed(db, c):
        raise OutreachError("This creator opted out")
    if d.kind == "initial" and c.stage not in DRAFTABLE["initial"]:
        raise OutreachError(f"{c.name} is no longer qualified for outreach")
    d.status, d.reviewed_by, d.reviewed_at = "approved", user_id, now()
    if c.stage == "qualified":
        move(db, c, "approved", actor_id=user_id, system=True, reason="Outreach draft approved")


def sent_today(db: Session, on_the_way=False) -> int:
    """With `on_the_way`, letters being sent now count too. Both are counted in one statement, so a letter that
    finishes in between can't slip past both counts. All workspaces count together, because they share one mailbox."""
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    sent = select(func.count(OutreachEvent.id)).where(OutreachEvent.event == "sent", OutreachEvent.created_at >= start, OutreachEvent.channel == "email").scalar_subquery()
    going = select(func.count(OutreachDraft.id)).where(OutreachDraft.status.in_(["sending", "unsure"])).scalar_subquery()
    return db.scalar(select(sent + going if on_the_way else sent), execution_options=EVERYONE)


def send(db: Session, d: OutreachDraft, user_id: int | None) -> Delivery:
    """Put one letter in the outbox and try to deliver it. In simulated mode nothing is transmitted and every row it creates says so."""
    s, real = get_settings(), post.real()
    c = db.get(Creator, d.creator_id)
    if is_suppressed(db, c):
        raise OutreachError("This creator opted out")
    if real and not c.contact_email:
        raise OutreachError(f"No public contact address is recorded for {c.name}")
    if real and c.contact_status != "verified":
        raise OutreachError(f"Nobody has confirmed the address of {c.name} yet. Check it first")
    if real:
        # Count and claim as one step, and count letters still on their way, or ten people sending at once could pass the limit.
        one_at_a_time(db, "daily-send-limit")
    if real and sent_today(db, on_the_way=True) >= s.daily_send_limit:
        raise OutreachError(f"The daily limit of {s.daily_send_limit} messages is reached")
    if d.kind == "initial" and c.stage != "approved":
        raise OutreachError(f"{c.name} is in {c.stage}, so a first message cannot be sent")
    # Claim the draft first, so two clicks cannot send it twice.
    if not db.execute(update(OutreachDraft).where(OutreachDraft.id == d.id, OutreachDraft.status == "approved").values(status="sending")).rowcount:
        raise OutreachError("Only an approved draft can be sent")
    row = Delivery(draft_id=d.id, creator_id=c.id, actor_id=user_id, key=uuid.uuid4().hex, provider=s.email_mode, address=c.contact_email if real else None)
    db.add(row)
    db.commit()  # the decision and the outbox row are saved together
    deliver(db, row)
    db.refresh(d)
    return row


def deliver(db: Session, row: Delivery):
    """One try. The row is marked `sending` and saved before the mail service is called, so after a crash we know a try was under way."""
    mine = update(Delivery).where(Delivery.id == row.id, Delivery.state == "waiting", or_(Delivery.next_try_at.is_(None), Delivery.next_try_at <= func.clock_timestamp()))
    if not db.execute(mine.values(state="sending", attempts=Delivery.attempts + 1, started_at=now(), next_try_at=None, error=None)).rowcount:
        db.rollback()
        return
    db.commit()
    db.refresh(row)
    d, c = db.get(OutreachDraft, row.draft_id), db.get(Creator, row.creator_id)
    if is_suppressed(db, c):  # they opted out while the letter was waiting
        row.state, row.address, row.error, d.status = "failed", None, "This creator opted out", "rejected"
        db.commit()
        return
    db.commit()  # gives the database connection back while the mail service takes its time
    got = problem = None
    try:
        got = None if row.provider == "simulated" else post.hand_over(row.provider, row.address, d.subject, d.body, row.key)
    except (post.NotSent, post.Unsure) as e:
        problem = e
    for x in (row, d, c):
        db.refresh(x, with_for_update=x is row)
    if row.state not in ("sending", "unsure"):  # a delivery report was quicker than we were
        db.commit()
        return
    if isinstance(problem, post.NotSent):
        e = problem
        if e.again and row.attempts < TRIES:
            row.state, row.error = "waiting", str(e)
            row.next_try_at = now() + timedelta(seconds=PAUSE * 4 ** (row.attempts - 1) * random.uniform(0.75, 1.25))
        else:
            _not_sent(db, row, d, c, str(e), e.bad_address)
    elif problem:
        _unsure(db, row, d, c, str(problem))
    else:
        _sent(db, row, d, c, got)
    db.commit()


def _sent(db: Session, row: Delivery, d: OutreachDraft, c: Creator, provider_id: str | None = None):
    real = row.provider != "simulated"
    channel = "email" if real else "simulated"
    row.state, row.provider_id, row.address, row.error, d.status = "sent", provider_id, None, None, "sent"
    db.add_all([OutreachEvent(creator_id=c.id, draft_id=d.id, event="sent", channel=channel, simulated=not real),
                Conversation(creator_id=c.id, draft_id=d.id, direction="out", channel=channel, subject=d.subject, body=d.body, simulated=not real)])
    if c.stage == "approved":
        move(db, c, "contacted", actor_id=row.actor_id, system=True, reason="Message sent", simulated=not real)
    close_tasks(db, creator_id=c.id, kind="reply" if d.kind == "reply" else "followup")
    db.flush()


def _not_sent(db: Session, row: Delivery, d: OutreachDraft, c: Creator, why: str, bad_address: bool):
    row.state, row.address, row.error, d.status = "failed", None, why, "failed"
    db.add(OutreachEvent(creator_id=c.id, draft_id=d.id, event="failed", channel="email", detail=why))
    notify(db, "not_sent", f"The letter to {c.name} was not sent", "/letters")
    if bad_address:
        _bad_address(db, c, "invalid")


def _unsure(db: Session, row: Delivery, d: OutreachDraft, c: Creator, why: str):
    row.state, row.error, d.status = "unsure", why, "unsure"
    notify(db, "unsure", f"Check if the letter to {c.name} went out", "/letters")
    add_task(db, "delivery", f"Look in the mailbox: did the letter to {c.name} go out?", c.id, due_days=1)


def _bad_address(db: Session, c: Creator, status: str):
    c.contact_status, c.contact_checked_at = status, now()
    add_task(db, "verify", f"Find the right contact for {c.name}", c.id)


def settle(db: Session, d: OutreachDraft, arrived: bool):
    """A person looked in the mailbox and knows what happened to a letter we were unsure about."""
    row = db.scalar(select(Delivery).where(Delivery.draft_id == d.id, Delivery.state == "unsure").with_for_update())
    if not row:
        raise OutreachError("Nobody is unsure about this letter")
    c = db.get(Creator, d.creator_id)
    if arrived:
        _sent(db, row, d, c)
    else:
        row.state, row.address, d.status = "failed", None, "approved"  # it can be sent again
    close_tasks(db, creator_id=c.id, kind="delivery")


def sweep_outbox(most: int = 5) -> int:
    """Delivers letters whose next try is due, and settles tries that were cut off by a crash."""
    with SessionLocal() as db:
        cut = Delivery.state == "sending", Delivery.started_at < func.clock_timestamp() - CUT_OFF
        for row in db.scalars(select(Delivery).where(*cut).with_for_update(skip_locked=True).limit(most), execution_options=EVERYONE).all():
            enter(db, row.organization_id)
            if row.provider == "simulated" or row.provider == "resend" and row.created_at > now() - KEY_LASTS:
                row.state, row.next_try_at = "waiting", now()  # asking again with the same key can't send twice
            else:
                _unsure(db, row, db.get(OutreachDraft, row.draft_id), db.get(Creator, row.creator_id), "The server stopped while this letter was being sent")
            db.flush()
        db.commit()
        due = or_(Delivery.next_try_at <= func.clock_timestamp(), and_(Delivery.next_try_at.is_(None), Delivery.created_at < func.clock_timestamp() - CUT_OFF))
        ready = db.execute(select(Delivery.id, Delivery.organization_id).where(Delivery.state == "waiting", due).order_by(Delivery.id).limit(most), execution_options=EVERYONE).all()
    for did, org in ready:
        with SessionLocal(info={"org": org}) as db:
            deliver(db, db.get(Delivery, did))
    return len(ready)


def report(db: Session, kind: str, key: str | None, provider_id: str | None, detail: str | None = None) -> bool:
    """A delivery report from the mail service. Reports can repeat or arrive out of order, so each one only moves a letter forward."""
    same = [x for x in (key and Delivery.key == key, provider_id and Delivery.provider_id == provider_id) if x is not None and x is not False and x != ""]
    row = db.scalar(select(Delivery).where(or_(*same)).with_for_update(), execution_options=EVERYONE) if same else None
    if not row:
        return False
    enter(db, row.organization_id)
    d, c = db.get(OutreachDraft, row.draft_id), db.get(Creator, row.creator_id)
    if row.state in ("sending", "unsure", "waiting"):  # the report settles what we didn't know
        _sent(db, row, d, c, provider_id)
        close_tasks(db, creator_id=c.id, kind="delivery")
    if kind == "delivered" and row.state == "sent":
        row.state = "delivered"
        db.add(OutreachEvent(creator_id=c.id, draft_id=d.id, event="delivered", channel="email"))
    elif kind == "bounced" and row.state in ("sent", "delivered"):
        row.state, row.error = "bounced", (detail or "The address refused the letter")[:300]
        db.add(OutreachEvent(creator_id=c.id, draft_id=d.id, event="bounced", channel="email", detail=row.error))
        _bad_address(db, c, "bounced")
        notify(db, "bounced", f"The letter to {c.name} came back", f"/creators/{c.id}")
    elif kind == "complained" and not c.suppressed:
        suppress(db, c, "Marked a letter as unwanted")
    return True


def suppress(db: Session, c: Creator, reason: str, *, actor_id=None, simulated=False):
    for k in suppression_keys(c):
        if not db.scalar(select(Suppression.id).where(Suppression.key == k)):
            db.add(Suppression(key=k, reason=reason))
    if c.stage != "rejected":
        move(db, c, "rejected", actor_id=actor_id, system=True, reason=reason, simulated=simulated)
    c.suppressed = True
    if c.contact_email:
        c.contact_status = "suppressed"
    db.execute(update(OutreachDraft).where(OutreachDraft.creator_id == c.id, OutreachDraft.status.in_(["pending", "approved"])).values(status="rejected", review_note=reason))
    close_tasks(db, creator_id=c.id)


def apply_category(db: Session, c: Creator, category: str, *, actor_id=None, simulated=False):
    """What each reply category does. Fixed rules, not model output."""
    kw = dict(actor_id=actor_id, simulated=simulated)
    early = ORDER[c.stage] <= ORDER["replied"]
    if category == "opt_out":
        suppress(db, c, "Asked not to be contacted", **kw)
    elif category == "not_interested":
        if c.stage != "rejected":
            move(db, c, "rejected", system=True, reason="Declined", **kw)
        close_tasks(db, creator_id=c.id)
    elif category == "interested":
        if early:
            move(db, c, "interested", system=True, reason="Reply classified as interested", **kw)
        notify(db, "interested", f"{c.name} is interested", f"/conversations?creator={c.id}")
        add_task(db, "reply", f"Reply to {c.name}", c.id, due_days=1)
    elif category == "requests_info":
        add_task(db, "reply", f"Answer questions from {c.name}", c.id, due_days=1)
    elif category == "requests_meeting":  # the stage moves when a person confirms the meeting
        if early:
            move(db, c, "interested", system=True, reason="Asked for a meeting", **kw)
        add_task(db, "meeting", f"Schedule a meeting with {c.name}", c.id, due_days=1)
    elif category == "wrong_contact":
        add_task(db, "verify", f"Find the right contact for {c.name}", c.id)
    else:
        add_task(db, "reply", f"Read the reply from {c.name}", c.id, due_days=1)


def record_reply(db: Session, c: Creator, body: str, *, subject=None, simulated=False, actor_id=None) -> Conversation:
    for row in db.scalars(select(Delivery).where(Delivery.creator_id == c.id, Delivery.state == "unsure")).all():
        settle(db, db.get(OutreachDraft, row.draft_id), arrived=True)  # they answered it, so it arrived
    if not db.scalar(select(OutreachEvent.id).where(OutreachEvent.creator_id == c.id, OutreachEvent.event == "sent").limit(1)):
        raise OutreachError("No message has been sent to this creator, so there is nothing to reply to")
    res, by = ai.classify_reply(db, body)
    draft = db.scalar(select(OutreachDraft.id).where(OutreachDraft.creator_id == c.id, OutreachDraft.status == "sent").order_by(OutreachDraft.id.desc()).limit(1))
    m = Conversation(creator_id=c.id, draft_id=draft, direction="in", channel="simulated" if simulated else "email", subject=subject, body=body, english=res.english or None,
                     category=res.category, sentiment=res.sentiment, rationale=res.rationale, classified_by=by, simulated=simulated)
    db.add_all([m, OutreachEvent(creator_id=c.id, draft_id=draft, event="replied", channel=m.channel, simulated=simulated)])
    if c.stage == "contacted":
        move(db, c, "replied", actor_id=actor_id, system=True, reason="Reply received", simulated=simulated)
    close_tasks(db, creator_id=c.id, kind="followup")
    apply_category(db, c, res.category, actor_id=actor_id, simulated=simulated)
    db.flush()
    return m


def queue_followups(db: Session) -> int:
    """Creators still waiting for an answer after FOLLOWUP_DAYS, up to MAX_FOLLOWUPS times."""
    s = get_settings()
    n = 0
    sent = select(OutreachEvent.creator_id.label("id")).where(OutreachEvent.event == "sent").group_by(OutreachEvent.creator_id).having(
        func.max(OutreachEvent.created_at) < now() - timedelta(days=s.followup_days), func.count() <= s.max_followups).subquery()
    waiting = exists().where(OutreachDraft.creator_id == Creator.id, OutreachDraft.kind == "followup", OutreachDraft.status.in_(["pending", "approved"]))
    for c in db.scalars(select(Creator).join(sent, sent.c.id == Creator.id).where(Creator.stage == "contacted", Creator.suppressed.is_(False), or_(Creator.contact_status.is_(None), Creator.contact_status.not_in(["bounced", "invalid"])), ~waiting).order_by(Creator.id)).all():
        generate(db, c, kind="followup")
        add_task(db, "followup", f"Review the follow-up to {c.name}", c.id)
        n += 1
    return n
