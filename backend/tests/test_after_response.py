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


def test_only_dead_jobs_are_closed_when_copies_share_a_database(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "task_mode", "request")
    db.add_all([m.Job(kind="daily", status="running"), m.Job(kind="enrich", status="running", created_at=now() - timedelta(hours=1))])
    db.commit()
    jobs.recover(db)
    db.expire_all()
    assert {j.kind: j.status for j in db.query(m.Job)} == {"daily": "running", "enrich": "failed"}


def test_hosted_database_addresses_work():
    assert Settings(database_url="postgres://u:p@h/d").database_url == "postgresql+psycopg://u:p@h/d"


def test_visitors_are_counted_apart_behind_the_vercel_proxy(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    c = TestClient(app)
    hit = lambda ip: c.post("/api/auth/login", json={"email": "a@example.com", "password": "x"}, headers={"x-real-ip": ip}).status_code  # noqa: E731
    assert 429 in [hit("203.0.113.1") for _ in range(12)] and hit("203.0.113.2") == 401
