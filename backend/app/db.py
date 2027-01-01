from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


# Prepared statements break behind a connection pooler, which is what hosted databases put in front.
def one_at_a_time(db, name: str):
    """Everyone who asks for the same name waits in line here, across all copies of the API, until this transaction ends."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:n, 0))"), {"n": name})


AT_ONCE = 8  # requests served together; jobs and the rate limiter use the connections left over
engine = create_engine(get_settings().database_url, pool_size=AT_ONCE, max_overflow=8, pool_pre_ping=True, pool_recycle=300, connect_args={"prepare_threshold": None})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
