import pytest
from fastapi.testclient import TestClient

from app import models as m
from app.config import get_settings
from app.main import app


def add(db, role, active=True):
    db.add(m.User(email="guest@example.com", name="Guest", role=role, active=active, password_hash="x"))
    db.commit()


def test_demo_opens_a_read_only_session(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_email", "guest@example.com")
    add(db, "viewer")
    c = TestClient(app)
    assert c.get("/api/auth/demo").json() == {"available": True, "roles": ["viewer"]}
    assert c.post("/api/auth/demo").json()["role"] == "viewer"
    assert c.get("/api/creators").status_code == 200
    assert c.post("/api/campaigns", json={}).status_code == 403


@pytest.mark.parametrize("role,active,email", [("member", True, "guest@example.com"), ("manager", True, "guest@example.com"), ("admin", True, "guest@example.com"),
                                               ("viewer", False, "guest@example.com"), ("viewer", True, "")])
def test_demo_never_opens_anything_else(db, monkeypatch, role, active, email):
    monkeypatch.setattr(get_settings(), "demo_email", email)
    add(db, role, active)
    c = TestClient(app)
    assert c.get("/api/auth/demo").json() == {"available": False, "roles": []}
    assert c.post("/api/auth/demo").status_code == 404
    assert c.get("/api/auth/me").status_code == 401


def test_draft_list_does_not_query_per_draft(db, login):
    from sqlalchemy import event

    from app.db import engine
    c, seen = login("manager"), []
    hook = lambda conn, cur, sql, *a: seen.append(sql)  # noqa: E731
    event.listen(engine, "before_cursor_execute", hook)
    try:
        counts = []
        for batch in (1, 6):
            for i in range(batch):
                a = m.Creator(name=f"Author {batch}-{i}", name_key=f"author {batch}-{i}", first_source="demo")
                db.add(a)
                db.flush()
                db.add_all([m.CreatorWork(creator_id=a.id, title=f"Book {i}", title_key=f"book {i}", source="demo", url="https://example.com"), m.OutreachDraft(creator_id=a.id, language="en", subject="Hello", body="Hi", generated_by="template")])
            db.commit()
            seen.clear()
            assert c.get("/api/drafts?status=pending").status_code == 200
            counts.append(len(seen))
    finally:
        event.remove(engine, "before_cursor_execute", hook)
    assert counts[0] == counts[1]
