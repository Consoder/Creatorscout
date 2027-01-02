"""Many people at the same moment. Each test starts its callers together, on separate database connections."""
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select

from app import models as m, security, workspace
from app.config import get_settings
from app.db import SessionLocal
from app.services import jobs, outreach, post


def together(n, fn):
    gate = threading.Barrier(n)
    with SessionLocal() as s:
        org = workspace.first_team(s)

    def one(i):
        gate.wait()
        with SessionLocal(info={"org": org}) as s:
            try:
                out = fn(s, i)
                s.commit()
                return out
            except outreach.OutreachError as e:
                s.rollback()
                return e
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(one, range(n)))


def approved(db, c):
    d = m.OutreachDraft(creator_id=c.id, language="en", subject="Hello", body="Dear writer", evidence=[], generated_by="template", status="approved")
    db.add(d)
    db.commit()
    return d


def test_eight_clicks_send_one_letter(db, qualified):
    d = approved(db, qualified)
    qualified.stage = "approved"
    db.commit()
    did = d.id
    out = together(8, lambda s, i: bool(outreach.send(s, s.get(m.OutreachDraft, did), None)))
    assert sum(x is True for x in out) == 1
    assert db.scalar(select(func.count(m.OutreachEvent.id)).where(m.OutreachEvent.event == "sent")) == 1


def test_eight_clicks_start_one_job(db):
    ids = together(8, lambda s, i: jobs.enqueue(s, "daily").id)
    assert len(set(ids)) == 1 and db.scalar(select(func.count(m.Job.id))) == 1


def test_a_job_delivered_eight_times_runs_once(db, monkeypatch):
    ran = []
    monkeypatch.setitem(jobs.RUNNERS, "daily", lambda s, job: ran.append(1))
    jid = jobs.enqueue(db, "daily").id
    together(8, lambda s, i: jobs.execute(jid))
    assert ran == [1]


def test_the_daily_limit_holds_when_everyone_sends_at_once(db, monkeypatch):
    s, out = get_settings(), []
    monkeypatch.setattr(s, "email_mode", "smtp")
    monkeypatch.setattr(s, "daily_send_limit", 3)
    monkeypatch.setattr(post, "hand_over", lambda *a: out.append(a))
    ids = []
    for i in range(8):
        c = m.Creator(name=f"Writer {i}", name_key=f"writer {i}", first_source="csv", contact_email=f"w{i}@example.com", contact_status="verified", stage="approved")
        db.add(c)
        db.flush()
        ids.append(approved(db, c).id)
    together(8, lambda ss, i: outreach.send(ss, ss.get(m.OutreachDraft, ids[i]), None) and None)
    assert len(out) == 3


def test_no_request_is_lost_from_the_shared_count(db, monkeypatch):
    monkeypatch.setattr(security.time, "time", lambda: 6000.0)
    counts = together(20, lambda s, i: security.shared_hits("ask:one", 60))
    assert sorted(counts) == list(range(1, 21))


def test_a_burst_across_two_slots_is_still_limited(db, monkeypatch):
    clock = [6059.0]
    monkeypatch.setattr(security.time, "time", lambda: clock[0])
    for _ in range(10):
        security.shared_hits("login:one", 60)
    clock[0] = 6061.0
    assert security.shared_hits("login:one", 60) > 10  # the ten from two seconds ago still count
    clock[0] = 6119.0
    assert security.shared_hits("login:one", 60) < 3  # a minute later they don't
