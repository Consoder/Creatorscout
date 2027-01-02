import os

# pytest -n 4 runs four groups of tests at once, each in its own database.
_group = os.environ.get("PYTEST_XDIST_WORKER", "")
os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://creatorscout:creatorscout@127.0.0.1:5433/creatorscout_test").replace("_test", f"{_group and '_' + _group}_test"),
                  TASK_MODE="manual", LLM_PROVIDER="none", LLM_MODEL="", EMAIL_MODE="simulated", INGEST_TOKEN="test-ingest", DEMO_EMAIL="", ENVIRONMENT="development")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app import models as m, watch, workspace
from app.config import get_settings
from app.db import Base, SessionLocal, engine, set_limits
from app.discovery.base import AuthorRecord, WorkRecord
from app.main import app
from app.security import hash_password

watch.EVERY = 1e9  # request times are saved when a test says so, not in the middle of another one
HASH = hash_password("correct horse battery")


@pytest.fixture(scope="session")
def schema():
    url = make_url(get_settings().database_url)
    assert url.database.endswith("_test"), "Tests wipe the database, so they only run on one named *_test"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        if not c.scalar(text("select 1 from pg_database where datname=:d"), {"d": url.database}):
            c.execute(text(f'create database "{url.database}"'))
        c.execute(text(f'alter database "{url.database}" set synchronous_commit = off'))  # throwaway data: don't wait for the disk
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        set_limits(c)
    engine.dispose()  # only new connections get them


@pytest.fixture(autouse=True)
def reset_limits(schema):
    with engine.begin() as c:
        c.execute(m.RateHit.__table__.delete())


@pytest.fixture
def db(schema):
    """A session inside a fresh team workspace."""
    with SessionLocal() as s:
        workspace.create(s, "Test team")
        s.commit()
        yield s
    with engine.begin() as c:  # deletes are far quicker than truncating every table
        for t in reversed(Base.metadata.sorted_tables):
            c.execute(t.delete())


@pytest.fixture
def login(db):
    def make(role="manager"):
        db.add(m.User(email=f"{role}@example.com", name=role.title(), role=role, password_hash=HASH))
        db.commit()
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"email": f"{role}@example.com", "password": "correct horse battery"}).status_code == 200
        return c
    return make


def author(name="Élise Martin", **kw):
    d = dict(source="wikidata", url="https://www.wikidata.org/wiki/Q1", wikidata_id="Q1", country="FR", languages=["fr"], genres=["romance"],
             description="French novelist", contact_email="elise@example.com", works=[WorkRecord("Le Jardin, tome 1", "https://openlibrary.org/works/1", 2023, ["fr"], ["Romance"])])
    r = AuthorRecord(name=name, **{**d, **kw})
    for f in ("name", "country", "description", "contact_email"):
        r.fact(f, getattr(r, f))
    for g in r.genres:
        r.fact("genre", g)
    return r


@pytest.fixture
def qualified(db):
    """A researched creator, moved to qualified."""
    from app.pipeline import move
    from app.services import creators
    c, _ = creators.ingest(db, author(), None)
    creators.enrich(db, c)
    move(db, c, "qualified")
    db.commit()
    return c
