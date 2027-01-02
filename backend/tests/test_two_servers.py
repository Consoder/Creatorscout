"""Two real copies of the API on one database, as behind a load balancer. Whatever one does, the other knows."""
import os
import socket
import subprocess
import sys
import time
import uuid

import httpx
import pytest
from sqlalchemy import func, select

from app import models as m

from .conftest import HASH


def free() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def pair(db):
    db.add(m.User(email="two@example.com", name="Two", role="manager", password_hash=HASH))
    db.commit()
    ports = [free(), free()]
    runs = [subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(p), "--log-level", "warning"], env=os.environ.copy(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for p in ports]
    try:
        for p in ports:
            for _ in range(200):
                try:
                    if httpx.get(f"http://127.0.0.1:{p}/api/health", timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.2)
            else:
                pytest.fail("A server did not start")
        yield [httpx.Client(base_url=f"http://127.0.0.1:{p}/api", timeout=20) for p in ports]
    finally:
        for r in runs:
            r.terminate()
            r.wait(10)


def test_two_copies_behave_like_one(db, pair):
    a, b = pair
    assert a.post("/auth/login", json={"email": "two@example.com", "password": "correct horse battery"}).status_code == 200
    b.cookies.set("cs_session", a.cookies["cs_session"])
    assert b.get("/auth/me").json()["email"] == "two@example.com"  # signed in on one, known to both

    camp, h = {"name": "One", "countries": ["FR"], "languages": ["fr"], "genres": ["romance"], "sources": ["wikidata"]}, {"Idempotency-Key": uuid.uuid4().hex}
    first, again = a.post("/campaigns", json=camp, headers=h), b.post("/campaigns", json=camp, headers=h)
    assert first.json() == again.json() and again.headers["idempotent-replay"] == "true" and db.scalar(select(func.count(m.Campaign.id))) == 1
    assert a.post("/ask", json={"question": "how many campaigns"}).json() == b.post("/ask", json={"question": "how many campaigns"}).json()

    codes = [(a, b)[i % 2].post("/ask", json={"question": "hi"}).status_code for i in range(40)]
    assert codes.count(200) <= 30 and 429 in codes[-4:]  # one limit for both, not one each

    a.post("/auth/logout")
    assert b.get("/auth/me").status_code == 401  # signed out on one, out on both
