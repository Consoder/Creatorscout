"""Hosts that stop the process between requests run jobs straight after the response."""
from datetime import timedelta

from fastapi.testclient import TestClient

from app import models as m
from app.config import Settings, get_settings
from app.main import app
from app.models import now
from app.services import jobs


def test_a_job_and_the_jobs_it_starts_finish_with_the_request(db, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "task_mode", "request")
    ran = []

    def first(s, job):
        ran.append("daily")
        jobs.enqueue(s, "enrich")
    monkeypatch.setitem(jobs.RUNNERS, "daily", first)
    monkeypatch.setitem(jobs.RUNNERS, "enrich", lambda s, job: ran.append("enrich"))
    assert login("manager").post("/api/automation/run").status_code < 300
    assert ran == ["daily", "enrich"]
    assert set(db.scalars(m.Job.__table__.select().with_only_columns(m.Job.status))) == {"done"}


def test_a_request_brings_back_a_job_whose_worker_died(db, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "task_mode", "request")
    monkeypatch.setattr(jobs, "SWEEP", -1)
    ran = []
    monkeypatch.setitem(jobs.RUNNERS, "daily", lambda s, job: ran.append(job.id))
    alive = m.Job(kind="daily", status="running", attempts=1, worker_id="a", lease_until=now() + timedelta(seconds=40), created_at=now() - timedelta(hours=1))
    dead = m.Job(kind="daily", status="running", attempts=1, worker_id="b", lease_until=now() - timedelta(seconds=1))
    db.add_all([alive, dead])
    db.commit()
    login("viewer").get("/api/home")
    db.expire_all()
    assert ran == [dead.id] and (alive.status, dead.status) == ("running", "done")


def test_hosted_database_addresses_work():
    assert Settings(database_url="postgres://u:p@h/d").database_url == "postgresql+psycopg://u:p@h/d"


def test_visitors_are_counted_apart_behind_the_vercel_proxy(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    c = TestClient(app)
    hit = lambda ip: c.post("/api/auth/login", json={"email": "a@example.com", "password": "x"}, headers={"x-real-ip": ip}).status_code  # noqa: E731
    assert 429 in [hit("203.0.113.1") for _ in range(12)] and hit("203.0.113.2") == 401
