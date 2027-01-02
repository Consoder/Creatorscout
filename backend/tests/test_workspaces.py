"""One team must never see or change another team's rows, and every demo visitor gets a private copy."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import models as m, workspace
from app.config import get_settings
from app.db import EVERYONE, Base, Outside, SessionLocal
from app.main import app
from app.models import now
from app.services import creators, jobs

from .conftest import HASH, author
from .test_scale import fill

GETS = ["/home", "/creators", "/creators?q=aa", "/pipeline", "/analytics/overview", "/analytics/details", "/analytics/evaluation", "/drafts", "/outreach/status", "/conversations", "/tasks", "/tasks?status=done", "/campaigns", "/duplicates",
        "/notifications", "/jobs", "/audit", "/reports", "/scoring", "/users", "/community/messages", "/community/engagement", "/auth/sessions", "/status"]


def other_team(name="Rivals", role="admin"):
    """Another team with its own writers, and someone signed in to it."""
    with SessionLocal() as s:
        org = workspace.create(s, name)
        s.add(m.User(email=f"{role}@rivals.example", name="Rival", role=role, password_hash=HASH))
        fill(s, 0, 30)
        creators.ingest(s, author(), None)
        s.add_all([m.Notification(kind="x", title="Rival news"), m.Task(kind="general", title="Rival task"), m.Report(period="daily", starts_on="2026-01-01", data={}, narrative="Rival", generated_by="x")])
        s.commit()
        oid = org.id
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": f"{role}@rivals.example", "password": "correct horse battery"}).status_code == 200
    return oid, c


def test_every_page_reads_the_same_after_another_team_moves_in(db, login):
    c = login("admin")
    fill(db, 0, 4)
    c.get("/api/scoring")
    before = {p: c.get("/api" + p).json() for p in GETS}
    other_team()
    for p in GETS:
        assert c.get("/api" + p).json() == before[p], p


def test_all_lists_are_covered_by_that_test():
    """A new list has to be added to GETS, or to the reasons below for leaving it out."""
    same_for_all = {"/meta", "/sources", "/integrations", "/auth/demo", "/auth/me", "/health", "/speed"}
    paths = {p.removeprefix("/api") for p, verbs in app.openapi()["paths"].items() if "get" in verbs and "{" not in p}
    assert paths - same_for_all == {p.split("?")[0] for p in GETS}


def test_another_teams_rows_cannot_be_opened_or_changed(db, login):
    mine = login("admin")
    fill(db, 0, 3)
    job = jobs.enqueue(db, "daily")
    ids = {k: db.scalar(select(func.max(model.id))) for k, model in (("c", m.Creator), ("d", m.OutreachDraft), ("v", m.Conversation), ("t", m.Task), ("p", m.Campaign), ("u", m.User))}
    _, rival = other_team()
    c, d, v, t, p, u = ids.values()
    tries = [("get", f"/creators/{c}"), ("patch", f"/creators/{c}", {"country": "DE", "source_url": "https://x.example"}), ("post", f"/creators/{c}/stage", {"stage": "rejected"}), ("post", f"/creators/{c}/suppress"), ("get", f"/jobs/{job.id}"),
             ("put", f"/drafts/{d}", {"subject": "x", "body": "y"}), ("post", f"/drafts/{d}/approve"), ("post", f"/drafts/{d}/reject", {}), ("post", f"/drafts/{d}/send"), ("post", "/drafts", {"creator_id": c}), ("get", f"/conversations/{c}"),
             ("post", "/conversations/reply", {"creator_id": c, "body": "hi"}), ("post", f"/conversations/messages/{v}/category", {"category": "interested"}), ("patch", f"/tasks/{t}", {"status": "done"}), ("post", "/tasks", {"title": "x", "creator_id": c}),
             ("post", "/tasks", {"title": "x", "assignee_id": u}), ("get", f"/campaigns/{p}"), ("post", f"/campaigns/{p}/archive"), ("post", f"/campaigns/{p}/enrich"), ("patch", f"/users/{u}", {"active": False}), ("post", "/community/memberships", {"creator_id": c, "platform": "discord", "handle": "x"})]
    for verb, path, *body in tries:
        r = getattr(rival, verb)("/api" + path, **({"json": body[0]} if body else {}))
        assert r.status_code == 404, (verb, path, r.status_code, r.text)
    assert mine.get(f"/api/creators/{c}").status_code == 200


def test_the_same_writer_can_be_known_to_two_teams(db):
    mine, _ = creators.ingest(db, author(), None)
    db.commit()
    org, _ = other_team()
    with SessionLocal(info={"org": org}) as s:
        theirs, created = creators.ingest(s, author(), None)
        assert not created and theirs.id != mine.id


def test_a_bulk_change_stays_inside(db):
    fill(db, 0, 3)
    org, _ = other_team()
    db.execute(update(m.Creator).values(country="IT"))
    db.commit()
    with SessionLocal(info={"org": org}) as s:
        assert "IT" not in set(s.scalars(select(m.Creator.country)))


def test_code_that_forgets_the_workspace_gets_an_error_not_data(db):
    fill(db, 0, 1)
    org, _ = other_team()
    with SessionLocal() as s:
        for q in (select(m.Creator), select(func.count(m.Creator.id)), select(func.count()).select_from(select(m.Task.id).subquery()), update(m.Creator).values(country="IT")):
            with pytest.raises(Outside):
                s.execute(q)
    with SessionLocal(info={"org": org}) as s:
        s.add(m.Task(kind="general", title="x", organization_id=db.info["org"]))
        with pytest.raises(Outside):
            s.flush()


def test_every_table_belongs_to_a_workspace():
    shared = {"organizations", "rate_hits", "request_stats", "error_groups"}  # the last two hold counts for the whole server, and no names
    assert {t.name for t in Base.metadata.sorted_tables if "organization_id" not in t.c} == shared


# --- The demo -------------------------------------------------------------------------------------------------------
@pytest.fixture
def demo(db, monkeypatch):
    s = get_settings()
    for k, v in (("demo_email", "viewer@example.com"), ("demo_roles", "member,manager,admin"), ("email_mode", "simulated")):
        monkeypatch.setattr(s, k, v)
    db.add_all([m.User(email=f"{r}@example.com", name=r, role=r, password_hash="x") for r in ("viewer", "member", "manager", "admin")])
    fill(db, 0, 5)
    c, _ = creators.ingest(db, author(), db.scalar(select(m.Campaign)))
    creators.enrich(db, c, fetch=False)
    db.add(m.Notification(kind="high_fit", title="x", link=f"/creators/{c.id}", dedupe_key=f"high:{c.id}!"))
    db.commit()

    def visit(role="manager"):
        v = TestClient(app)
        assert v.post(f"/api/auth/demo?role={role}").status_code == 200
        return v
    return visit


def test_two_visitors_do_not_meet(db, demo):
    a, b = demo(), demo()
    first = a.get("/api/creators?limit=500").json()["items"]
    assert len(first) == 5 == len(b.get("/api/creators").json()["items"])
    d = a.get("/api/drafts?status=pending").json()[0]
    assert a.post(f"/api/drafts/{d['id']}/reject", json={"note": "mine"}).status_code == 200
    assert b.get(f"/api/creators/{first[0]['id']}").status_code == 404
    assert len(a.get("/api/drafts?status=pending").json()) == 4 and len(b.get("/api/drafts?status=pending").json()) == 5
    assert len(demo("viewer").get("/api/drafts?status=pending").json()) == 5  # the original is untouched


def test_one_visitor_keeps_the_same_copy_in_every_role(db, demo):
    v = demo("member")
    cid = v.get("/api/creators").json()["items"][0]["id"]
    for role in ("manager", "admin", "viewer"):
        assert v.post(f"/api/auth/demo?role={role}").json()["role"] == role
        assert v.get(f"/api/creators/{cid}").status_code == 200
        assert v.get("/api/auth/me").json()["workspace"]["kind"] == "demo"
    assert db.scalar(select(func.count(m.Organization.id)).where(m.Organization.kind == "demo")) == 1


def test_a_copy_is_whole_and_points_only_at_itself(db, demo):
    demo()
    source, org = db.info["org"], db.scalar(select(m.Organization.id).where(m.Organization.kind == "demo"))
    for t in Base.metadata.sorted_tables:
        if "organization_id" not in t.c or t.name in workspace.LEAVE_OUT:
            continue
        for c in t.c:
            for fk in c.foreign_keys:
                target = fk.column.table
                if "organization_id" in target.c:
                    other = target.alias()
                    stray = select(func.count()).select_from(t.join(other, c == other.c.id)).where(t.c.organization_id == org, other.c.organization_id != org)
                    assert db.scalar(stray) == 0, (t.name, c.name)
        n = [db.scalar(select(func.count()).select_from(t).where(t.c.organization_id == o)) for o in (source, org)]
        if t.name != "audit_logs":
            assert n[0] == n[1], t.name
    with SessionLocal(info={"org": org}) as s:
        c = s.scalar(select(m.Creator).where(m.Creator.research_status == "enriched", m.Creator.wikidata_id == "Q1"))
        facts = set(s.scalars(select(m.CreatorSource.id).where(m.CreatorSource.creator_id == c.id)))
        named = {i for x in c.research["claims"] for i in x["evidence_ids"]}
        assert named and named <= facts
        assert s.scalar(select(m.Notification.link).where(m.Notification.kind == "high_fit")) == f"/creators/{c.id}"


def test_starting_over_brings_the_first_state_back(db, demo):
    v = demo("manager")
    d = v.get("/api/drafts?status=pending").json()[0]["id"]
    v.post(f"/api/drafts/{d}/reject", json={})
    assert v.post("/api/auth/demo/reset").status_code == 204
    assert len(v.get("/api/drafts?status=pending").json()) == 5 and v.get("/api/auth/me").json()["role"] == "manager"
    assert db.scalar(select(func.count(m.Organization.id)).where(m.Organization.kind == "demo")) == 1
    assert demo("viewer").post("/api/auth/demo/reset").status_code == 409


def test_unused_copies_are_deleted_and_the_number_is_capped(db, demo, monkeypatch):
    demo()
    db.execute(update(m.Organization).where(m.Organization.kind == "demo").values(used_at=now() - timedelta(hours=25)))
    db.commit()
    demo()
    assert db.scalar(select(func.count(m.Organization.id)).where(m.Organization.kind == "demo")) == 1
    monkeypatch.setattr(workspace, "MOST", 1)
    assert TestClient(app).post("/api/auth/demo?role=admin").status_code == 503  # the only copy is in use
    db.execute(update(m.Organization).where(m.Organization.kind == "demo").values(used_at=now() - timedelta(hours=2)))
    db.commit()
    demo("admin")
    assert db.scalar(select(func.count(m.Organization.id)).where(m.Organization.kind == "demo")) == 1
    assert db.scalar(select(func.count(m.Creator.id)), execution_options=EVERYONE) == 10


def test_nobody_can_sign_in_to_a_copied_account(db, demo):
    demo()
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": "admin@example.com", "password": "!"}).status_code == 401


def test_a_demo_with_a_sent_letter_can_be_copied_twice(db, demo):
    from app.services import outreach
    c = db.scalar(select(m.Creator).where(m.Creator.wikidata_id == "Q1"))
    c.stage = "approved"
    d = m.OutreachDraft(creator_id=c.id, language="en", subject="s", body="b", evidence=[], generated_by="template", status="approved")
    db.add(d)
    db.commit()
    outreach.send(db, d, None)
    demo("manager")
    demo("member")
    keys = list(db.scalars(select(m.Delivery.key), execution_options=EVERYONE))
    assert len(keys) == len(set(keys)) == 3


def test_a_copy_gives_a_new_value_to_everything_that_must_be_unique(db):
    """A new column that is unique across all workspaces has to be renewed in `_rewrite`, and then named here."""
    from sqlalchemy import UniqueConstraint
    found = set()
    for t in Base.metadata.sorted_tables:
        if "organization_id" in t.c and t.name not in workspace.LEAVE_OUT:
            sets = [set(x.columns) for x in t.constraints if isinstance(x, UniqueConstraint)] + [set(i.columns) for i in t.indexes if i.unique and i.columns]
            found |= {(t.name, *sorted(c.name for c in s)) for s in sets if not any(c.name == "organization_id" or c.foreign_keys for c in s)}
    assert found == {("deliveries", "key")}
