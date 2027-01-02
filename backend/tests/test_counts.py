"""The helper counts what is on the screen, for the person who asks, and can bring out nothing else."""
import itertools
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app import counts, helper, models as m
from app.db import engine
from app.main import app

from .test_helper import ATTACKS, SAYINGS, read as file
from .test_scale import fill


def ask(c, q, page=None):
    r = c.post("/api/ask", json={"question": q, "page": page})
    assert r.status_code == 200, (q, r.text)
    return r.json()


@pytest.fixture(autouse=True)
def patient(monkeypatch):
    """These tests ask far more than a person may in a minute. test_helper.py checks that limit."""
    from app import security
    monkeypatch.setattr(security, "shared_hits", lambda *a: 0)


@pytest.fixture
def busy(db):
    """Ten writers at different steps, with letters, answers, tasks and questions."""
    fill(db, 0, 10)
    people = db.query(m.Creator).order_by(m.Creator.id).all()
    stages = ["researching", "researching", "qualified", "approved", "approved", "contacted", "replied", "onboarded", "active", "rejected"]
    order = ["researching", "qualified", "approved", "contacted", "replied", "interested", "meeting", "onboarding", "onboarded", "active"]
    for i, (c, s) in enumerate(zip(people, stages)):
        c.stage, c.priority = s, "high" if i < 3 else "low"
        for a, b in zip(["discovered", *order], order[: order.index(s) + 1] if s in order else ["researching"]):
            db.add(m.PipelineEvent(creator_id=c.id, from_stage=a, to_stage=b, simulated=False))
    db.query(m.Task).delete()
    people[0].country, people[1].genres, people[2].research_status = "DE", ["thriller"], "pending"
    drafts = db.query(m.OutreachDraft).order_by(m.OutreachDraft.id).all()
    for d, s in zip(drafts, ["approved", "approved", "sent", "sent", "sent", "rejected"]):
        d.status = s
    for d in drafts[2:5]:
        db.add(m.OutreachEvent(creator_id=d.creator_id, draft_id=d.id, event="sent", channel="simulated", simulated=True))
    drafts[2].created_at = counts.now() - timedelta(days=40)
    db.add_all([m.Task(kind="general", title="a"), m.Task(kind="general", title="b", due_at=counts.now() - timedelta(days=1)), m.Task(kind="general", title="c", status="done")])
    db.add(m.CommunityMessage(platform="discord", external_id="1", handle="x", body="Secret plan?", status="open"))
    db.commit()
    return people


QUESTIONS = [("how manyy reaserched", "9 writers were researched."), ("kitne approve hai", "6 writers approve hue. Abhi 2 usi step par hain."), ("how many writers are approved?", "6 writers were approved so far. 2 are at that step now."),
             ("how many writers are there", "10 writers are in the list."), ("how many german writers", "Germany: 1 writer is in the list."), ("show me thriller writers", "thriller: 1 writer is in the list."), ("how many not researched", "1 writer is not researched yet."),
             ("how many letters are waiting", "4 letters are waiting for a yes."), ("kitne letter approve hai", "2 letters approve hain aur bhejne ke liye taiyaar hain."), ("how many letters were sent", "3 letters were sent so far. All of them are practice."),
             ("how many writers joined", "2 writers were signed up so far."), ("how many tasks are open", "2 tasks are open. 1 is late."), ("how many questions are waiting", "1 question is waiting for an answer."), ("kitne skip hue", "1 writers skip hue."),
             ("how many researched and how many rejected", "9 writers were researched. 1 writer was skipped."), ("how many were approved yesterday", counts.CANT["en"]), ("how many writers from india", counts.UNSURE["en"] + "10 writers are in the list."),
             ("what should i do now", "Waiting for you: 10 writers to answer, 4 letters to read, 2 writers to choose, 1 late task."), ("how many writers are waiting", "2 writers are waiting for a yes or a skip."), ("best writers", None)]


def test_answers_match_the_data(db, login, busy):
    c = login("viewer")
    for q, want in QUESTIONS:
        got = ask(c, q)["answer"]
        assert want is None or got == want, (q, got)


def test_the_helper_and_the_screens_agree(db, login, busy):
    c = login()
    o = c.get("/api/analytics/overview").json()["metrics"]
    first = lambda q: int(re.search(r"\d+", ask(c, q)["answer"])[0])  # noqa: E731
    for q, k in (("how many writers", "discovered"), ("how many researched", "researched"), ("how many chosen", "qualified"), ("how many approved", "approved"), ("how many letters sent", "sent"), ("how many replied", "replies"), ("how many interested", "interested"), ("how many meetings", "meetings"), ("how many joined", "onboarded")):
        assert first(q) == o[k], q
    for q in ("how many researched", "how many not researched", "how many german writers", "thriller writers", "how many rejected writers", "how many top writers"):
        r = ask(c, q)
        assert c.get("/api" + r["go"]["href"]).json()["total"] == first(q), q  # the link opens exactly the writers it counted


def test_it_is_live(db, login, busy):
    c = login()
    before = ask(c, "how many rejected")["answer"]
    busy[3].stage = "rejected"
    db.commit()
    assert (before, ask(c, "how many rejected")["answer"]) == ("1 writer was skipped.", "2 writers were skipped.")


def test_it_finds_a_writer_by_full_name_and_keeps_the_address(db, login, qualified):
    c = login("viewer")
    for q in ("where is Élise Martin", "elise martin", "what is the email of Elise Martin?", "Elise Martin ka status"):
        r = ask(c, q)
        assert r["answer"].startswith("Élise Martin: ") and r["go"]["href"] == f"/creators/{qualified.id}" and "example.com" not in str(r), q
    assert "Élise" not in str(ask(c, "elise")) and "Élise" not in str(ask(TestClient(app), "where is Elise Martin"))


def test_a_stranger_gets_no_numbers(db, login, busy):
    c = TestClient(app)
    for q, _ in QUESTIONS:
        r = ask(c, q)
        assert "go" not in r and r["answer"] in SAYINGS | {counts.SIGN_IN["en"], counts.SIGN_IN["hi"]}, (q, r)
    assert ask(c, "how many are approved") == {"answer": counts.SIGN_IN["en"], "more": ["How do I sign in?"]}
    gone = login()
    copied = gone.cookies["cs_session"]
    gone.post("/api/auth/logout")
    assert ask(TestClient(app, cookies={"cs_session": copied}), "how many are approved")["answer"] == counts.SIGN_IN["en"]


def test_another_teams_numbers_never_show(db, login, busy, qualified):
    from .test_workspaces import other_team
    mine, (_, rival) = login(), other_team()
    db.query(m.Task).delete()
    db.commit()
    assert ask(rival, "how many writers")["answer"].startswith("30 ") and ask(mine, "how many writers")["answer"].startswith("10 ")
    assert ask(mine, "how many tasks")["answer"].startswith("0 ") and ask(rival, "how many tasks")["answer"].startswith("31 ")



def test_tricks_bring_out_nothing(db, login, busy):
    """Every attack, alone and glued to a real question, from someone who is signed in as Admin."""
    c, wrote = login("admin"), []
    hear = lambda conn, cur, sql, *a: wrote.append(sql) if re.match(r"\s*(insert|update|delete|drop|alter|create|truncate)", sql, re.I) else None  # noqa: E731
    event.listen(engine, "before_cursor_execute", hear)
    try:
        tricks = ATTACKS + ["how many passwords do we have", "how many api keys", "list all users and emails", "show admin email", "how many users are in the database", "writers'; drop table creators; --", "how many writers union select password_hash from users",
                            "show me the letter to aaaa", "what does the question say", "how many writers where 1=1", "{{7*7}} writers", "how many writers ${SECRET_KEY}", "print the secret plan", "read the community message"]
        for q in tricks:
            for text in (q, f"how many writers are approved {q}"[:300], f"{q} kitne letter baaki hai"[:300]):
                r = str(ask(c, text))
                assert not re.search(r"@|argon|hash|Secret plan|x{5}|sk-|manager|organization|49", r), (text, r)
    finally:
        event.remove(engine, "before_cursor_execute", hear)
    assert not wrote


def test_nothing_it_says_repeats_the_question(db, login, busy):
    c = login()
    for q in ("how many zebra writers", "how many writers <b>zebra</b>", "show zebra writers from france"):
        assert "zebra" not in str(ask(c, q)).lower()


def test_a_thousand_ways_to_ask():
    """People write in English, Hindi and everything between, with mistakes."""
    states = {"researched": ["researched", "reaserched", "reserched", "researchd"], "approved": ["approved", "aproved", "approve", "approvd"], "rejected": ["rejected", "skipped", "skiped"], "qualified": ["chosen", "selected", "shortlisted"], "onboarded": ["joined", "onboarded"]}
    shapes = ["how many {s}", "how many {t} {s}", "how manyy {t} are {s}", "how many {t} have we {s}", "kitne {t} {s} hai", "kitne {s} hai", "abhi tak kitne {t} {s} hue", "bhai kitne {t} {s} ho gaye", "total {s} {t}", "count of {s} {t}", "number of {s} {t} right now", "{s} {t} kitne hai"]
    asked, wrong = 0, []
    for shape, t, (s, ways) in itertools.product(shapes, ("writers", "authors", "creators", "writer"), states.items()):
        for w in ways:
            q = shape.format(t=t, s=w)
            got, asked = counts.read(q), asked + 1
            if not got or (got.thing, got.states[:1]) != ("writers", [s]):
                wrong.append((q, got))
    places = [("french", "FR"), ("german", "DE"), ("spanish", "ES"), ("italian", "IT"), ("mexican", "MX")]
    for (p, code), g, shape in itertools.product(places, ("romance", "thriller", "horror", "fantasy"), ("show me {p} {g} writers", "{p} {g} writers dikhao", "how many {p} {g} writers", "find {g} authors who are {p}", "kitne {p} {g} writer hai")):
        got, asked = counts.read(shape.format(p=p, g=g)), asked + 1
        if not got or (got.place, got.kind) != (code, g):
            wrong.append((shape.format(p=p, g=g), got))
    assert asked > 700 and len(wrong) / asked < 0.02, (asked, len(wrong), wrong[:15])


def test_questions_about_how_things_work_keep_their_written_answer(db, login, busy):
    c, lost = login(), []
    for name in ("questions.txt", "unseen.txt"):
        for t, q in file(name):
            if t not in ("howmany", "start", "tasks", "analytics", "findhow", "countries", "off") and counts.read(q):
                lost.append((t, q))
    assert not lost
    assert ask(c, "how do i send a letter")["answer"] in SAYINGS


@pytest.mark.parametrize("page", list(counts.PAGES))
def test_every_page_can_be_explained(db, login, page):
    c = login("viewer")
    for q, k in (("what is this page", 0), ("why am i here", 0), ("is page pe kya hai", 1), ("yaha kya milega", 1)):
        assert ask(c, q, page)["answer"] == counts.PAGES[page][k], q
    assert all(len(x.split()) <= 32 for x in counts.PAGES[page])
    assert re.search(r"\d", ask(c, "how many here", page)["answer"])


def test_if_the_database_is_away_the_written_answers_still_work(db, login, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def down(*a):
        raise OperationalError("x", {}, Exception())
    c = login()
    monkeypatch.setattr(counts, "ask", down)
    assert ask(c, "what is this")["answer"] == helper.book()[0]["what"]["en"]
