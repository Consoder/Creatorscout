"""Deterministic rules: no database, no network."""
import httpx
import pytest

from app.config import Settings
from app.discovery import csv_import, http
from app.discovery.wikidata import parse_entity
from app.llm import tasks as ai
from app.llm.tasks import Claim, Research
from app.normalise import detect_genres, detect_series, name_key
from app.scoring import DEFAULT_WEIGHTS, ScoreInput, score


@pytest.mark.parametrize("a,b", [("Lévy, Marc", "Marc Levy"), ("GROSS  Günter", "Günter Groß"), ("Jean-Luc Coeur", "jean luc Cœur")])
def test_name_key_ignores_order_case_and_accents(a, b):
    assert name_key(a) == name_key(b)


def test_genres_from_four_languages():
    assert detect_genres(["Roman policier"]) == ["mystery"]
    assert detect_genres(["Liebesroman"]) == ["romance"]
    assert detect_genres(["ciencia ficción"]) == ["science_fiction"]
    assert detect_genres(["cookery"]) == []


def test_series_markers():
    assert detect_series("La quête, tome 3")
    assert detect_series("Twisted Love", ["Serie:Twisted"]) == "Twisted"
    assert detect_series("Band of Brothers") is None
    assert detect_series("Le livre de ma mère") is None


FULL = dict(genres=["romance"], languages=["fr"], country="FR", work_years=[2020, 2021, 2022, 2023] * 4, series_works=4, occupations=["screenwriter"], website=True, wikipedia=True,
            socials=1, contact=True, description=True, target_genres=["romance"], target_languages=["fr"], target_countries=["FR"])


def test_score_bounds_and_repeatability():
    best = score(ScoreInput(**FULL))
    assert best["total"] == 100 and best["priority"] == "high"
    assert best == score(ScoreInput(**FULL))
    empty = score(ScoreInput())
    assert empty["total"] == 0 and empty["priority"] == "needs_verification"
    assert sum(DEFAULT_WEIGHTS.values()) == 100


def test_breakdown_adds_up_and_weights_apply():
    r = score(ScoreInput(**{**FULL, "genres": ["horror", "romance"]}))
    assert round(sum(x["points"] for x in r["breakdown"]), 1) == r["total"]
    assert r["breakdown"][0]["points"] == 17.5
    w = {**DEFAULT_WEIGHTS, "genre": 45, "experience": 0}
    assert score(ScoreInput(**FULL), w)["breakdown"][0]["points"] == 45


def test_unknown_country_never_ranks_high():
    assert score(ScoreInput(**{**FULL, "country": None}))["priority"] == "needs_verification"


def test_facts_without_evidence_become_inferences():
    r = Research(summary="", serial_fiction="unknown", relevance="", missing=[], claims=[
        Claim(text="Won a prize", kind="fact", evidence_ids=[999]), Claim(text="Is French", kind="fact", evidence_ids=[1, 999])])
    a, b = ai.guard_claims(r, {1}).claims
    assert (a.kind, a.evidence_ids) == ("inference", [])
    assert (b.kind, b.evidence_ids) == ("fact", [1])


REPLIES = [("Oui, avec plaisir, cela m'intéresse", "interested"), ("Kein Interesse, danke", "not_interested"), ("No, gracias", "not_interested"), ("Please do not contact me again", "opt_out"),
           ("Merci de ne plus me contacter", "opt_out"), ("Bitte schreiben Sie mir nicht mehr an, kontaktieren Sie mich nicht mehr kontaktieren", "opt_out"), ("No me escriba más, no vuelva a escribir", "opt_out"),
           ("Could we schedule a call?", "requests_meeting"), ("¿Cómo funciona? Quisiera más información", "requests_info"), ("You have the wrong person", "wrong_contact"), ("Hmm.", "unclear")]


@pytest.mark.parametrize("text,want", REPLIES)
def test_reply_rules(text, want):
    assert ai.classify_reply(None, text)[0].category == want


def test_opt_out_phrase_overrides_the_model(monkeypatch):
    monkeypatch.setattr(ai, "generate", lambda *a: (ai.ReplyClass(category="interested", sentiment="positive", rationale=""), "fake/model"))
    out, by = ai.classify_reply(None, "Interesting, but please stop emailing me")
    assert out.category == "opt_out" and by == "rule:opt_out"


@pytest.mark.parametrize("lang", ["en", "fr", "de", "es"])
@pytest.mark.parametrize("kind", ["initial", "followup", "reply"])
@pytest.mark.parametrize("variant", ["work_led", "genre_led"])
def test_templates_pass_their_own_checks(lang, kind, variant):
    p = {"name": "Élise Martin", "genres": ["romance"], "work": "Le Jardin", "sender": "Creator Partnerships Team"}
    d, by = ai.outreach(None, p, lang, kind, variant)
    assert by == "template" and "{" not in d.body + d.subject
    assert ai.draft_warnings(d.subject, d.body, d.english_body, p, ["Le Jardin"]) == []


def test_draft_warnings_catch_invented_claims():
    w = ai.draft_warnings("Hi", "Hello Élise Martin, I loved your book “Made Up Title”.", None, {"name": "Élise Martin"}, ["Le Jardin"])
    assert len(w) == 2


def test_csv_parsing_reports_bad_rows():
    raw = "name;country;genres;languages\nAna Ruiz;México;romance, fantasía;español\n;FR;;\nBob;Atlantis;;".encode("cp1252")
    rows, bad = csv_import.parse(raw, "a.csv")
    assert [(r.name, r.country) for r in rows] == [("Ana Ruiz", "MX"), ("Bob", None)]
    assert rows[0].languages == ["es"] and set(rows[0].genres) == {"romance", "fantasy"}
    assert [b["row"] for b in bad] == [3, 4]
    with pytest.raises(http.SourceError):
        csv_import.parse(b"foo,bar\n1,2", "b.csv")


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:8000/", "http://169.254.169.254/latest", "http://10.0.0.1", "file:///etc/passwd", "http://[::1]/"])
def test_private_addresses_are_refused(url):
    with pytest.raises(http.SourceError):
        http.assert_public_url(url)


def test_wikidata_parsing_keeps_evidence_and_prefers_target_country():
    item = lambda q: {"rank": "normal", "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": q}}}}
    e = {"labels": {"en": {"value": "Paco T"}}, "descriptions": {"en": {"value": "writer"}}, "sitelinks": {"eswiki": {"title": "Paco T"}},
         "claims": {"P27": [item("Q29"), item("Q96")], "P1412": [item("Q1321")], "P136": [item("Q5")]}}
    r = parse_entity("Q9", e, {"Q1321": "Spanish", "Q5": "crime novel"}, ("MX",))
    assert (r.country, r.languages, r.genres) == ("MX", ["es"], ["mystery"])
    assert r.wikipedia_url == "https://es.wikipedia.org/wiki/Paco_T"
    assert {f.value for f in r.facts if f.field == "country"} == {"Spain", "Mexico"}
    assert all(f.url.startswith("https://") for f in r.facts)


def test_an_error_inside_a_200_is_not_an_empty_result(monkeypatch):
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    c = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"error": {"code": "maxlag"}})))
    with pytest.raises(http.SourceError, match="maxlag"):
        http.get_json(c, "https://example.com/api")


@pytest.mark.parametrize("model,ok", [("openrouter/free", True), ("z-ai/glm-5.3:free", True), ("openai/gpt-5", False), ("", False)])
def test_openrouter_is_limited_to_free_models(model, ok):
    make = lambda: Settings(_env_file=None, llm_provider="openai", openai_base_url="https://openrouter.ai/api/v1", llm_model=model)
    if ok:
        assert make().llm_model == model
    else:
        with pytest.raises(ValueError):
            make()


def test_gendered_titles_are_flagged():
    p = {"name": "Élise Martin"}
    assert any("Madame" in w for w in ai.draft_warnings("x", "Madame Élise Martin, bonjour", None, p, []))
