"""What we say about how sure we are, and whether the score deserves trust."""
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy import select

from app import models as m
from app.confidence import judge
from app.models import now
from app.scoring import DEFAULT_WEIGHTS, FACTORS, ScoreInput, score
from app.services import creators, evaluation

from .conftest import author


def who(**kw):
    return SimpleNamespace(**{**dict(verification="unverified", wikidata_id=None, openlibrary_id=None, country="FR", genres=["romance"], contact_email=None, contact_status=None, contact_checked_at=None), **kw})


def said(field, value, url="https://a.example/1", source="wikidata"):
    return {"field": field, "value": value, "url": url, "source": source}


def levels(c, evidence=(), works=(), twins=0):
    return {k: v["level"] for k, v in judge(c, list(evidence), list(works), twins, now()).items()}


def test_identity():
    assert [levels(c, twins=t)["identity"] for c, t in ((who(), 0), (who(wikidata_id="Q1"), 0), (who(wikidata_id="Q1", openlibrary_id="OL1A"), 0), (who(verification="verified"), 0), (who(wikidata_id="Q1", openlibrary_id="OL1A"), 1))] == ["low", "medium", "high", "high", "low"]


def test_nationality_counts_places_not_pages():
    one, same, other = said("country", "France"), said("country", "France", "https://www.a.example/2"), said("country", "France", "https://b.example")
    assert [levels(who(), e)["nationality"] for e in ([one], [one, same], [one, other], [one, said("country", "Belgium", "https://b.example")], [said("country", "France", source="manual")], [])] == ["medium", "medium", "high", "low", "high", "low"]
    assert levels(who(country=None))["nationality"] == "unknown"


def test_genre_and_books():
    book = lambda g="romance", y=2020: {"genres": [g], "year": y}  # noqa: E731
    got = levels(who(), [said("genre", "romance")], [book()] * 5)
    assert (got["genre"], got["publications"]) == ("high", "high")
    assert levels(who(), [], [book()] * 2)["genre"] == "medium" and levels(who(), [said("genre", "romance")], [book("horror")])["genre"] == "low"
    assert levels(who(), [], [book(y=None)] * 9)["publications"] == "medium" and levels(who(genres=[]))["genre"] == levels(who())["publications"] == "unknown"


@pytest.mark.parametrize("status,age,level", [("verified", 1, "high"), ("verified", 200, "medium"), ("discovered", 0, "medium"), ("unverified", 0, "low"), ("bounced", 0, "low")])
def test_contact(status, age, level):
    assert levels(who(contact_email="a@b.example", contact_status=status, contact_checked_at=now() - timedelta(days=age)))["contact"] == level


def test_a_missing_fact_is_shown_as_unknown_and_never_as_a_bad_sign():
    empty = score(ScoreInput())
    assert empty["total"] == 0 and sum(r["unknown"] for r in empty["breakdown"]) == 100  # everything is open
    full = score(ScoreInput(genres=["romance"], languages=["fr"], country="FR", work_years=[2024, 2025, 2026], website=True, wikipedia=True, socials=1, contact=True, description=True))
    assert sum(r["unknown"] for r in full["breakdown"]) == 0
    for known in (dict(genres=["horror"]), dict(work_years=[None] * 4), dict(country="FR"), dict(website=True, work_years=[1990])):
        for r in score(ScoreInput(**known, target_genres=["romance"]))["breakdown"]:
            assert 0 <= r["unknown"] and r["points"] + r["unknown"] <= r["max"] + 0.05, r
    wrong = score(ScoreInput(genres=["horror"], target_genres=["romance"]))["breakdown"][0]
    assert wrong["unknown"] == 0 and wrong["points"] > 0  # known and off target is a real judgement


def test_the_creator_page_says_how_sure_it_is(db, login, qualified):
    got = login("viewer").get(f"/api/creators/{qualified.id}").json()
    assert set(got["confidence"]) == {"identity", "nationality", "genre", "publications", "contact"} and all(x["why"] for x in got["confidence"].values())
    assert "elise@" not in str(got)


# --- Does the score work? ---
def test_a_rate_comes_with_its_range():
    w = evaluation.wilson(3, 3)
    assert w["rate"] == 100 and 43 < w["low"] < 44 and w["high"] == 100  # the textbook value is 43.85
    assert evaluation.wilson(0, 0)["rate"] is None and evaluation.wilson(50, 100)["low"] == 40.4


def test_auc_by_hand():
    assert evaluation.auc([1, 2, 3, 4], [0, 0, 1, 1]) == 1 and evaluation.auc([4, 3, 2, 1], [0, 0, 1, 1]) == 0
    assert evaluation.auc([5, 5, 5, 5], [0, 1, 0, 1]) == 0.5 and evaluation.auc([1, 2], [1, 1]) is None
    rng = np.random.default_rng(1)
    s, y = rng.integers(0, 9, 80), rng.random(80) < 0.4
    pairs = [(a > b) + (a == b) / 2 for a in s[y] for b in s[~y]]
    assert abs(evaluation.auc(s, y) - np.mean(pairs)) < 1e-12


def people(n, truth, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.random((n, 6))
    return x, rng.random(n) < 1 / (1 + np.exp(-(x - 0.5) @ np.array(truth)))


def test_weights_are_learned_when_there_is_something_to_learn():
    got = evaluation.suggest(*people(800, [0, 0, 9, 0, 0, 0]), DEFAULT_WEIGHTS)
    assert got["after"] > got["before"] + 0.02 and max(got["weights"], key=got["weights"].get) == "serial"
    assert sum(got["weights"].values()) == 100 and min(got["weights"].values()) >= 0 and set(got["weights"]) == set(FACTORS)


def test_nothing_is_suggested_from_noise_or_from_a_few_rows():
    assert evaluation.suggest(*people(60, [0, 0, 9, 0, 0, 0]), DEFAULT_WEIGHTS) is None
    assert sum(evaluation.suggest(*people(150, [0] * 6, seed), DEFAULT_WEIGHTS) is not None for seed in range(20)) <= 8
    assert evaluation.suggest(*people(400, [v / 5 for v in DEFAULT_WEIGHTS.values()]), DEFAULT_WEIGHTS) is None  # today's weights are already right


def contacted(db, n, total, *, real=True, answer=None):
    """`n` writers who got a letter when their score was `total`. Their score became 99 afterwards."""
    at = now() - timedelta(days=5)
    for i in range(n):
        c = m.Creator(name=f"W{total}-{i}-{real}-{answer}", name_key=f"w{total}-{i}-{real}-{answer}", first_source="csv", stage="contacted", languages=[], genres=[], occupations=[], socials={}, research={})
        db.add(c)
        db.flush()
        parts = [{"factor": k, "points": w * total / 100, "max": w} for k, w in DEFAULT_WEIGHTS.items()]
        db.add_all([m.CreatorScore(creator_id=c.id, model_version="v1", total=total, priority="low", breakdown=parts, created_at=at - timedelta(days=1)),
                    m.CreatorScore(creator_id=c.id, model_version="v1", total=99, priority="high", breakdown=parts, created_at=at + timedelta(days=1)),
                    m.OutreachEvent(creator_id=c.id, event="sent", channel="email", simulated=not real, created_at=at)])
        if answer:
            db.add(m.Conversation(creator_id=c.id, direction="in", channel="email", body="x", category=answer, simulated=not real))
    db.commit()


def test_only_real_letters_count_and_by_the_score_of_that_day(db, login):
    contacted(db, 30, 80, answer="interested")
    contacted(db, 30, 20)
    contacted(db, 5, 20, answer="not_interested")
    contacted(db, 40, 20, real=False, answer="interested")
    got = login("viewer").get("/api/analytics/evaluation").json()
    t = {x["key"]: x for x in got["outcomes"]}
    assert got["real_letters"] == 65 and (t["replied"]["yes"], t["positive"]["yes"]) == (35, 30)
    assert [b["n"] for b in t["positive"]["bands"]] == [30, 0, 35] and t["positive"]["orders_right"] == 100 and t["positive"]["bands"][1]["rate"] is None
    assert got["suggestion"] is None and not t["onboarded"]["enough"] and t["onboarded"]["orders_right"] is None


def test_the_demo_has_no_real_outcomes_to_show(db, login, qualified):
    from app.services import outreach
    d = outreach.generate(db, qualified)
    outreach.approve(db, d, None)
    outreach.send(db, d, None)
    outreach.record_reply(db, qualified, "Oui !", simulated=True)
    db.commit()
    got = login("viewer").get("/api/analytics/evaluation").json()
    assert got["real_letters"] == 0 and all(x["n"] == 0 for x in got["outcomes"] if x["key"] != "qualified") and got["suggestion"] is None


def test_a_person_saying_yes_or_no_is_the_first_outcome(db, login):
    api, ids = login("manager"), []
    for i in range(4):
        c, _ = creators.ingest(db, author(f"Writer {i}", wikidata_id=f"Q{i + 10}"), None)
        creators.enrich(db, c, fetch=False)
        ids.append(c.id)
    db.commit()
    assert {db.get(m.Creator, i).stage for i in ids} == {"researching"}
    for i, s in zip(ids, ("qualified", "qualified", "qualified", "rejected")):
        assert api.post(f"/api/creators/{i}/stage", json={"stage": s, "reason": "x"}).status_code == 200
    first = api.get("/api/analytics/evaluation").json()["outcomes"][0]
    assert (first["key"], first["n"], first["yes"], first["enough"]) == ("qualified", 4, 3, False)
