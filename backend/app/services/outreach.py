"""Drafting, approving, sending and replies. Nothing leaves this module without a person's approval."""
import smtplib
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy import exists, func, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import EVERYONE, one_at_a_time
from ..llm import tasks as ai
from ..models import Conversation, Creator, CreatorSource, CreatorWork, OutreachDraft, OutreachEvent, Suppression, now
from ..normalise import COUNTRIES
from ..pipeline import ORDER, move
from .creators import is_suppressed, latest_campaign, suppression_keys
from .notify import add_task, close_tasks, notify


class OutreachError(ValueError):
    pass


DRAFTABLE = {"initial": {"qualified", "approved"}, "followup": {"contacted"}, "reply": {"replied", "interested", "meeting", "onboarding"}}
MAX_BOUNCE = 300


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
    going = select(func.count(OutreachDraft.id)).where(OutreachDraft.status == "sending").scalar_subquery()
    return db.scalar(select(sent + going if on_the_way else sent), execution_options=EVERYONE)


def _smtp(to: str, subject: str, body: str):
    s = get_settings()
    if not (s.smtp_host and s.smtp_from):
        raise OutreachError("Email is not connected. Set the SMTP settings first")
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = s.smtp_from, to, subject.replace("\n", " ")
    m["List-Unsubscribe"] = f"<mailto:{s.smtp_from}?subject=unsubscribe>"
    m.set_content(body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as srv:
        srv.starttls()
        if s.smtp_user:
            srv.login(s.smtp_user, s.smtp_password)
        srv.send_message(m)


def send(db: Session, d: OutreachDraft, user_id: int | None) -> OutreachEvent:
    """One message, once. In simulated mode nothing is transmitted and every row it creates says so."""
    s = get_settings()
    real = s.email_mode == "smtp"
    c = db.get(Creator, d.creator_id)
    if is_suppressed(db, c):
        raise OutreachError("This creator opted out")
    if real and not c.contact_email:
        raise OutreachError(f"No public contact address is recorded for {c.name}")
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
    db.commit()
    db.refresh(d)
    channel = "email" if real else "simulated"
    if real:
        try:
            _smtp(c.contact_email, d.subject, d.body)
        except (OSError, smtplib.SMTPException, OutreachError) as e:
            d.status = "failed"
            db.add(OutreachEvent(creator_id=c.id, draft_id=d.id, event="failed", channel=channel, detail=str(e)[:MAX_BOUNCE]))
            db.commit()
            raise OutreachError(f"The message was not sent: {str(e)[:MAX_BOUNCE]}")
    d.status = "sent"
    ev = OutreachEvent(creator_id=c.id, draft_id=d.id, event="sent", channel=channel, simulated=not real)
    db.add_all([ev, Conversation(creator_id=c.id, draft_id=d.id, direction="out", channel=channel, subject=d.subject, body=d.body, simulated=not real)])
    if c.stage == "approved":
        move(db, c, "contacted", actor_id=user_id, system=True, reason="Message sent", simulated=not real)
    close_tasks(db, creator_id=c.id, kind="reply" if d.kind == "reply" else "followup")
    db.flush()
    return ev


def suppress(db: Session, c: Creator, reason: str, *, actor_id=None, simulated=False):
    for k in suppression_keys(c):
        if not db.scalar(select(Suppression.id).where(Suppression.key == k)):
            db.add(Suppression(key=k, reason=reason))
    if c.stage != "rejected":
        move(db, c, "rejected", actor_id=actor_id, system=True, reason=reason, simulated=simulated)
    c.suppressed = True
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
    for c in db.scalars(select(Creator).join(sent, sent.c.id == Creator.id).where(Creator.stage == "contacted", Creator.suppressed.is_(False), ~waiting).order_by(Creator.id)).all():
        generate(db, c, kind="followup")
        add_task(db, "followup", f"Review the follow-up to {c.name}", c.id)
        n += 1
    return n
