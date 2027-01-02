"""Workspaces: making one for a team, and giving each demo visitor a private copy of the demo.

    python -m app.workspace "Team name" boss@example.org "Their name"     # a new, empty workspace with its first admin

A copy holds everything the demo holds, under new ids. Visitors can change all of it and nobody else sees it.
It is deleted after a day without use. Guests can't change anything, so they look at the original.
"""
import json
import re
import secrets
import sys
from datetime import timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from .db import EVERYONE, Base, SessionLocal, enter, one_at_a_time
from .models import NO_LOGIN, Organization, User, now

IDLE = timedelta(hours=24)
BUSY = timedelta(hours=1)
MOST = 40  # copies kept at once: about 3 MB each
LEAVE_OUT = {"llm_calls", "sessions", "password_resets", "answers"}
LINKS = {r"(/creators/)(\d+)": "creators", r"(creator=)(\d+)": "creators", r"(/campaigns/)(\d+)": "campaigns", r"(campaign=)(\d+)": "campaigns", r"^(high:)(\d+)$": "creators", r"^(unanswered:)(\d+)$": "community_messages"}
ENTITIES = {"creator": "creators", "campaign": "campaigns", "draft": "outreach_drafts", "task": "engagement_tasks", "community": "community_messages", "scoring": "scoring_configs"}
PARAMS = {"creator_id": "creators", "creator_ids": "creators", "draft_id": "outreach_drafts", "actor_id": "users"}


class Full(RuntimeError):
    pass


def first_team(db: Session) -> int | None:
    return db.scalar(select(Organization.id).where(Organization.kind == "team").order_by(Organization.id).limit(1))


def teams(db: Session) -> list[int]:
    return list(db.scalars(select(Organization.id).where(Organization.kind == "team").order_by(Organization.id)))


def create(db: Session, name: str, kind: str = "team") -> Organization:
    org = Organization(name=name[:120], kind=kind)
    db.add(org)
    db.flush()
    enter(db, org.id)
    return org


def sweep(db: Session, idle: timedelta = IDLE) -> int:
    """Deletes unused copies. Their rows go with them."""
    return db.execute(delete(Organization).where(Organization.kind == "demo", Organization.used_at < now() - idle).execution_options(synchronize_session=False)).rowcount


def _rewrite(table: str, r: dict, new: dict[str, dict[int, int]]):
    """Ids inside text and JSON, which the database doesn't know are ids. An id that wasn't copied becomes empty."""
    def linked(s):
        for pattern, target in LINKS.items():
            s = re.sub(pattern, lambda m: m[1] + str(new[target].get(int(m[2]), 0)), s)
        return s

    def params(d):
        return {k: (v if k not in PARAMS else [new[PARAMS[k]].get(i) for i in v] if isinstance(v, list) else new[PARAMS[k]].get(v)) for k, v in (d or {}).items()}
    if table == "creators" and (r["research"] or {}).get("claims"):
        facts = new["creator_sources"]
        r["research"] = {**r["research"], "claims": [{**c, "evidence_ids": [facts[i] for i in c.get("evidence_ids", []) if i in facts]} for c in r["research"]["claims"]]}
    elif table == "jobs":
        r["params"], r["result"] = params(r["params"]), params(r["result"])
    elif table == "notifications":
        r["link"], r["dedupe_key"] = r["link"] and linked(r["link"]), r["dedupe_key"] and linked(r["dedupe_key"])
    elif table == "audit_logs":
        r["entity_id"] = new[ENTITIES[r["entity"]]].get(r["entity_id"]) if r["entity"] in ENTITIES else None
    elif table == "deliveries":
        r.update(key=secrets.token_hex(16), provider_id=None)  # names one real letter, so a copy can't share it
    elif table == "users":
        r.update(password_hash=NO_LOGIN, mfa_on=False, mfa_secret=None, mfa_spare=None, mfa_step=0)


def _wanted(table: str, r: dict) -> bool:
    return not (table == "jobs" and r["status"] in ("queued", "running") or table == "audit_logs" and r["entity"] == "user")


def copy(db: Session, source: int) -> Organization:
    """A private copy of a workspace. Foreign keys are found from the table definitions, so a new table is copied without changes here."""
    one_at_a_time(db, "demo-copies")
    sweep(db)
    if db.scalar(select(func.count(Organization.id)).where(Organization.kind == "demo")) >= MOST:
        oldest = db.scalar(select(Organization.id).where(Organization.kind == "demo", Organization.used_at < now() - BUSY).order_by(Organization.used_at).limit(1))
        if not oldest:
            raise Full("Many people are trying the demo right now. Look around as a guest, or try again in a while")
        db.execute(delete(Organization).where(Organization.id == oldest))
    org = create(db, "Your demo", "demo")
    tables = [t for t in Base.metadata.sorted_tables if "organization_id" in t.c and t.name not in LEAVE_OUT]
    conn, rows, new = db.connection(), {}, {}
    for t in tables:
        if "id" in t.c:
            rows[t.name] = [r for r in map(dict, conn.execute(select(t).where(t.c.organization_id == source).order_by(t.c.id)).mappings()) if _wanted(t.name, r)]
    # New ids come from each table's own counter, so nothing added at the same moment can collide.
    for name, mine in rows.items():
        if mine:
            ids = conn.scalars(text(f"SELECT nextval(pg_get_serial_sequence('{name}', 'id')) FROM generate_series(1, :n)"), {"n": len(mine)}).all()
            new[name] = dict(zip((r["id"] for r in mine), ids))
        else:
            new[name] = {}
    for t in tables:
        mine = rows.get(t.name)
        if not mine:
            continue
        links = [(c.name, fk.column.table.name) for c in t.c for fk in c.foreign_keys if fk.column.table.name in new]
        for r in mine:
            r["id"], r["organization_id"] = new[t.name][r["id"]], org.id
            for col, target in links:
                r[col] = new[target].get(r[col]) if r[col] else None
            _rewrite(t.name, r, new)
        # One statement for the whole table: about ten times quicker than a message to the database for each row.
        conn.execute(text(f"INSERT INTO {t.name} SELECT * FROM json_populate_recordset(NULL::{t.name}, CAST(:rows AS json))"), {"rows": json.dumps(mine, default=lambda x: x.isoformat())})
    return org


def main():
    from .security import hash_password
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    name, email, person = sys.argv[1:]
    password = secrets.token_urlsafe(12)
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(func.lower(User.email) == email.lower(), User.password_hash != NO_LOGIN), execution_options=EVERYONE):
            raise SystemExit("Someone already uses that email")
        create(db, name)
        db.add(User(email=email.lower(), name=person, role="admin", password_hash=hash_password(password)))
        db.commit()
    print(f"Made the workspace {name}. {email} can sign in with: {password}")


if __name__ == "__main__":
    main()
