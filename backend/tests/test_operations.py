"""Breakers, repeated requests, the cache, time limits, numbers for the operator, tracing and backups."""
import asyncio
import json
import os
import shutil
import subprocess
import threading
import time
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app import breaker as b, cache, models as m, watch
from app.config import get_settings
from app.db import EVERYONE, SessionLocal, engine
from app.discovery import http
from app.main import app
from app.services import creators, jobs, post

from .conftest import author


@pytest.fixture(autouse=True)
def fresh():
    b._all.clear()
    watch.times.seen.clear()


# --- Circuit breakers ---
@pytest.fixture
def clock(monkeypatch):
    at = [1000.0]
    monkeypatch.setattr(b.time, "monotonic", lambda: at[0])
    return at


def knock(x, fails=True):
    try:
        with x.watch(OSError):
            if fails:
                raise OSError
        return "ok"
    except b.Open:
        return "open"
    except OSError:
        return "failed"


def test_a_breaker_opens_rests_and_closes_again(clock):
    x = b.Breaker("x")
    assert [knock(x) for _ in range(7)] == ["failed"] * 5 + ["open"] * 2 and x.state == "open"
    clock[0] += 31
    assert x.state == "half-open" and [knock(x), knock(x)] == ["failed", "open"]  # one try, and it rests again
    clock[0] += 31
    assert [knock(x, False), knock(x), knock(x, False)] == ["ok", "failed", "ok"] and x.state == "closed"


def test_only_one_caller_tries_a_service_that_was_down(clock):
    x = b.Breaker("x")
    for _ in range(5):
        knock(x)
    clock[0] += 31
    gate, inside, out = threading.Event(), threading.Event(), []

    def slow():
        with x.watch(OSError):
            inside.set()
            gate.wait(5)
    t = threading.Thread(target=slow)
    t.start()
    inside.wait(5)
    out = [knock(x, False) for _ in range(5)]
    gate.set()
    t.join()
    assert out == ["open"] * 5 and knock(x, False) == "ok"


def test_a_question_without_an_answer_is_not_a_failure():
    x = b.Breaker("x")
    for _ in range(9):
        with pytest.raises(KeyError), x.watch(OSError):
            raise KeyError
    assert x.state == "closed"


@pytest.mark.parametrize("status,asked", [(503, 15), (404, 9)])
def test_a_source_that_is_down_is_left_alone(monkeypatch, status, asked):
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    calls = []
    c = httpx.Client(transport=httpx.MockTransport(lambda r: calls.append(1) or httpx.Response(status)))
    for _ in range(9):
        with pytest.raises(http.SourceError):
            http.get_json(c, "https://books.example/x")
    assert len(calls) == asked  # 5 questions with 3 tries each, then silence


def test_a_model_that_is_down_makes_nobody_wait(db, qualified, monkeypatch):
    from app.llm import provider
    from app.services import outreach
    calls = []

    def down(*a):
        calls.append(1)
        raise provider.ModelDown("HTTP 503")
    for k, v in dict(llm_provider="openai", openai_api_key="x", llm_model="m").items():
        monkeypatch.setattr(get_settings(), k, v)
    monkeypatch.setattr(provider, "_openai", down)
    assert {outreach.generate(db, qualified).generated_by for _ in range(8)} == {"template"} and len(calls) == 5


def test_a_mail_service_that_is_down_is_left_alone(monkeypatch):
    for k, v in dict(email_mode="resend", resend_api_key="x", smtp_from="us@example.org").items():
        monkeypatch.setattr(get_settings(), k, v)
    calls = []
    monkeypatch.setattr(post.httpx, "post", lambda *a, **k: calls.append(1) or httpx.Response(503))
    for _ in range(8):
        with pytest.raises(post.NotSent) as e:
            post.hand_over("resend", "a@example.com", "s", "b", "k" * 32)
        assert e.value.again
    assert len(calls) == 5


# --- The same request twice ---
def campaign(name="One"):
    return {"name": name, "countries": ["FR"], "languages": ["fr"], "genres": ["romance"], "sources": ["wikidata"]}


def test_a_repeated_request_is_done_once(db, login):
    c, h = login(), {"Idempotency-Key": uuid.uuid4().hex}
    a, again = (c.post("/api/campaigns", json=campaign(), headers=h) for _ in range(2))
    assert (a.status_code, a.json()) == (again.status_code, again.json()) and again.headers["idempotent-replay"] == "true" and "idempotent-replay" not in a.headers
    assert c.post("/api/campaigns", json=campaign("Two"), headers=h).status_code == 422
    assert c.post("/api/campaigns", json=campaign(), headers={"Idempotency-Key": "short"}).status_code == 400
    c.post("/api/campaigns", json=campaign())
    assert db.scalar(select(func.count(m.Campaign.id))) == 2  # without a key nothing changes


def test_ten_at_once_do_it_once(db, login):
    c, h = login(), {"Idempotency-Key": uuid.uuid4().hex}

    async def ten():  # in one event loop, as on a real server
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test", cookies={"cs_session": c.cookies["cs_session"]}) as x:
            return [r.status_code for r in await asyncio.gather(*(x.post("/api/campaigns", json=campaign(), headers=h) for _ in range(10)))]
    codes = asyncio.run(ten())
    assert set(codes) <= {201, 409} and 201 in codes and db.scalar(select(func.count(m.Campaign.id))) == 1


def test_a_failed_request_can_be_tried_again(db, login, qualified):
    c, h, url = login(), {"Idempotency-Key": uuid.uuid4().hex}, f"/api/creators/{qualified.id}/stage"
    assert c.post(url, json={"stage": "onboarded"}, headers=h).status_code == 409
    assert db.scalar(select(func.count(m.Answer.id))) == 0
    assert c.post(url, json={"stage": "onboarded"}, headers=h).status_code == 409


def test_saved_answers_belong_to_one_session(db, login):
    a, other, h = login("manager"), login("member"), {"Idempotency-Key": uuid.uuid4().hex}
    first = a.post("/api/campaigns", json=campaign(), headers=h).json()["id"]
    assert other.post("/api/campaigns", json=campaign(), headers=h).json()["id"] != first
    copied = a.cookies["cs_session"]
    a.post("/api/auth/logout")
    assert TestClient(app, cookies={"cs_session": copied}).post("/api/campaigns", json=campaign(), headers=h).status_code == 401
    assert db.scalar(select(func.count(m.Answer.id))) == 1


# --- The cache ---
@pytest.fixture
def redis(monkeypatch):
    """The real Redis when it runs, in a database of its own."""
    import redis as lib
    url = os.environ.get("TEST_CACHE_URL", "redis://127.0.0.1:6380/9")
    r = lib.Redis.from_url(url, decode_responses=True, socket_connect_timeout=1)
    try:
        r.ping()
    except lib.RedisError:
        pytest.skip("Redis is not running")
    monkeypatch.setattr(get_settings(), "cache_url", url)
    cache._redis.cache_clear()
    yield r
    for k in r.scan_iter("[av]:*"):
        r.delete(k)
    cache._redis.cache_clear()


def test_numbers_are_saved_and_never_stale(db, login, redis, monkeypatch):
    from app.services import analytics
    c, runs, real = login(), [], analytics.overview
    monkeypatch.setattr(analytics, "overview", lambda *a: runs.append(1) or real(*a))
    look = lambda: c.get("/api/analytics/overview").json()  # noqa: E731
    first = look()
    assert look() == first and len(runs) == 1 and first["metrics"]["discovered"] == 0
    creators.ingest(db, author(), None)
    assert look()["metrics"]["discovered"] == 0  # not saved yet
    db.commit()
    assert look()["metrics"]["discovered"] == 1  # the very next look after saving
    db.query(m.Creator).update({"merged_into_id": None, "stage": "rejected"})
    db.rollback()
    n = len(runs)
    look()
    assert len(runs) == n  # a change that was undone clears nothing


def test_one_teams_answer_is_never_shown_to_another(db, login, redis):
    from .test_workspaces import other_team
    mine, before = login("admin"), None
    before = mine.get("/api/analytics/overview").json()
    _, rival = other_team()
    assert rival.get("/api/analytics/overview").json()["metrics"]["discovered"] == 30
    assert mine.get("/api/analytics/overview").json() == before


def test_without_redis_everything_still_works(db, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "cache_url", "redis://127.0.0.1:1/0")
    cache._redis.cache_clear()
    c = login()
    assert [c.get("/api/analytics/overview").status_code for _ in range(4)] == [200] * 4 and b.states()["cache"] == "open"
    cache._redis.cache_clear()


# --- Time limits ---
def test_no_question_to_the_database_runs_forever(db, login, monkeypatch):
    with engine.connect() as c:
        assert [c.scalar(text(f"SHOW {k}")) for k in ("statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout")] == ["30s", "10s", "15min"]
    from app.services import analytics

    def slow(db):
        db.execute(text("SET LOCAL statement_timeout = '50ms'"))
        db.execute(text("SELECT pg_sleep(5)"))
    monkeypatch.setattr(analytics, "home", slow)
    r = login().get("/api/home")
    assert r.status_code == 503 and "too long" in r.json()["detail"]


# --- Lists in pages ---
@pytest.mark.parametrize("path", ["/drafts", "/conversations", "/tasks", "/campaigns", "/notifications"])
def test_lists_come_in_pages(db, login, path):
    from .test_scale import fill
    c = login("admin")
    fill(db, 0, 5)
    for i in range(4):
        db.add_all([m.Campaign(name=f"C{i}", countries=[], languages=[], genres=[], sources=[]), m.Notification(kind="x", title=str(i))])
    db.commit()
    items = lambda r: r.json() if isinstance(r.json(), list) else r.json()["items"]  # noqa: E731
    whole = c.get(f"/api{path}")
    n = int(whole.headers["x-total-count"])
    parts = [c.get(f"/api{path}?limit=2&offset={k}") for k in range(0, n, 2)]
    assert n >= 4 and len(items(whole)) == n and [x for p in parts for x in items(p)] == items(whole)
    assert {p.headers["x-total-count"] for p in parts} == {str(n)} and c.get(f"/api{path}?limit=0").status_code == 422


# --- Numbers for the operator ---
def test_percentiles():
    c = {}
    for ms in range(1, 1001):
        c[watch.bucket(ms)] = c.get(watch.bucket(ms), 0) + 1
    for q, true in ((0.5, 500), (0.95, 950), (0.99, 990)):
        assert true <= watch.percentile(c, q) <= true * 1.25 + 1
    assert watch.percentile({}, 0.95) is None and watch.percentile({watch.bucket(0.2): 1}, 0.95) == 1


def test_times_from_two_servers_add_up(db, login):
    c = login("admin")
    one, two = watch.Times(), watch.Times()
    for t in (one, two):
        for _ in range(50):
            t.add("/api/x/{id}", 200, 40)
        t.flush()
    two.add("/api/x/{id}", 500, 4000)
    two.flush()
    s = watch.speed(db)
    assert s["routes"]["/api/x/{id}"]["requests"] == 101 and s["routes"]["/api/x/{id}"]["failed"] == 1 and 40 <= s["all"]["p95_ms"] <= 50
    assert c.get("/api/speed").json()["requests"] == 101 and login("manager").get("/api/speed").status_code == 403


def test_each_page_is_one_line_whatever_the_number(db, login, qualified):
    c = login()
    watch.times.seen.clear()
    c.get(f"/api/creators/{qualified.id}")
    c.get("/api/creators/999999")
    c.get("/api/nothing/here")
    assert {r for _, r, _, _ in watch.times.seen} == {"/api/creators/{cid}", "unknown address"}


def test_an_error_is_counted_without_its_message(db, login, monkeypatch):
    from app.services import analytics
    monkeypatch.setattr(analytics, "home", lambda db: 1 / 0)
    c = login()
    c = TestClient(app, cookies=c.cookies, raise_server_exceptions=False)
    assert [c.get("/api/home").status_code for _ in range(2)] == [500, 500]
    g = db.scalars(select(m.ErrorGroup)).all()
    assert len(g) == 1 and (g[0].kind, g[0].route, g[0].n) == ("ZeroDivisionError", "GET /api/home", 2) and g[0].place == "routers/operations.py:home" and len(g[0].last_ref) == 32


def test_a_broken_job_is_counted_and_a_sleeping_source_is_not(db, monkeypatch):
    for kind, error in (("daily", ValueError("secret detail")), ("enrich", http.SourceError("down"))):
        def boom(*a, e=error):
            raise e
        monkeypatch.setitem(jobs.RUNNERS, kind, boom)
        jobs.execute(jobs.enqueue(db, kind).id)
    g = db.scalars(select(m.ErrorGroup)).all()
    assert [(x.kind, x.route) for x in g] == [("ValueError", "job daily")]


def test_the_metrics_page(db, login, monkeypatch, qualified):
    c = TestClient(app)
    assert c.get("/api/metrics").status_code == 404
    monkeypatch.setattr(get_settings(), "metrics_token", "t" * 32)
    assert c.get("/api/metrics").status_code == 401 and c.get("/api/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    jobs.enqueue(db, "daily")
    login().get("/api/home")
    r = c.get("/api/metrics", headers={"Authorization": "Bearer " + "t" * 32})
    assert r.status_code == 200 and 'creatorscout_jobs{status="queued"}' in r.text and 'route="/api/home",quantile="0.95"' in r.text
    import re
    for line in r.text.strip().split("\n"):
        assert re.fullmatch(r'# (HELP|TYPE) \S+ .+|[a-z_]+(\{[a-z]+="[^"]*"(,[a-z]+="[^"]*")*\})? [0-9.e+-]+', line), line
    assert qualified.name not in r.text


# --- Tracing ---
def test_spans_say_what_happened_and_hold_no_search_words():
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from fastapi import FastAPI

    from app import trace
    out, provider = InMemorySpanExporter(), trace.private_provider()
    provider.add_span_processor(SimpleSpanProcessor(out))
    small = FastAPI(telemetry={"tracer_provider": provider, "logs": False})

    @small.get("/find/{n}")
    def find(n: int, q: str):
        return q
    TestClient(small).get("/find/3?q=Elise+Martin")
    spans = out.get_finished_spans()
    assert any(s.attributes.get("http.route") == "/find/{n}" for s in spans)
    assert "Elise" not in " ".join(s.to_json() for s in spans)


def test_tracing_is_off_by_default_and_follows_the_standard_setting(monkeypatch):
    from app import trace
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert trace.settings()["tracing"] is False
    monkeypatch.setattr(trace.trace, "set_tracer_provider", lambda p: None)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:4318")
    assert trace.settings()["auto_configure"] is True and trace.settings()["logs"] is False


# --- Backups ---
def tools() -> str | None:
    if os.environ.get("PG_TOOLS"):
        return os.environ["PG_TOOLS"]
    if shutil.which("pg_dump"):
        return ""
    if shutil.which("docker") and subprocess.run(["docker", "exec", "pocketproject-db-1", "pg_dump", "--version"], capture_output=True).returncode == 0:
        return "docker exec -i pocketproject-db-1"


def test_a_backup_comes_back_whole_and_damage_is_noticed(db, qualified, tmp_path, monkeypatch, capsys):
    from app import backup
    if (t := tools()) is None:
        pytest.skip("pg_dump is not here")
    monkeypatch.setenv("PG_TOOLS", t)
    monkeypatch.setenv("BACKUP_KEY", "k" * 40)
    f = backup.make(str(tmp_path))
    assert b"PGDMP" not in f.read_bytes()[:20] and qualified.name not in f.with_suffix(".json").read_text()
    assert backup.drill(str(f)) and "OK" in capsys.readouterr().out
    note = json.loads(f.with_suffix(".json").read_text())
    note["tables"]["creators"][1] = "0"  # as if one value had changed on the way
    f.with_suffix(".json").write_text(json.dumps(note))
    assert not backup.drill(str(f)) and "DIFFERENT creators" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="not empty"):
        backup.restore(str(f), get_settings().database_url)
    f.write_bytes(f.read_bytes()[:-5])
    with pytest.raises(SystemExit, match="damaged"):
        backup.restore(str(f), "postgresql://x/y")
    with engine.connect() as c:
        assert not c.scalar(text("select count(*) from pg_database where datname like 'restore_drill_%'"))
