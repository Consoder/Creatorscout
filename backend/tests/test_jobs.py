"""Workers that die, freeze, wake up too late or keep failing."""
import threading
import time
from datetime import timedelta

import pytest
from sqlalchemy import select, text, update

from app import models as m
from app.db import SessionLocal
from app.discovery.http import SourceError
from app.models import now
from app.services import jobs


@pytest.fixture
def run(db, monkeypatch):
    """Make the daily job do `work`, and return it ready to start."""
    def make(work):
        monkeypatch.setitem(jobs.RUNNERS, "daily", work)
        return jobs.enqueue(db, "daily")
    return make


def fresh(db, job):
    db.expire_all()
    db.refresh(job)
    return job


def due_now(db):
    db.execute(update(m.Job).where(m.Job.next_try_at.is_not(None)).values(next_try_at=now() - timedelta(seconds=1)))
    db.commit()


def lapse(db):
    db.execute(update(m.Job).values(lease_until=now() - timedelta(seconds=1)))
    db.commit()


def test_a_live_job_cannot_be_taken(db, run):
    inside, leave = threading.Event(), threading.Event()
    job = run(lambda s, j: (inside.set(), leave.wait(10)))
    t = threading.Thread(target=jobs.execute, args=(job.id,))
    t.start()
    assert inside.wait(10)
    assert jobs.sweep() == [] and jobs.claim(db, job.id, "thief") is None
    leave.set()
    t.join(10)
    assert fresh(db, job).status == "done" and job.attempts == 1


def test_a_frozen_worker_cannot_overwrite_the_new_owner(db, run):
    """Worker one freezes. Its lease ends, worker two finishes the job, then worker one wakes up and tries to save."""
    frozen, wake, first = threading.Event(), threading.Event(), []

    def work(s, j):
        if not first:
            first.append(1)
            frozen.set()
            wake.wait(10)
            s.add(m.Task(kind="general", title="from the frozen worker"))
            j.result = {"by": "one"}
            jobs.save(s, j)
        j.result = {"by": "two"}
    job = run(work)
    t = threading.Thread(target=jobs.execute, args=(job.id,))
    t.start()
    assert frozen.wait(10)
    lapse(db)
    assert jobs.sweep() == [job.id]
    jobs.execute(job.id)
    wake.set()
    t.join(10)
    assert fresh(db, job).status == "done" and job.result == {"by": "two"} and job.attempts == 2
    assert not db.scalar(select(m.Task.id))


def test_slow_work_keeps_its_lease(db, run, monkeypatch):
    monkeypatch.setattr(jobs, "LEASE", 1)
    monkeypatch.setattr(jobs, "BEAT", 0.2)
    swept = []

    def work(s, j):
        for _ in range(8):
            time.sleep(0.25)
            swept.extend(jobs.sweep())
    job = run(work)
    jobs.execute(job.id)
    assert swept == [] and fresh(db, job).status == "done"


def test_a_passing_problem_is_tried_again_after_longer_and_longer_pauses(db, run):
    job, pauses = run(lambda s, j: (_ for _ in ()).throw(SourceError("The catalogue is down"))), []
    for n in (1, 2):
        jobs.execute(job.id)
        assert fresh(db, job).status == "queued" and job.attempts == n and "down" in job.error
        pauses.append((job.next_try_at - now()).total_seconds())
        assert jobs.sweep() == [] and jobs.claim(db, job.id, "early") is None
        due_now(db)
        assert jobs.sweep() == [job.id]
    jobs.execute(job.id)
    assert fresh(db, job).status == "failed" and job.attempts == 3 and jobs.sweep() == []
    assert 14 < pauses[0] < 26 and 59 < pauses[1] < 101
    assert db.scalar(select(m.Notification.kind)) == "job_failed"


def test_a_mistake_is_not_repeated(db, run):
    job = run(lambda s, j: {}["missing"])
    jobs.execute(job.id)
    assert fresh(db, job).status == "failed" and job.attempts == 1


def test_a_job_that_keeps_killing_its_worker_is_given_up(db, run):
    job = run(lambda s, j: None)
    db.execute(update(m.Job).values(status="running", attempts=3, worker_id="x", lease_until=now() - timedelta(seconds=1)))
    db.commit()
    assert jobs.sweep() == [] and fresh(db, job).status == "failed" and "3 times" in job.error


def test_a_message_that_got_lost_is_found(db, run):
    job = run(lambda s, j: None)
    assert jobs.sweep() == []  # it may still be on its way
    db.execute(update(m.Job).values(created_at=now() - timedelta(minutes=3)))
    db.commit()
    assert jobs.sweep() == [job.id]


def test_a_person_can_start_a_failed_job_again(db, login, run):
    job, c = run(lambda s, j: {}["missing"]), login("member")
    assert c.post(f"/api/jobs/{job.id}/retry").status_code == 409
    jobs.execute(job.id)
    assert c.get("/api/jobs").status_code == 403
    assert c.post(f"/api/jobs/{job.id}/retry").json()["status"] == "queued"
    assert fresh(db, job).attempts == 0


def test_asking_again_skips_the_pause(db, run):
    job = run(lambda s, j: (_ for _ in ()).throw(SourceError("down")))
    jobs.execute(job.id)
    assert jobs.enqueue(db, "daily").id == job.id and fresh(db, job).next_try_at is None


def test_a_dropped_connection_does_not_leave_a_job_half_done(db, run):
    def work(s, j):
        s.add(m.Task(kind="general", title="half"))
        s.flush()
        s.connection().connection.driver_connection.close()
        s.execute(text("select 1"))
    job = run(work)
    jobs.execute(job.id)
    assert fresh(db, job).status == "queued" and not db.scalar(select(m.Task.id))


def test_the_sweep_serves_every_team(db, run):
    from app import workspace
    run(lambda s, j: None)
    with SessionLocal() as s:
        workspace.create(s, "Other")
        s.add(m.Job(kind="daily", status="running", attempts=3, lease_until=now() - timedelta(seconds=1)))
        s.commit()
        jobs.sweep()
        assert s.scalar(select(m.Notification.kind)) == "job_failed"
