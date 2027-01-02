"""The workflow through the real API and a real database."""
import smtplib
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import models as m
from app.config import get_settings
from app.discovery import http
from app.main import app
from app.pipeline import TransitionError, move
from app.services import analytics, creators, jobs, outreach, post

from .conftest import author

pytestmark = pytest.mark.usefixtures("schema")

CAMPAIGN = {"name": "French fiction", "countries": ["FR"], "languages": ["fr"], "genres": ["romance"], "sources": ["wikidata"], "discovery_limit": 10}


def run_jobs(db):
    while (i := db.scalar(select(m.Job.id).where(m.Job.status == "queued").order_by(m.Job.id).limit(1))):
        db.execute(update(m.Job).values(next_try_at=None))  # don't wait for the pause between tries
        db.commit()
        jobs.execute(i)
        db.expire_all()


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def send_one(api, c):
    d = api.post("/api/drafts", json={"creator_id": c.id, "language": "fr"}).json()
    assert api.post(f"/api/drafts/{d['id']}/approve").status_code == 200
    r = api.post(f"/api/drafts/{d['id']}/send")
    assert r.status_code == 200, r.text
    return d["id"]


def test_campaign_to_analytics(db, login, monkeypatch):
    api = login()
    monkeypatch.setitem(jobs.SOURCES, "wikidata", lambda q: [author(), author("Paul Durand", wikidata_id="Q2", url="https://www.wikidata.org/wiki/Q2")])
    camp = api.post("/api/campaigns", json=CAMPAIGN).json()
    api.post(f"/api/campaigns/{camp['id']}/discover")
    run_jobs(db)
    got = api.get(f"/api/campaigns/{camp['id']}").json()
    assert (got["creators"], got["enriched"], got["status"]) == (2, 2, "active")

    c = api.get("/api/creators", params={"q": "elise"}).json()["items"][0]
    full = api.get(f"/api/creators/{c['id']}").json()
    ids = {s["id"] for s in full["sources"]}
    facts = [x for x in full["research"]["claims"] if x["kind"] == "fact"]
    assert facts and all(x["evidence_ids"] and set(x["evidence_ids"]) <= ids for x in facts)
    assert full["scores"][0]["model_version"] == "v1"

    api.post(f"/api/creators/{c['id']}/stage", json={"stage": "qualified"})
    run_jobs(db)
    draft = api.get("/api/drafts", params={"status": "pending"}).json()[0]
    assert draft["creator_id"] == c["id"] and draft["language"] == "fr" and draft["generated_by"] == "template"
    assert api.post(f"/api/drafts/{draft['id']}/send").status_code == 409
    api.post(f"/api/drafts/{draft['id']}/approve")
    assert api.post(f"/api/drafts/{draft['id']}/send").json()["status"] == "sent"
    assert api.post(f"/api/drafts/{draft['id']}/send").status_code == 409
    rep = api.post("/api/conversations/reply", json={"creator_id": c["id"], "body": "Oui, avec plaisir !", "simulated": True}).json()
    assert rep["category"] == "interested"
    o = api.get("/api/analytics/overview").json()
    assert o["metrics"] == {"discovered": 2, "researched": 2, "qualified": 1, "approved": 1, "sent": 1, "replies": 1, "interested": 1, "meetings": 0, "onboarded": 0}
    assert o["simulated"] == {"sent": 1, "replies": 1}
    for s in ("meeting", "onboarding", "onboarded", "active"):
        assert api.post(f"/api/creators/{c['id']}/stage", json={"stage": s}).status_code == 200
    d = api.get("/api/analytics/details").json()
    assert d["durations"]["onboarded"] == 1 and d["country"][0]["reply_rate"] == 100


def test_rerunning_discovery_and_import_creates_nothing_new(db, login, monkeypatch):
    api = login()
    monkeypatch.setitem(jobs.SOURCES, "wikidata", lambda q: [author()])
    cid = api.post("/api/campaigns", json=CAMPAIGN).json()["id"]
    f = {"file": ("a.csv", "name,country,website\nNora Weiss,DE,nora.example\n", "text/csv")}
    for n in range(3):
        api.post(f"/api/campaigns/{cid}/discover")
        run_jobs(db)
        assert api.post(f"/api/campaigns/{cid}/import", files=f).json()["created"] == (1 if n == 0 else 0)
        run_jobs(db)
    assert count(db, m.Creator) == 2 and count(db, m.CampaignCreator) == 2
    n = count(db, m.CreatorSource)
    creators.ingest(db, author(), None)
    assert count(db, m.CreatorSource) == n


def test_lookalikes_are_reviewed_then_merged(db, login):
    api = login()
    a, _ = creators.ingest(db, author(), None)
    b, _ = creators.ingest(db, author("Martin Elise", wikidata_id=None, source="csv", url="csv:x#row2", website="https://elise.example", contact_email=None), None)
    other, _ = creators.ingest(db, author("Élise Martin", wikidata_id="Q77"), None)
    db.commit()
    pairs = api.get("/api/duplicates").json()
    assert {(p["a_id"], p["b_id"]) for p in pairs} == {(a.id, b.id), (b.id, other.id)}  # a and other have different identities
    pid = next(p["id"] for p in pairs if p["a_id"] == a.id)
    assert api.post(f"/api/duplicates/{pid}/merge", params={"keep": a.id}).status_code == 200
    db.expire_all()
    assert db.get(m.Creator, b.id).merged_into_id == a.id and db.get(m.Creator, a.id).website == "https://elise.example"
    again, created = creators.ingest(db, author("Martin Elise", wikidata_id=None, source="csv", url="csv:x#row2", website="https://elise.example", contact_email=None), None)
    assert not created and again.id == a.id
    assert api.get(f"/api/creators/{b.id}").json() == {"merged_into_id": a.id}


def test_editing_an_approved_draft_needs_approval_again(login, qualified):
    api = login()
    d = api.post("/api/drafts", json={"creator_id": qualified.id}).json()["id"]
    api.post(f"/api/drafts/{d}/approve")
    r = api.put(f"/api/drafts/{d}", json={"subject": "New", "body": "Bonjour Élise Martin"}).json()
    assert r["status"] == "pending" and r["translation_stale"]
    assert api.post(f"/api/drafts/{d}/send").status_code == 409


def test_opt_out_is_permanent(db, login, qualified):
    api = login()
    send_one(api, qualified)
    api.post("/api/conversations/reply", json={"creator_id": qualified.id, "body": "Merci de ne plus me contacter."})
    c = api.get(f"/api/creators/{qualified.id}").json()
    assert c["suppressed"] and c["stage"] == "rejected" and c["allowed_stages"] == []
    assert api.post("/api/drafts", json={"creator_id": qualified.id}).status_code == 409
    assert api.post(f"/api/creators/{qualified.id}/stage", json={"stage": "researching"}).status_code == 409
    fresh, _ = creators.ingest(db, author("E. Martin", wikidata_id="Q500"), None)  # same email, new identity
    assert fresh.suppressed and fresh.stage == "rejected"


def test_stages_cannot_be_faked(db, login, qualified):
    api = login()
    assert api.post(f"/api/creators/{qualified.id}/stage", json={"stage": "contacted"}).status_code == 409
    assert api.post(f"/api/creators/{qualified.id}/stage", json={"stage": "onboarded"}).status_code == 409
    with pytest.raises(TransitionError):
        move(db, qualified, "approved")
    assert api.post("/api/conversations/reply", json={"creator_id": qualified.id, "body": "hi"}).status_code == 409


def test_roles(login, qualified):
    viewer, member = login("viewer"), login("member")
    d = member.post("/api/drafts", json={"creator_id": qualified.id}).json()["id"]
    assert member.post(f"/api/drafts/{d}/approve").status_code == 403
    assert viewer.post("/api/drafts", json={"creator_id": qualified.id}).status_code == 403
    seen = viewer.get(f"/api/creators/{qualified.id}")
    assert "elise@example.com" not in seen.text and seen.status_code == 200
    assert "elise@example.com" in member.get(f"/api/creators/{qualified.id}").text
    assert TestClient(app).get("/api/creators").status_code == 401
    assert viewer.get("/api/audit").status_code == 403


def test_login_is_rate_limited():
    c = TestClient(app)
    codes = [c.post("/api/auth/login", json={"email": "a@example.com", "password": "x"}).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_smtp_failure_sends_nothing_and_limit_holds(db, login, qualified, monkeypatch):
    s, sent = get_settings(), []
    for k, v in dict(email_mode="smtp", smtp_host="smtp.test", smtp_from="us@example.com", daily_send_limit=1).items():
        monkeypatch.setattr(s, k, v)

    class Refuses:
        def __init__(self, *a, **k): ...
        starttls = close = lambda self: None
        mail = rcpt = lambda self, who: (550, b"no such mailbox")
    monkeypatch.setattr(smtplib, "SMTP", Refuses)
    api = login()
    d = api.post("/api/drafts", json={"creator_id": qualified.id}).json()["id"]
    api.post(f"/api/drafts/{d}/approve")
    assert "confirmed the address" in api.post(f"/api/drafts/{d}/send").json()["detail"]
    qualified.contact_status = "verified"
    db.commit()
    assert api.post(f"/api/drafts/{d}/send").json()["status"] == "failed"
    db.expire_all()
    assert db.get(m.Creator, qualified.id).stage == "approved" and db.get(m.OutreachDraft, d).status == "failed"
    monkeypatch.setitem(post.hand_over.__globals__, "_smtp", lambda *a: sent.append(a[0]))
    send_one(api, qualified)
    assert sent == ["elise@example.com"] and not db.scalar(select(m.OutreachEvent.simulated).where(m.OutreachEvent.event == "sent"))
    f = api.post("/api/drafts", json={"creator_id": qualified.id, "kind": "followup"}).json()["id"]
    api.post(f"/api/drafts/{f}/approve")
    assert "limit" in api.post(f"/api/drafts/{f}/send").json()["detail"] and len(sent) == 1


def test_followups_are_queued_once_and_still_need_approval(db, login, qualified):
    send_one(login(), qualified)
    assert outreach.queue_followups(db) == 0
    db.scalar(select(m.OutreachEvent)).created_at = m.now() - timedelta(days=8)
    db.commit()
    db.expire_all()
    assert outreach.queue_followups(db) == 1
    assert outreach.queue_followups(db) == 0
    assert db.scalar(select(m.OutreachDraft.status).where(m.OutreachDraft.kind == "followup")) == "pending"


def test_one_bad_source_does_not_lose_the_other(db, login, monkeypatch):
    def down(q):
        raise http.SourceError("Open Library is down")
    monkeypatch.setitem(jobs.SOURCES, "wikidata", lambda q: [author()])
    monkeypatch.setitem(jobs.SOURCES, "openlibrary", down)
    api = login()
    cid = api.post("/api/campaigns", json={**CAMPAIGN, "sources": ["wikidata", "openlibrary"]}).json()["id"]
    api.post(f"/api/campaigns/{cid}/discover")
    run_jobs(db)
    j = next(x for x in api.get(f"/api/campaigns/{cid}").json()["jobs"] if x["kind"] == "discover")
    assert j["status"] == "done" and j["result"]["created"] == 1 and "down" in j["result"]["sources"]["openlibrary"]["error"]
    monkeypatch.setitem(jobs.SOURCES, "wikidata", down)
    api.post(f"/api/campaigns/{cid}/discover")
    run_jobs(db)
    assert api.get(f"/api/campaigns/{cid}").json()["latest_job"]["status"] == "failed"


def test_community_flow(db, login, qualified):
    api = login()
    api.post("/api/community/memberships", json={"creator_id": qualified.id, "platform": "discord", "handle": "elise_m"})
    msg = {"platform": "discord", "external_id": "1", "handle": "Elise_M", "body": "I am struggling to plan the next 20 episodes of my fantasy series.", "posted_at": "2026-01-01T00:00:00Z"}
    bot = TestClient(app)
    assert bot.post("/api/community/ingest", json={"messages": [msg]}).status_code == 401
    for want in (1, 0):
        assert bot.post("/api/community/ingest", json={"messages": [msg]}, headers={"X-Ingest-Token": "test-ingest"}).json()["created"] == want
    got = api.get("/api/community/messages").json()[0]
    assert got["creator"]["id"] == qualified.id and got["category"] == "writing_support" and got["guidance"] and got["suggestion"]
    jobs.enqueue(db, "daily")
    run_jobs(db)
    assert any(n["kind"] == "unanswered" for n in api.get("/api/notifications").json()["items"])
    api.post(f"/api/community/messages/{got['id']}/respond", json={"response": "Try blocks of five."})
    assert api.post(f"/api/community/messages/{got['id']}/resolve").json()["status"] == "resolved"
    assert api.get("/api/tasks", params={"kind": "community"}).json()["items"] == []


def test_scoring_versions(db, login, qualified):
    api = login("admin")
    w = dict(genre=40, experience=20, serial=10, market=10, presence=10, completeness=10)
    assert api.put("/api/scoring", json={"weights": {**w, "genre": 41}, "high": 70, "medium": 45}).status_code == 422
    assert api.put("/api/scoring", json={"weights": w, "high": 70, "medium": 45}).json() == {"version": "v2", "rescored": 1}
    assert [s["model_version"] for s in api.get(f"/api/creators/{qualified.id}").json()["scores"]] == ["v2", "v1"]


def test_retention_deletes_old_contact_details(db, qualified):
    assert creators.apply_retention(db, 180) == 0
    for e in db.scalars(select(m.PipelineEvent)):
        e.created_at = m.now() - timedelta(days=200)
    db.commit()
    assert creators.apply_retention(db, 180) == 1
    assert qualified.contact_email is None
    assert not db.scalar(select(m.CreatorSource.id).where(m.CreatorSource.field == "contact_email"))


def test_reports_are_idempotent(db, qualified):
    a, b = analytics.build_report(db, "weekly"), analytics.build_report(db, "weekly")
    assert a.id == b.id and "discovered" in a.narrative


def test_model_failure_falls_back_and_is_labelled(db, qualified, monkeypatch):
    from app.llm import provider
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "anthropic")
    monkeypatch.setattr(s, "anthropic_api_key", "test")

    def fail(*a):
        raise provider.LLMError("overloaded")
    monkeypatch.setattr(provider, "_anthropic", fail)
    d = outreach.generate(db, qualified)
    assert d.generated_by == "template"
    call = db.scalar(select(m.LLMCall))
    assert not call.ok and call.error == "overloaded"


def test_daily_ai_limit_and_bulk_work_use_templates(db, qualified, monkeypatch):
    from app.llm import provider
    s, calls = get_settings(), []
    monkeypatch.setattr(s, "llm_provider", "anthropic")
    monkeypatch.setattr(s, "anthropic_api_key", "test")
    monkeypatch.setattr(s, "llm_daily_limit", 1)
    monkeypatch.setattr(provider, "_anthropic", lambda model, sys, user, schema, usage: calls.append(1) or schema(subject="s", body="b", english_subject="s", english_body="b"))
    creators.enrich(db, qualified, fetch=False)
    assert calls == []
    assert outreach.generate(db, qualified).generated_by.startswith("ai:")
    assert outreach.generate(db, qualified).generated_by == "template" and len(calls) == 1
