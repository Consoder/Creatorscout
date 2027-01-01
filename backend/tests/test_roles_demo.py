"""Visitors may try every role, and no visitor can lock the others out."""
import pytest
from fastapi.testclient import TestClient

from app import models as m
from app.config import get_settings
from app.main import app

ALL = ["viewer", "member", "manager", "admin"]


@pytest.fixture
def team(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_email", "viewer@example.com")
    monkeypatch.setattr(get_settings(), "demo_roles", "member,manager,admin")
    monkeypatch.setattr(get_settings(), "email_mode", "simulated")
    db.add_all([m.User(email=f"{r}@example.com", name=r, role=r, password_hash="x") for r in ALL])
    db.commit()


def test_each_role_opens_with_one_click(team):
    c = TestClient(app)
    assert c.get("/api/auth/demo").json() == {"available": True, "roles": ALL}
    for r in ALL:
        assert c.post(f"/api/auth/demo?role={r}").json()["role"] == r
        assert c.get("/api/auth/me").json()["role"] == r
    assert c.post("/api/auth/demo?role=owner").status_code == 404


def test_a_visiting_admin_cannot_touch_accounts(team):
    c = TestClient(app)
    c.post("/api/auth/demo?role=admin")
    other = next(u for u in c.get("/api/users").json() if u["role"] == "manager")
    assert c.patch(f"/api/users/{other['id']}", json={"active": False}).status_code == 403
    assert c.post("/api/users", json={"email": "x@example.com", "name": "New", "password": "long-enough-123", "role": "admin"}).status_code == 403


def test_only_guests_get_in_when_real_email_is_on(team, monkeypatch):
    monkeypatch.setattr(get_settings(), "email_mode", "smtp")
    c = TestClient(app)
    assert c.get("/api/auth/demo").json()["roles"] == ["viewer"]
    assert c.post("/api/auth/demo?role=admin").status_code == 404


def test_an_account_whose_role_was_changed_is_not_opened(team, db):
    db.query(m.User).filter_by(email="member@example.com").update({"role": "admin"})
    db.commit()
    assert TestClient(app).post("/api/auth/demo?role=member").status_code == 404
