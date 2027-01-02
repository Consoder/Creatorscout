"""Background work. The same functions run in a thread, on a Celery worker or straight after a response.

A job is a row, and running it is a lease on that row:

* Claiming is one statement, so a job delivered twice still has one owner.
* The owner renews the lease every few seconds. If it dies, the lease ends and the next sweep gives the job to another.
* Every save first checks that the lease is still ours, in the same transaction. A worker that froze, lost its job and
  woke up again therefore can't overwrite what the new owner did.
* A failure that may pass is tried again later, each time after a longer pause. After the last try the job stays as
  `failed` with its reason, until a person starts it again.

Times come from the database's clock, because the clocks of two servers never agree exactly.
"""
import logging
import random
import threading
import time
import uuid
from contextvars import ContextVar
from datetime import timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from starlette.concurrency import run_in_threadpool

from .. import watch
from ..config import get_settings
from ..db import EVERYONE, SessionLocal, enter, one_at_a_time
from ..discovery import googlebooks, http, openlibrary, wikidata
from ..discovery.base import Query
from ..models import Campaign, CampaignCreator, Creator, Job, now
from ..trace import tracer
from . import analytics, community, creators, outreach
from .notify import notify

after_response: ContextVar[list[int] | None] = ContextVar("after_response", default=None)
log = logging.getLogger("creatorscout.jobs")
LEASE, BEAT = 60, 15  # seconds a lease lasts, and how often it is renewed
TRIES = 3
PAUSE = 20  # seconds before the second try; four times longer before each one after that
SWEEP = 15  # seconds between looks for jobs that are due again or whose worker died
LOST = timedelta(minutes=2)  # a waiting job this old was never picked up: its message or thread is gone
PERMANENT = (ValueError, TypeError, LookupError, AttributeError)  # trying again would fail the same way
CLOCK = func.clock_timestamp()
DUE = or_(and_(Job.status == "queued", or_(Job.next_try_at.is_(None), Job.next_try_at <= CLOCK)), and_(Job.status == "running", Job.lease_until < CLOCK))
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
        save(db, job)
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
    save(db, job)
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
        save(db, job)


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


class LostLease(RuntimeError):
    """Someone else owns this job now."""


def hold(db: Session, job: Job):
    """Renew the lease, or stop if the job is no longer ours. The row stays locked until the commit that follows."""
    mine = update(Job).where(Job.id == job.id, Job.worker_id == db.info["worker"], Job.status == "running").values(lease_until=CLOCK + timedelta(seconds=LEASE))
    if not db.execute(mine.execution_options(synchronize_session=False)).rowcount:
        raise LostLease


def save(db: Session, job: Job):
    """Commit, but only while the job is still ours."""
    hold(db, job)
    db.commit()


class Heartbeat:
    """Renews the lease while slow work is going on."""

    def __init__(self, job_id: int, worker: str):
        self.job_id, self.worker, self.stop = job_id, worker, threading.Event()

    def beat(self):
        while not self.stop.wait(BEAT):
            try:
                with SessionLocal() as db:
                    mine = update(Job).where(Job.id == self.job_id, Job.worker_id == self.worker, Job.status == "running").values(lease_until=CLOCK + timedelta(seconds=LEASE))
                    kept = db.execute(mine, execution_options={**EVERYONE, "synchronize_session": False}).rowcount
                    db.commit()
                if not kept:
                    return
            except Exception:  # the database may be back in time for the next beat
                log.exception("Could not renew the lease of job %s", self.job_id)

    def __enter__(self):
        threading.Thread(target=self.beat, daemon=True).start()

    def __exit__(self, *_):
        self.stop.set()


def claim(db: Session, job_id: int, worker: str) -> int | None:
    """Take the job if it is due and nobody has it. Returns its workspace."""
    free = select(Job.id).where(Job.id == job_id, DUE, Job.attempts < TRIES).with_for_update(skip_locked=True).scalar_subquery()
    org = db.scalar(update(Job).where(Job.id == free).values(status="running", worker_id=worker, lease_until=CLOCK + timedelta(seconds=LEASE), attempts=Job.attempts + 1, next_try_at=None,
                                                             progress=0, total=0, result={}, error=None).returning(Job.organization_id), execution_options={**EVERYONE, "synchronize_session": False})
    db.commit()
    return org


def execute(job_id: int):
    worker = uuid.uuid4().hex
    with SessionLocal() as db:
        org = claim(db, job_id, worker)
        if org is None:
            return
        enter(db, org)
        db.info["worker"] = worker
        job = db.get(Job, job_id)
        with Heartbeat(job_id, worker):
            try:
                try:
                    with tracer.start_as_current_span(f"job {job.kind}", record_exception=False):
                        RUNNERS[job.kind](db, job)
                    hold(db, job)
                    job.status, job.finished_at = "done", now()
                    db.commit()
                except LostLease:
                    raise
                except Exception as e:
                    log.exception("Job %s failed", job_id)
                    db.rollback()
                    if not isinstance(e, http.SourceError):  # a source that is down is no bug of ours
                        watch.record(e, f"job {job.kind}", f"job {job_id}")
                    job = db.get(Job, job_id)
                    hold(db, job)
                    _failed(db, job, str(e)[:1000] if isinstance(e, http.SourceError) else f"{type(e).__name__}: {str(e)[:500]}", again=not isinstance(e, PERMANENT))
                    db.commit()
            except LostLease:
                db.rollback()
                log.warning("Job %s was taken over, so this run was thrown away", job_id)


def _failed(db: Session, job: Job, why: str, again: bool):
    job.error = why
    if again and job.attempts < TRIES:
        pause = PAUSE * 4 ** (job.attempts - 1) * random.uniform(0.75, 1.25)  # spread out, so many failures don't all come back at once
        job.status, job.next_try_at = "queued", now() + timedelta(seconds=pause)
        return
    job.status, job.finished_at = "failed", now()
    notify(db, "job_failed", f"{job.kind.title()} job failed: {why}"[:300], f"/campaigns/{job.campaign_id}" if job.campaign_id else None)


def enqueue(db: Session, kind: str, *, campaign_id=None, **params) -> Job:
    """Returns the running job instead of starting a second identical one."""
    one_at_a_time(db, f"job:{db.info['org']}:{kind}:{campaign_id}")  # looking and then adding must be one step
    q = select(Job).where(Job.kind == kind, Job.campaign_id == campaign_id, Job.status.in_(["queued", "running"]))
    if not (params.get("creator_ids") or params.get("creator_id")):
        old = db.scalar(q.limit(1))
        if old:
            waiting = old.next_try_at is not None
            old.next_try_at = None  # someone asked for it now, so it doesn't wait for its next try
            db.commit()  # leave the line
            if waiting:
                start(old.id)
            return old
    job = Job(kind=kind, campaign_id=campaign_id, params=params)
    db.add(job)
    db.commit()
    start(job.id)
    return job


def start(job_id: int):
    mode = get_settings().task_mode
    if mode == "celery":
        from ..worker import run_job
        run_job.delay(job_id)
    elif mode == "thread":
        threading.Thread(target=execute, args=(job_id,), daemon=True).start()
    elif mode == "request":
        later = after_response.get()
        if later is None:
            execute(job_id)
        else:
            later.append(job_id)


def restart(db: Session, job: Job) -> Job:
    """A person gives a failed job a new set of tries."""
    if db.execute(update(Job).where(Job.id == job.id, Job.status == "failed").values(status="queued", attempts=0, next_try_at=None, finished_at=None, error=None)).rowcount:
        db.commit()
        start(job.id)
    db.refresh(job)
    return job


def sweep(most: int = 5) -> list[int]:
    """Starts jobs whose next try is due or whose worker died, and closes those that used up their tries."""
    with SessionLocal() as db:
        dead = select(Job).where(Job.status == "running", Job.lease_until < CLOCK, Job.attempts >= TRIES).with_for_update(skip_locked=True).limit(most)
        for job in db.scalars(dead, execution_options=EVERYONE).all():
            enter(db, job.organization_id)
            _failed(db, job, f"The server stopped in the middle of this, {job.attempts} times", again=False)
            db.flush()
        db.commit()
        ready = or_(Job.next_try_at <= CLOCK, and_(Job.next_try_at.is_(None), Job.created_at < CLOCK - LOST), Job.status == "running")
        ids = list(db.scalars(select(Job.id).where(DUE, ready, Job.attempts < TRIES).order_by(Job.id).limit(most), execution_options=EVERYONE))
    for i in ids:
        start(i)
    return ids


def tidy():
    sweep()
    outreach.sweep_outbox()
    watch.times.flush()


def keep_sweeping(stop: threading.Event):
    while not stop.wait(SWEEP):
        try:
            tidy()
        except Exception as e:
            log.exception("The sweep failed")
            watch.record(e, "sweep")


class AfterResponse:
    """Runs the jobs a request queued once its answer has been sent, and the jobs those jobs queue.

    In "request" mode nothing runs between requests, so now and then a request also brings back jobs that are due."""

    def __init__(self, app):
        self.app, self.swept = app, time.monotonic()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        later: list[int] = []
        mark = after_response.set(later)
        try:
            await self.app(scope, receive, send)
            if get_settings().task_mode == "request" and time.monotonic() - self.swept > SWEEP:
                self.swept = time.monotonic()
                await run_in_threadpool(tidy)
            while later:
                await run_in_threadpool(execute, later.pop(0))
        finally:
            after_response.reset(mark)
