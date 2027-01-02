"""What an operator needs to know: how fast the answers are, what broke, and what is stuck.

Every copy of the server counts for itself and adds its numbers to shared tables now and then, so the totals are right
on hosts that start and stop copies all the time. Times go into buckets that each are 25% wider than the one before:
a few numbers describe a million requests, and a percentile is at most one bucket off.

    python -m app.watch        # the same numbers in a terminal
"""
import json
import logging
import math
import os
import threading
import time
import traceback
from collections import Counter
from datetime import timedelta

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert

from .breaker import states
from .db import EVERYONE, SessionLocal
from .models import Delivery, ErrorGroup, Job, LLMCall, RequestStat, now

log = logging.getLogger("creatorscout.watch")
STEP, EVERY, KEEP_HOURS = 1.25, 15, 24 * 14
HERE = os.path.dirname(os.path.abspath(__file__))


# --- Times ----------------------------------------------------------------------------------------------------------
def bucket(ms: float) -> int:
    return max(0, math.ceil(math.log(max(ms, 1), STEP) - 1e-9))


def upper(b: int) -> float:
    return STEP ** b


class Times:
    def __init__(self):
        self.lock, self.seen, self.sent_at = threading.Lock(), Counter(), time.monotonic()

    def add(self, route: str, status: int, ms: float):
        with self.lock:
            self.seen[(int(time.time() // 3600), route[:120], bucket(ms), status >= 500)] += 1

    @property
    def due(self) -> bool:
        return bool(self.seen) and time.monotonic() - self.sent_at > EVERY

    def flush(self):
        with self.lock:
            mine, self.seen, self.sent_at = self.seen, Counter(), time.monotonic()
        if not mine:
            return
        try:
            with SessionLocal() as db:
                q = insert(RequestStat).values([dict(hour=h, route=r, bucket=b, broke=e, n=n) for (h, r, b, e), n in sorted(mine.items())])
                db.execute(q.on_conflict_do_update(index_elements=["hour", "route", "bucket", "broke"], set_={"n": RequestStat.n + q.excluded.n}))
                db.execute(delete(RequestStat).where(RequestStat.hour < int(time.time() // 3600) - KEEP_HOURS))
                db.commit()
        except Exception:  # counting must never break an answer
            log.exception("Could not save the request times")
            with self.lock:
                self.seen.update(mine)


times = Times()


def percentile(buckets: dict[int, int], q: float) -> float | None:
    """The time that a share `q` of the requests stayed under."""
    want = q * sum(buckets.values())
    for b in sorted(buckets):
        want -= buckets[b]
        if want <= 1e-9:
            return round(upper(b), 1)
    return None


def speed(db, hours: int = 24) -> dict:
    by, broke = {}, Counter()
    for route, b, bad, n in db.execute(select(RequestStat.route, RequestStat.bucket, RequestStat.broke, func.sum(RequestStat.n)).where(RequestStat.hour > int(time.time() // 3600) - hours).group_by(RequestStat.route, RequestStat.bucket, RequestStat.broke)):
        by.setdefault(route, Counter())[b] += n
        broke[route] += n if bad else 0
    total = sum(by.values(), Counter())

    def line(c, bad):
        return {"requests": sum(c.values()), "failed": bad, "p50_ms": percentile(c, 0.5), "p95_ms": percentile(c, 0.95), "p99_ms": percentile(c, 0.99)}
    return {"all": line(total, sum(broke.values())), "routes": {r: line(c, broke[r]) for r, c in sorted(by.items())}}


# --- Errors ---------------------------------------------------------------------------------------------------------
def place(e: BaseException) -> str:
    """The last line of our own code on the way to the error."""
    ours = [f for f in traceback.extract_tb(e.__traceback__) if os.path.abspath(f.filename).startswith(HERE)]
    return f"{os.path.relpath(ours[-1].filename, HERE).replace(os.sep, '/')}:{ours[-1].name}" if ours else "outside our code"


def record(e: BaseException, where: str, ref: str = ""):
    """Count an unexpected error. The message stays in the log, because it can hold someone's details."""
    try:
        with SessionLocal() as db:
            q = insert(ErrorGroup).values(kind=type(e).__name__[:80], place=place(e)[:160], route=where[:160], n=1, first_at=now(), last_at=now(), last_ref=ref[:80])
            db.execute(q.on_conflict_do_update(index_elements=["kind", "place", "route"], set_={"n": ErrorGroup.n + 1, "last_at": q.excluded.last_at, "last_ref": q.excluded.last_ref}))
            db.commit()
    except Exception:  # the database may be what broke
        log.exception("Could not record an error")


# --- Everything together --------------------------------------------------------------------------------------------
def numbers(db, hours: int = 1) -> dict:
    count = lambda col, *w: {k: n for k, n in db.execute(select(col, func.count()).where(*w).group_by(col), execution_options=EVERYONE)}  # noqa: E731
    age = lambda t, *w: float(db.scalar(select(func.coalesce(func.extract("epoch", func.clock_timestamp() - func.min(t)), 0)).where(*w), execution_options=EVERYONE))  # noqa: E731
    day = now() - timedelta(hours=24)
    calls, bad = db.execute(select(func.count(), func.coalesce(func.sum(case((LLMCall.ok, 0), else_=1)), 0)).where(LLMCall.created_at >= day), execution_options=EVERYONE).one()
    return {"speed": speed(db, hours), "jobs": count(Job.status), "jobs_retried": db.scalar(select(func.count()).where(Job.attempts > 1), execution_options=EVERYONE),
            "oldest_job_s": age(Job.created_at, Job.status == "queued", Job.next_try_at.is_(None)), "letters": count(Delivery.state), "oldest_letter_s": age(Delivery.created_at, Delivery.state == "waiting"),
            "model_calls": calls, "model_failures": int(bad), "services": states(),
            "errors": [dict(kind=e.kind, place=e.place, route=e.route, n=e.n, last_at=e.last_at, last_ref=e.last_ref) for e in db.scalars(select(ErrorGroup).order_by(ErrorGroup.last_at.desc()).limit(50))]}


def prometheus(x: dict) -> str:
    out = []
    esc = lambda v: str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")  # noqa: E731

    def metric(name, kind, text, rows):
        out.extend([f"# HELP creatorscout_{name} {text}", f"# TYPE creatorscout_{name} {kind}"])
        out.extend(f"creatorscout_{name}{'{' + ','.join(f'{k}=' + chr(34) + esc(v) + chr(34) for k, v in tags.items()) + '}' if tags else ''} {value}" for tags, value in rows)
    lines = {"all": x["speed"]["all"], **x["speed"]["routes"]}
    metric("request_ms", "gauge", "Answer time in the last hour, in milliseconds", [({"route": r, "quantile": q}, v[k]) for r, v in lines.items() for q, k in (("0.5", "p50_ms"), ("0.95", "p95_ms"), ("0.99", "p99_ms")) if v[k] is not None])
    metric("requests", "gauge", "Requests in the last hour", [({"route": r}, v["requests"]) for r, v in lines.items()])
    metric("requests_failed", "gauge", "Requests in the last hour that broke on our side", [({"route": r}, v["failed"]) for r, v in lines.items()])
    metric("jobs", "gauge", "Background jobs by status", [({"status": k}, v) for k, v in x["jobs"].items()])
    metric("jobs_retried", "gauge", "Jobs that needed more than one try", [({}, x["jobs_retried"])])
    metric("oldest_waiting_job_seconds", "gauge", "How long the oldest new job has waited", [({}, round(x["oldest_job_s"], 1))])
    metric("letters", "gauge", "Letters in the outbox by state", [({"state": k}, v) for k, v in x["letters"].items()])
    metric("oldest_waiting_letter_seconds", "gauge", "How long the oldest letter has waited", [({}, round(x["oldest_letter_s"], 1))])
    metric("model_calls", "gauge", "Language model calls in the last day", [({"ok": "true"}, x["model_calls"] - x["model_failures"]), ({"ok": "false"}, x["model_failures"])])
    metric("service_open", "gauge", "1 while an outside service is left alone because it keeps failing", [({"service": k}, int(v != "closed")) for k, v in x["services"].items()])
    metric("errors_total", "counter", "Unexpected errors", [({"kind": e["kind"], "place": e["place"], "route": e["route"]}, e["n"]) for e in x["errors"]])
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    with SessionLocal() as session:
        print(json.dumps(numbers(session, 24), indent=2, default=str))
