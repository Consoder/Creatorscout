"""Background work. The same functions run in a thread or on a Celery worker."""
import logging
import threading
from contextvars import ContextVar
from datetime import timedelta

from sqlalchemy import select, true, update
from sqlalchemy.orm import Session

from starlette.concurrency import run_in_threadpool

from ..config import get_settings
from ..db import EVERYONE, SessionLocal, enter, one_at_a_time
from ..discovery import googlebooks, http, openlibrary, wikidata
from ..discovery.base import Query
from ..models import Campaign, CampaignCreator, Creator, Job, now
from . import analytics, community, creators, outreach
from .notify import notify

after_response: ContextVar[list[int] | None] = ContextVar("after_response", default=None)
log = logging.getLogger("creatorscout.jobs")
SOURCES = {"wikidata": wikidata.discover, "openlibrary": openlibrary.discover, "googlebooks": googlebooks.discover}


def run_discovery(db: Session, job: Job):
    camp = db.get(Campaign, job.campaign_id)
    chosen = [s for s in camp.sources if s in SOURCES]
    res = {"sources": {}, "created": 0, "matched": 0}
    job.total = len(chosen)
    have = db.scalar(select(CampaignCreator.id).where(CampaignCreator.campaign_id == camp.id).limit(1))
    for n, name in enumerate(chosen, 1):
        q = Query(camp.countries, camp.languages, camp.genres, max(5, -(-camp.discovery_limit // len(chosen))), camp.creator_type)
        try:
            records = SOURCES[name](q)
            new = 0
            for r in records:
                _, created = creators.ingest(db, r, camp, job.params.get("actor_id"))
                new += created
            res["sources"][name] = {"found": len(records), "created": new}
            res["created"] += new
            res["matched"] += len(records) - new
        except http.SourceError as e:
            res["sources"][name] = {"error": str(e)}
        job.progress, job.result = n, {**res, "sources": dict(res["sources"])}
        db.commit()
    errors = [f"{k}: {v['error']}" for k, v in res["sources"].items() if "error" in v]
    if errors and len(errors) == len(chosen):
        raise http.SourceError("; ".join(errors))
    camp.status = "active"
    notify(db, "discovery", f"{camp.name}: {res['created']} new creators, {res['matched']} already known", f"/creators?campaign={camp.id}")
    if not have or res["created"]:
        enqueue(db, "enrich", campaign_id=camp.id)


def run_enrich(db: Session, job: Job):
    """Either the listed creators or everyone in the campaign who is still pending."""
    ids = job.params.get("creator_ids")
    if not ids:
        q = select(Creator.id).where(Creator.research_status != "enriched", Creator.merged_into_id.is_(None), Creator.suppressed.is_(False)).order_by(Creator.id)
        if job.campaign_id:
            q = q.join(CampaignCreator, CampaignCreator.creator_id == Creator.id).where(CampaignCreator.campaign_id == job.campaign_id)
        ids = list(db.scalars(q))
    job.total, failed = len(ids), 0
    db.commit()
    for n, i in enumerate(ids, 1):
        try:
            creators.enrich(db, db.get(Creator, i), use_ai=bool(job.params.get("use_ai")))
        except Exception as e:  # one bad profile must not stop the batch
            log.exception("Enrichment failed for creator %s", i)
            db.rollback()
            c = db.get(Creator, i)
            c.research_status, c.research_error = "failed", f"{type(e).__name__}: {str(e)[:300]}"
            failed += 1
        job.progress, job.result = n, {"enriched": n - failed, "failed": failed}
        db.commit()


def run_draft(db: Session, job: Job):
    """Model calls can take a minute, so drafts made after qualifying are written in the background."""
    c = db.get(Creator, job.params["creator_id"])
    job.result = {"draft_id": outreach.generate(db, c).id}
    notify(db, "draft", f"A draft for {c.name} is ready to review", "/outreach")


def run_daily(db: Session, job: Job):
    s = get_settings()
    job.result = {"followups": outreach.queue_followups(db), "unanswered": community.alert_unanswered(db), "contacts_deleted": creators.apply_retention(db, s.contact_retention_days),
                  "rescored": creators.rescore_everyone(db)}  # "a book in the last 5 years" changes with the calendar
    analytics.build_report(db, "daily")
    if now().weekday() == 0:
        analytics.build_report(db, "weekly")


RUNNERS = {"discover": run_discovery, "enrich": run_enrich, "draft": run_draft, "daily": run_daily}


def execute(job_id: int):
    with SessionLocal() as db:
        # Claiming the row makes redelivered messages harmless.
        org = db.scalar(update(Job).where(Job.id == job_id, Job.status == "queued").values(status="running").returning(Job.organization_id), execution_options=EVERYONE)
        if org is None:
            return
        db.commit()
        enter(db, org)
        job = db.get(Job, job_id)
        try:
            RUNNERS[job.kind](db, job)
            job.status = "done"
        except Exception as e:
            log.exception("Job %s failed", job_id)
            db.rollback()
            job = db.get(Job, job_id)
            job.status, job.error = "failed", str(e)[:1000] if isinstance(e, http.SourceError) else f"{type(e).__name__}: {str(e)[:500]}"
            notify(db, "job_failed", f"{job.kind.title()} job failed: {job.error}"[:300], f"/campaigns/{job.campaign_id}" if job.campaign_id else None)
        job.finished_at = now()
        db.commit()


def enqueue(db: Session, kind: str, *, campaign_id=None, **params) -> Job:
    """Returns the running job instead of starting a second identical one."""
    one_at_a_time(db, f"job:{db.info['org']}:{kind}:{campaign_id}")  # looking and then adding must be one step
    q = select(Job).where(Job.kind == kind, Job.campaign_id == campaign_id, Job.status.in_(["queued", "running"]))
    if not (params.get("creator_ids") or params.get("creator_id")):
        old = db.scalar(q.limit(1))
        if old:
            db.commit()  # leave the line
            return old
    job = Job(kind=kind, campaign_id=campaign_id, params=params)
    db.add(job)
    db.commit()
    mode = get_settings().task_mode
    if mode == "celery":
        from ..worker import run_job
        run_job.delay(job.id)
    elif mode == "thread":
        threading.Thread(target=execute, args=(job.id,), daemon=True).start()
    elif mode == "request":
        later = after_response.get()
        if later is None:
            execute(job.id)
        else:
            later.append(job.id)
    return job


class AfterResponse:
    """Runs the jobs a request queued once its answer has been sent, and the jobs those jobs queue."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        later: list[int] = []
        mark = after_response.set(later)
        try:
            await self.app(scope, receive, send)
            while later:
                await run_in_threadpool(execute, later.pop(0))
        finally:
            after_response.reset(mark)


def recover(db: Session):
    """Thread jobs die with the API process, so mark leftovers instead of leaving them 'running' forever."""
    mode = get_settings().task_mode
    if mode in ("thread", "request"):
        # Other copies of the API may be busy in "request" mode, so only jobs too old to be alive are closed.
        old = Job.created_at < now() - timedelta(minutes=10) if mode == "request" else true()
        db.execute(update(Job).where(Job.status.in_(["queued", "running"]), old).values(status="failed", error="The server restarted. Run it again", finished_at=now()), execution_options=EVERYONE)
        db.commit()
