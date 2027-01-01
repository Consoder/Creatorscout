"""The number of database questions must not grow with the number of writers."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import event, select

from app import models as m
from app.db import engine
from app.discovery.base import AuthorRecord
from app.services import creators, jobs, outreach
from app.similar import pieces

from .conftest import author


def fill(db, start, n):
    camp = db.scalar(select(m.Campaign)) or m.Campaign(name="C", countries=["FR"], languages=["fr"], genres=["romance"], sources=["wikidata"])
    db.add(camp)
    db.flush()
    for i in range(start, start + n):
        name = f"{chr(97 + i % 26) * 4} {chr(97 + i * 7 % 26) * 5} {chr(97 + i * 11 % 26) * 6}"
        c, _ = creators.ingest(db, author(name=name, wikidata_id=f"Q{i}", url="https://example.org", contact_email=None), camp)
        c.research_status = "enriched"
        db.add_all([m.OutreachDraft(creator_id=c.id, language="en", subject="s", body="b", evidence=[], generated_by="template"), m.Conversation(creator_id=c.id, direction="in", channel="simulated", body="hi", simulated=True)])
    db.commit()


def questions(call):
    seen = []
    add = lambda *a: seen.append(a[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", add)
    try:
        call()
    finally:
        event.remove(engine, "before_cursor_execute", add)
    return len(seen)


@pytest.mark.parametrize("path", ["/home", "/creators", "/creators?q=aa", "/pipeline", "/analytics/overview", "/analytics/details", "/drafts", "/conversations", "/tasks", "/campaigns", "/duplicates"])
def test_pages_ask_the_same_number_of_questions_for_more_writers(db, login, path):
    c = login("admin")
    fill(db, 0, 3)
    c.get("/api" + path)
    few = questions(lambda: c.get("/api" + path))
    fill(db, 3, 12)
    assert questions(lambda: c.get("/api" + path)) == few


def test_home_counts(db, login):
    fill(db, 0, 4)
    assert login("viewer").get("/api/home").json() == {"found": 4, "waiting": 0, "drafts": 4, "replies": 4, "simulated": True}


def test_a_near_twin_is_flagged_and_a_stranger_is_not(db):
    a, _ = creators.ingest(db, AuthorRecord(name="Margarethe Lindqvist", source="csv", url="", country="DE"), None)
    creators.ingest(db, AuthorRecord(name="Margarete Lindqvist", source="csv", url="", country="SE"), None)
    creators.ingest(db, AuthorRecord(name="Pablo Ibarra", source="csv", url="", country="ES"), None)
    pairs = list(db.scalars(select(m.DuplicatePair)))
    assert len(pairs) == 1 and pairs[0].a_id == a.id


def test_the_same_website_is_flagged_however_it_is_written(db):
    creators.ingest(db, AuthorRecord(name="Anna Berg", source="csv", url="", website="https://www.berg.example/"), None)
    creators.ingest(db, AuthorRecord(name="A. K. Lindholm", source="csv", url="", website="http://berg.example"), None)
    assert db.scalar(select(m.DuplicatePair.reason)) == "Same website"


def test_search_keys_follow_a_new_name(db):
    c, _ = creators.ingest(db, author(), None)
    c.name_key = "someone else"
    db.flush()
    db.refresh(c)
    assert c.name_parts == pieces("someone else")


def test_scores_are_refreshed_when_the_year_changes(db, qualified, monkeypatch):
    before = qualified.fit_score
    monkeypatch.setattr(creators, "now", lambda: datetime(2040, 1, 1, tzinfo=timezone.utc))
    job = jobs.enqueue(db, "daily")
    jobs.execute(job.id)
    db.expire_all()
    assert job.status == "done" and job.result["rescored"] == 1 and qualified.fit_score < before
