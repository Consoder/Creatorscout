"""Times the API on a large made-up library, so a bottleneck is measured and not guessed.

    python -m tests.bench build 20000      # fills the database creatorscout_bench (dropped and made again)
    python -m tests.bench run out.json     # times each endpoint, and the work behind the scenes
"""
import json
import os
import random
import statistics
import sys
import time
from contextlib import contextmanager
from pathlib import Path

URL = os.environ.get("BENCH_DATABASE_URL", "postgresql+psycopg://creatorscout:creatorscout@127.0.0.1:5433/creatorscout_bench")
os.environ.update(DATABASE_URL=URL, TASK_MODE="manual", LLM_PROVIDER="none", EMAIL_MODE="simulated", ENVIRONMENT="development", DEMO_EMAIL="viewer@example.com", DEMO_ROLES="member,manager,admin")

from sqlalchemy import create_engine, event, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

FIRST = "Anna Bruno Carla Diego Elena Felix Greta Hugo Irene Jonas Klara Luis Marta Nils Olga Pablo Rosa Stefan Teresa Ulrich Vera Walter Xenia Yves Zoe Amélie Bastien Chloé Dominik Estelle Fabian Gisèle Henrik Inés Joaquín Katrin Léon Mathis Noémie Oskar".split()
SYL = "ba be bi bo da de di do fa fe ga go ka ke ki ko la le li lo ma me mi mo na ne ni no pa pe ra re ri ro sa se si so ta te ti to va ve vi vo wa we za ze".split()
GENRES = "science_fiction fantasy romance mystery thriller horror historical young_adult drama literary".split()
PLACES = [("FR", "fr"), ("DE", "de"), ("ES", "es"), ("MX", "es"), ("IT", "it")]


def build(n: int):
    import subprocess
    url = make_url(URL)
    assert url.database.endswith("_bench"), "Refusing to rebuild a database that is not for timing"
    with create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{url.database}"'))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, capture_output=True)
    from sqlalchemy import insert as sa_insert
    from app import workspace
    from app import models as m
    from app.db import SessionLocal
    from app.models import now
    from datetime import timedelta
    from app.normalise import name_key, title_key
    from app.pipeline import STAGES
    from app.security import hash_password
    rnd, t0 = random.Random(7), now()
    word = lambda a, b: "".join(rnd.choice(SYL) for _ in range(rnd.randint(a, b)))  # noqa: E731
    with SessionLocal() as db:
        org = workspace.first_team(db) or workspace.create(db, "Bench").id
        db.info["org"] = org
        insert = lambda model: sa_insert(model).values(organization_id=org)  # noqa: E731
        db.execute(insert(m.User), [dict(email=f"{r}@example.com", name=r.title(), role=r, password_hash=hash_password(os.urandom(9).hex())) for r in ("viewer", "member", "manager", "admin")])
        db.execute(insert(m.Campaign), [dict(name=f"Campaign {i}", countries=[PLACES[i % 5][0]], languages=[PLACES[i % 5][1]], genres=[GENRES[i % 10]], sources=["wikidata"], status="active") for i in range(8)])
        C, W, S, E, K, L, D, V, O, T = ([] for _ in range(10))
        for i in range(1, n + 1):
            name, (land, lang), at = f"{rnd.choice(FIRST)} {word(2, 4).title()}", rnd.choice(PLACES), t0 - timedelta(days=rnd.randint(1, 90), minutes=rnd.randint(0, 900))
            far = rnd.choices(range(1, 10), [60, 14, 7, 7, 5, 3, 2, 1, 1])[0]
            fit = round(rnd.uniform(20, 95), 1)
            C.append(dict(name=name, name_key=name_key(name), country=land, languages=[lang], genres=rnd.sample(GENRES, 2), occupations=["novelist"], description="Made up for timing", wikidata_id=f"Q{i}", first_source="wikidata",
                          stage=STAGES[far], research_status="enriched", socials={}, research={"claims": [{"kind": "fact", "text": "x", "evidence_ids": [1]}]}, fit_score=fit, priority="high" if fit >= 70 else "medium" if fit >= 45 else "low", created_at=at,
                          website=f"https://{word(3, 5)}{i}.example.org" if i % 3 == 0 else None))
            for k in range(5):
                title = f"{word(2, 4)} {word(2, 4)} {k}".title()
                W.append(dict(creator_id=i, title=title, title_key=title_key(title), year=rnd.randint(1985, 2026), languages=[lang], genres=[], source="openlibrary", url=f"https://openlibrary.org/works/{i}-{k}"))
            S += [dict(creator_id=i, source="wikidata", url=f"https://www.wikidata.org/wiki/Q{i}", field=f, value="x") for f in ("name", "country", "genre")]
            for k in range(far + 1):
                E.append(dict(creator_id=i, from_stage=STAGES[k - 1] if k else None, to_stage=STAGES[k], simulated=k > 3, created_at=at + timedelta(hours=k * 9)))
            K.append(dict(creator_id=i, campaign_id=i % 8 + 1, model_version="v1", total=fit, priority="high", breakdown=[{"factor": "genre", "points": 1, "max": 25, "reason": "x", "label": "x"}]))
            L.append(dict(campaign_id=i % 8 + 1, creator_id=i, source="wikidata"))
            if far >= 2:
                D.append(dict(creator_id=i, campaign_id=i % 8 + 1, language="en", subject="Hello", body="Dear " + name + " " * 400, evidence=[], generated_by="template", status="sent" if far >= 4 else "pending"))
            if far >= 4:
                O.append(dict(creator_id=i, event="sent", channel="simulated", simulated=True)); V.append(dict(creator_id=i, direction="out", channel="simulated", body="Hello", simulated=True))
            if far >= 5:
                O.append(dict(creator_id=i, event="replied", channel="simulated", simulated=True)); V.append(dict(creator_id=i, direction="in", channel="simulated", body="Thanks, tell me more", category="requests_info", simulated=True))
            T.append(dict(kind="research", title=f"Research {name}", creator_id=i, assignee_id=i % 3 + 2, status="done" if far > 1 else "open", due_at=t0))
        for model, rows in ((m.Creator, C), (m.CreatorWork, W), (m.CreatorSource, S), (m.PipelineEvent, E), (m.CreatorScore, K), (m.CampaignCreator, L), (m.OutreachDraft, D), (m.OutreachEvent, O), (m.Conversation, V), (m.Task, T)):
            for a in range(0, len(rows), 5000):
                db.execute(insert(model), rows[a:a + 5000])
        db.commit()
    from app.db import engine
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("VACUUM ANALYZE"))
    print(f"{n} writers, {len(W)} books, {len(E)} events, {len(V)} messages")


@contextmanager
def counted(engine):
    seen = []
    add = lambda *a: seen.append(a[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", add)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", add)


PATHS = ["/home", "/creators?limit=50", "/creators?limit=1&stage=researching&priority=high,medium,low", "/creators?q=kola", "/creators?genre=fantasy&country=FR", "/creators?offset=15000", "/creators/77", "/pipeline", "/pipeline?campaign=3", "/analytics/overview", "/analytics/details",
         "/drafts?status=pending", "/conversations", "/tasks", "/campaigns", "/notifications", "/audit"]


def run(out: str):
    from fastapi.testclient import TestClient
    from app.db import SessionLocal, engine
    from app.main import app
    from app.models import Creator
    from app.services import creators as svc
    from app.discovery.base import AuthorRecord
    res, api = {}, TestClient(app)
    assert api.post("/api/auth/demo?role=admin").status_code == 200
    for path in PATHS:
        took = []
        with counted(engine) as seen:
            api.get("/api" + path)
            q = len(seen)
        for _ in range(3):
            t = time.perf_counter()
            r = api.get("/api" + path)
            took.append((time.perf_counter() - t) * 1000)
            if took[-1] > 3000:
                break
        assert r.status_code == 200, (path, r.text[:200])
        res[path] = {"ms": round(statistics.median(took)), "queries": q, "kb": round(len(r.content) / 1024)}
    with SessionLocal(info={"org": 1}) as db:  # nothing below is saved
        t, n = time.perf_counter(), 15
        for i in range(n):
            svc.ingest(db, AuthorRecord(name=f"Newcomer {SYL[i]}{SYL[i + 9]}ra Tamelo", source="wikidata", url="https://example.org", wikidata_id=f"Qnew{i}", country="FR"), None)
        res["save one new writer"] = {"ms": round((time.perf_counter() - t) * 1000 / n)}
        db.rollback()
        from sqlalchemy import select
        some = list(db.scalars(select(Creator).order_by(Creator.id).limit(300)))
        with counted(engine) as seen:
            t = time.perf_counter()
            (getattr(svc, "rescore_all", None) or (lambda d, rows: [svc.rescore(d, c) for c in rows]))(db, some)
            res["score 300 writers"] = {"ms": round((time.perf_counter() - t) * 1000), "queries": len(seen)}
        db.rollback()
    Path(out).write_text(json.dumps(res, indent=1))
    for k, v in res.items():
        print(f"{k:62} {v['ms']:>7} ms {v.get('queries', ''):>6} queries {v.get('kb', ''):>6} KB")


if __name__ == "__main__":
    build(int(sys.argv[2])) if sys.argv[1] == "build" else run(sys.argv[2])
