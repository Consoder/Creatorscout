from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import cache, watch
from ..config import get_settings
from ..db import get_db
from ..llm import provider
from ..models import AuditLog, Creator, Delivery, Job, Notification, PipelineEvent, Report, ScoringConfig, Task, User, now
from ..normalise import COUNTRIES, GENRES, LANGUAGES
from ..pipeline import STAGES
from ..once import Once
from ..schemas import ScoringIn, TaskIn, TaskPatch
from ..security import Admin, Manager, Member, Viewer, audit, person_limit
from ..services import analytics, creators as csvc, evaluation, jobs, post
from ..services.notify import add_task
from .common import Page, get_or_404, row

router = APIRouter(tags=["operations"], route_class=Once)


@router.get("/meta")
def meta(user: User = Viewer):
    return {"countries": {k: v[0] for k, v in COUNTRIES.items()}, "languages": {k: v[0] for k, v in LANGUAGES.items()}, "genres": GENRES, "stages": STAGES}


@router.get("/home")
def home(user: User = Viewer, db: Session = Depends(get_db)):
    """The four numbers on Home, counted in the database instead of sending every letter to be counted in the browser."""
    return analytics.home(db)


@router.get("/analytics/overview")
def overview(campaign: int | None = None, user: User = Viewer, db: Session = Depends(get_db)):
    return cache.remember(db, "overview", lambda: _overview(db, campaign), campaign=campaign)


def _overview(db: Session, campaign: int | None):
    data = analytics.overview(db, campaign)
    names = dict(db.execute(select(User.id, User.name)).all())
    data["activity"] = [{"at": e.created_at, "creator_id": c.id, "creator": c.name, "from": e.from_stage, "to": e.to_stage, "actor": names.get(e.actor_id), "simulated": e.simulated}
                        for e, c in db.execute(select(PipelineEvent, Creator).join(Creator, Creator.id == PipelineEvent.creator_id).where(PipelineEvent.from_stage.is_not(None))
                                               .order_by(PipelineEvent.created_at.desc(), PipelineEvent.id.desc()).limit(14))]
    return data


@router.get("/analytics/evaluation")
def evaluate(user: User = Viewer, db: Session = Depends(get_db)):
    """Did writers with a higher score really do better? Counted from real decisions and letters only."""
    return cache.remember(db, "evaluation", lambda: evaluation.evaluate(db))


@router.get("/analytics/details")
def details(campaign: int | None = None, user: User = Viewer, db: Session = Depends(get_db)):
    return cache.remember(db, "details", lambda: _details(db, campaign), campaign=campaign)


def _details(db: Session, campaign: int | None):
    f = analytics.funnel(db, campaign)
    return {"funnel": f, "bottleneck": analytics.bottleneck(f), **analytics.breakdown(db, campaign), "experiments": analytics.experiments(db), "durations": analytics.durations(db, campaign),
            "workload": analytics.workload(db), "ai_usage": analytics.ai_usage(db), "quality": analytics.data_quality(db)}


@router.get("/reports")
def reports(cut=Depends(Page(60, 200)), user: User = Viewer, db: Session = Depends(get_db)):
    return [row(r) for r in db.scalars(cut(db, select(Report).order_by(Report.starts_on.desc(), Report.id.desc())))]


@router.post("/reports", dependencies=[person_limit("report", 10, 60)])
def make_report(period: str = Query(pattern="^(daily|weekly)$"), user: User = Member, db: Session = Depends(get_db)):
    r = analytics.build_report(db, period)
    db.commit()
    return row(r)


@router.post("/automation/run", status_code=202, dependencies=[person_limit("automation", 5, 60)])
def automation(user: User = Manager, db: Session = Depends(get_db)):
    """Runs the daily automations now: follow-ups, unanswered alerts, retention and reports."""
    return row(jobs.enqueue(db, "daily"))


@router.get("/tasks")
def tasks(status: str = "open", mine: bool = False, kind: str | None = None, cut=Depends(Page(300, 500)), user: User = Viewer, db: Session = Depends(get_db)):
    q = select(Task, Creator.name, User.name).outerjoin(Creator, Creator.id == Task.creator_id).outerjoin(User, User.id == Task.assignee_id).where(Task.status == status)
    if mine:
        q = q.where(Task.assignee_id == user.id)
    if kind:
        q = q.where(Task.kind == kind)
    counts = dict(db.execute(select(Task.kind, func.count()).where(Task.status == status).group_by(Task.kind)).all())
    return {"counts": counts, "items": [{**row(t), "creator": c, "assignee": u, "overdue": t.status == "open" and bool(t.due_at) and t.due_at.replace(tzinfo=now().tzinfo) < now()}
                                        for t, c, u in db.execute(cut(db, q.order_by(Task.due_at.asc().nulls_last(), Task.id)))]}


@router.post("/tasks", status_code=201)
def create_task(body: TaskIn, user: User = Member, db: Session = Depends(get_db)):
    if body.creator_id:
        get_or_404(db, Creator, body.creator_id, "Creator")
    if body.assignee_id:
        get_or_404(db, User, body.assignee_id, "User")
    t = add_task(db, "general", body.title, body.creator_id, due_days=body.due_days, auto=False, assignee_id=body.assignee_id or user.id)
    audit(db, user, "task.create", "task", t.id)
    db.commit()
    return row(t)


@router.patch("/tasks/{tid}")
def update_task(tid: int, body: TaskPatch, user: User = Member, db: Session = Depends(get_db)):
    t = get_or_404(db, Task, tid, "Task")
    if "assignee_id" in body.model_fields_set:
        if body.assignee_id:
            get_or_404(db, User, body.assignee_id, "User")
        t.assignee_id = body.assignee_id
    if body.status:
        t.status, t.completed_at = body.status, None if body.status == "open" else now()
    audit(db, user, "task.update", "task", tid, **body.model_dump(exclude_unset=True))
    db.commit()
    return row(t)


@router.get("/notifications")
def notifications(cut=Depends(Page(40, 200)), user: User = Viewer, db: Session = Depends(get_db)):
    return {"unread": db.scalar(select(func.count()).select_from(Notification).where(Notification.read.is_(False))),
            "items": [row(n) for n in db.scalars(cut(db, select(Notification).order_by(Notification.id.desc())))]}


@router.post("/notifications/read", status_code=204)
def read_all(user: User = Member, db: Session = Depends(get_db)):
    db.execute(update(Notification).values(read=True))
    db.commit()


@router.get("/scoring")
def scoring(user: User = Viewer, db: Session = Depends(get_db)):
    cfg = csvc.active_config(db)
    db.commit()
    return {"active": row(cfg), "history": [row(x) for x in db.scalars(select(ScoringConfig).order_by(ScoringConfig.id.desc()))]}


@router.put("/scoring", dependencies=[person_limit("scoring", 10, 60)])
def set_scoring(body: ScoringIn, user: User = Admin, db: Session = Depends(get_db)):
    """Saves a new version and rescores. Old scores keep the version they were made with."""
    csvc.active_config(db)
    n = db.scalar(select(func.count(ScoringConfig.id))) + 1
    db.execute(update(ScoringConfig).values(active=False))
    cfg = ScoringConfig(version=f"v{n}", weights=body.weights, thresholds={"high": body.high, "medium": min(body.medium, body.high - 1)}, active=True, created_by=user.id)
    db.add(cfg)
    db.flush()
    n = csvc.rescore_everyone(db)
    audit(db, user, "scoring.update", "scoring", cfg.id, version=cfg.version, weights=body.weights)
    db.commit()
    return {"version": cfg.version, "rescored": n}


@router.get("/integrations")
def integrations(user: User = Viewer):
    s = get_settings()
    llm = provider.active()
    return [
        {"name": "Language model", "ready": bool(llm), "detail": " / ".join(llm) if llm else "Not connected. Drafts, summaries and classifications come from templates and rules"},
        {"name": "Email", "ready": post.ready(), "detail": {"smtp": "Connected through SMTP", "resend": "Connected through Resend"}.get(s.email_mode, "Simulated. Nothing is sent to anyone") if post.ready() or not post.real() else "Switched on, but the mail settings are missing"},
        {"name": "Discord", "ready": bool(s.discord_bot_token and s.ingest_token), "detail": "Bot token set" if s.discord_bot_token else "No bot token. Messages can be imported"},
        {"name": "Reddit and Facebook", "ready": False, "detail": "Import only. No account is connected"},
        {"name": "Google Books", "ready": bool(s.google_books_api_key), "detail": "API key set" if s.google_books_api_key else "Needs an API key"},
        {"name": "Background jobs", "ready": True, "detail": "Celery workers" if s.task_mode == "celery" else "Running inside the API process. Daily automations start by hand"},
    ]


@router.get("/audit")
def audit_log(cut=Depends(Page(100, 500)), user: User = Manager, db: Session = Depends(get_db)):
    return [{**row(a), "actor": n} for a, n in db.execute(cut(db, select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.actor_id).order_by(AuditLog.id.desc())))]


@router.get("/status")
def status(user: User = Manager, db: Session = Depends(get_db)):
    """Is anything stuck? Background jobs and letters of this workspace, by state."""
    count = lambda col: dict(db.execute(select(col, func.count()).group_by(col)).all())  # noqa: E731
    return {"jobs": count(Job.status), "letters": count(Delivery.state)}


@router.get("/speed")
def speed(user: User = Admin, db: Session = Depends(get_db)):
    """How fast the whole site answered in the last day: the middle, the slowest 5% and the slowest 1%."""
    return watch.speed(db)["all"]

