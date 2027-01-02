"""Backups that are known to work, because restoring them is part of making them.

    python -m app.backup make backups/            # one file and a list of what must be in it
    python -m app.backup drill backups/x.dump     # restores it into a throwaway database and compares everything
    python -m app.backup restore backups/x.dump postgresql://…/new_empty_database

Needs pg_dump and pg_restore, the same version as the database or newer. PG_TOOLS can go in front of them,
for example PG_TOOLS="docker exec -i creatorscout-db-1". With BACKUP_KEY set, files are encrypted.
"""
import base64
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

from .config import get_settings


def _tool(name: str, url: URL, *args: str, **kw) -> subprocess.CompletedProcess:
    """The password travels in the environment, where other people on the machine can't list it."""
    before = shlex.split(os.environ.get("PG_TOOLS", ""))
    host, port = url.host or "localhost", str(url.port or 5432)
    if "exec" in before:  # the tool runs next to the database itself
        at = len(before) - 1
        host, port, before = "127.0.0.1", "5432", [*before[:at], "-e", "PGPASSWORD", "-e", "PGSSLMODE", before[at]]
    ssl = url.query.get("sslmode", "prefer")
    env = {**os.environ, "PGPASSWORD": url.password or "", "PGSSLMODE": ssl if isinstance(ssl, str) else ssl[0]}
    r = subprocess.run([*before, name, "-h", host, "-p", port, "-U", url.username or "postgres", *args], env=env, capture_output=True, **kw)
    if r.returncode:
        raise SystemExit(f"{name} failed: {r.stderr.decode(errors='replace')[-800:]}")
    return r


def _box() -> Fernet | None:
    key = os.environ.get("BACKUP_KEY", "")
    if key and len(key) < 32:
        raise SystemExit("BACKUP_KEY needs 32 characters or more")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest())) if key else None


def contents(conn) -> dict:
    """Every table with its number of rows and a fingerprint of all its values, in any order."""
    out = {}
    for t in conn.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")).all():
        n, mark = conn.execute(text(f'SELECT count(*), coalesce(sum(hashtextextended(x::text, 0)::numeric), 0)::text FROM public."{t}" x')).one()
        out[t] = [n, mark]
    return out


def make(folder: str) -> Path:
    url = make_url(get_settings().database_url)
    name = Path(folder) / f"{url.database}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.dump"
    name.parent.mkdir(parents=True, exist_ok=True)
    with create_engine(url).connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        # pg_dump and the count look at the same moment, even while people keep working.
        conn.execute(text("SET LOCAL idle_in_transaction_session_timeout = 0"))
        conn.execute(text("SET LOCAL statement_timeout = 0"))
        moment = conn.scalar(text("SELECT pg_export_snapshot()"))
        data = _tool("pg_dump", url, "-Fc", "--no-owner", "--no-privileges", f"--snapshot={moment}", url.database).stdout
        have = contents(conn)
    box = _box()
    name.write_bytes(box.encrypt(data) if box else data)
    name.with_suffix(".json").write_text(json.dumps({"made_at": datetime.now(timezone.utc).isoformat(), "encrypted": bool(box), "sha256": hashlib.sha256(name.read_bytes()).hexdigest(), "tables": have}, indent=1))
    print(f"{name}: {len(data) / 1e6:.1f} MB, {len(have)} tables, {sum(n for n, _ in have.values())} rows{', encrypted' if box else ''}")
    return name


def _load(file: str) -> tuple[bytes, dict]:
    raw, note = Path(file).read_bytes(), json.loads(Path(file).with_suffix(".json").read_text())
    if hashlib.sha256(raw).hexdigest() != note["sha256"]:
        raise SystemExit("This file is damaged: it is not the one that was saved")
    if not note["encrypted"]:
        return raw, note
    box = _box()
    if not box:
        raise SystemExit("This backup is encrypted. Set BACKUP_KEY")
    return box.decrypt(raw), note


def restore(file: str, target: str | URL) -> dict:
    """Only into an empty database, so a slip can't overwrite anything. Returns what differs from the backup."""
    data, note = _load(file)
    url = make_url(target).set(drivername="postgresql+psycopg")
    engine = create_engine(url)
    with engine.connect() as conn:
        if conn.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")):
            raise SystemExit("That database is not empty. Restore into a new one")
    _tool("pg_restore", url, "--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction", "-d", url.database, input=data)
    with engine.connect() as conn:
        got = contents(conn)
    engine.dispose()
    return {t: {"saved": note["tables"].get(t), "restored": got.get(t)} for t in sorted({*note["tables"], *got}) if note["tables"].get(t) != got.get(t)}


def drill(file: str) -> bool:
    url, start = make_url(get_settings().database_url), time.perf_counter()
    spare = f"restore_drill_{os.getpid()}"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{spare}"'))
    try:
        wrong = restore(file, url.set(database=spare))
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE "{spare}" WITH (FORCE)'))
    for t, x in wrong.items():
        print(f"DIFFERENT {t}: {x}")
    print(f"{'FAILED' if wrong else 'OK'}: restored and compared in {time.perf_counter() - start:.0f} seconds")
    return not wrong


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["make", folder]:
            make(folder)
        case ["drill", file]:
            sys.exit(0 if drill(file) else 1)
        case ["restore", file, target]:
            wrong = restore(file, target)
            print("Everything is there. Now run: alembic upgrade head" if not wrong else f"DIFFERENT: {wrong}")
            sys.exit(1 if wrong else 0)
        case _:
            raise SystemExit(__doc__)
