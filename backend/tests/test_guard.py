"""The layer every request passes."""
import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import guard, security
from app.config import get_settings
from app.main import app
from app.models import RateHit


@pytest.fixture
def client(db):
    return TestClient(app, raise_server_exceptions=False)


def test_each_answer_has_an_id_and_is_not_cached(client):
    r = client.get("/api/health", headers={"x-request-id": "trace-12345"})
    assert r.headers["x-request-id"] == "trace-12345" and r.headers["cache-control"] == "no-store"
    assert client.get("/api/health", headers={"x-request-id": "bad id\t{}"}).headers["x-request-id"] != "bad id\t{}"


def test_another_site_cannot_post(client):
    send = lambda site: client.post("/api/auth/logout", headers={"sec-fetch-site": site}).status_code  # noqa: E731
    assert [send("cross-site"), send("same-origin")] == [403, 204]


def test_a_huge_body_is_refused_even_without_a_length(client):
    assert client.post("/api/ask", content=b"x" * (guard.MAX_BODY + 1)).status_code == 413
    assert client.post("/api/ask", content=(b"x" * 500_000 for _ in range(12)), headers={"content-type": "application/json"}).status_code in (400, 413)  # FastAPI reports an interrupted body as 400


def test_a_crash_says_nothing_about_the_inside(client, monkeypatch, caplog):
    def boom(*_):
        raise RuntimeError("password=hunter2")
    monkeypatch.setattr("app.routers.ask.helper.ask", boom)
    r = client.post("/api/ask", json={"question": "hello"})
    assert r.status_code == 500 and "hunter2" not in r.text and "RuntimeError" not in r.text and r.headers["x-request-id"][:8] in r.text


def test_the_log_leaves_out_personal_details(client, monkeypatch):
    lines = []
    monkeypatch.setattr(guard.log, "info", lines.append)
    client.get("/api/creators?q=someone@example.com", headers={"x-real-ip": "203.0.113.9"})
    line = json.loads(lines[-1])
    assert line["path"] == "/api/creators" and line["status"] == 401
    assert "someone" not in lines[-1] and "203.0.113.9" not in lines[-1]


def test_copies_of_the_api_share_one_limit(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "task_mode", "request")
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(security.time, "time", lambda: 1_800_000_000.0)
    hit = lambda ip: client.post("/api/auth/demo", headers={"x-real-ip": ip}).status_code  # noqa: E731
    codes = []
    for _ in range(31):
        security._hits.clear()  # a fresh copy of the process each time
        codes.append(hit("203.0.113.1"))
    assert codes == [404] * 30 + [429] and hit("203.0.113.2") == 404
    assert db.scalar(select(func.count()).select_from(RateHit)) == 2
    assert not any("203.0.113" in k for k in db.scalars(select(RateHit.key)))
    monkeypatch.setattr(security.time, "time", lambda: 1_800_000_300.0)
    assert hit("203.0.113.1") == 404 and db.scalar(select(func.count()).select_from(RateHit)) == 1  # old counts are cleared


def test_a_crowd_waits_in_line_and_an_endless_line_is_told_so():
    import asyncio

    from app.guard import Bulkhead
    inside, most, codes = 0, 0, []

    async def work(scope, receive, send):
        nonlocal inside, most
        assert (await receive())["body"] == b"ab"[:1]
        inside += 1
        most = max(most, inside)
        await asyncio.sleep(0.02)
        inside -= 1
        await send({"type": "http.response.start", "status": 200, "headers": []})

    async def crowd():
        gate = Bulkhead(work, at_once=3, line=10)

        async def one():
            async def receive():
                return {"type": "http.request", "body": b"a", "more_body": False}

            async def send(message):
                if message["type"] == "http.response.start":
                    codes.append(message["status"])
            await gate({"type": "http"}, receive, send)
        await asyncio.gather(*(one() for _ in range(40)))
        await one()  # and it works again afterwards
    asyncio.run(crowd())
    assert most == 3 and codes.count(200) == 14 and codes.count(503) == 27


def test_every_route_that_can_call_a_model_for_a_guest_is_limited():
    from app.routers import creators, outreach
    for mod in (creators, outreach):
        for r in mod.router.routes:
            if r.path.endswith("/translate"):
                assert any(d.call.__qualname__.startswith("rate_limit") for d in r.dependant.dependencies), r.path
