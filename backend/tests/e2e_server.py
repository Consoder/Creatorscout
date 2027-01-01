"""Starts the API for browser tests on a freshly built and seeded database whose name must end in _e2e."""
import os
import subprocess
import sys
from pathlib import Path

URL = os.environ.get("E2E_DATABASE_URL", "postgresql+psycopg://creatorscout:creatorscout@127.0.0.1:5433/creatorscout_e2e")
os.environ.update(DATABASE_URL=URL, LLM_PROVIDER="none", EMAIL_MODE="simulated", DEMO_PASSWORD="e2e-password-123", SECRET_KEY="e2e-only-secret-key-not-for-production-use", INGEST_TOKEN="", DEMO_EMAIL="viewer@example.com", DEMO_ROLES="member,manager,admin")
os.chdir(Path(__file__).parent.parent)
sys.path.insert(0, os.getcwd())

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

url = make_url(URL)
assert url.database.endswith("_e2e"), "Refusing to rebuild a database that is not for browser tests"
with create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT").connect() as c:
    c.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
    c.execute(text(f'CREATE DATABASE "{url.database}"'))
subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
subprocess.run([sys.executable, "-m", "app.seed"], check=True)

import uvicorn  # noqa: E402

uvicorn.run("app.main:app", port=8100, log_level="warning", timeout_keep_alive=75)
