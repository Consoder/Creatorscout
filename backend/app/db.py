from sqlalchemy import ForeignKey, Table, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column, sessionmaker, with_loader_criteria
from sqlalchemy.sql import visitors

from .config import get_settings


class Base(DeclarativeBase):
    pass


class Tenant:
    """A row that belongs to one workspace."""
    @declared_attr
    def organization_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)


class Outside(RuntimeError):
    """Code tried to touch a workspace's rows without saying which workspace it works for, or another one's."""


# Prepared statements break behind a connection pooler, which is what hosted databases put in front.
def one_at_a_time(db, name: str):
    """Everyone who asks for the same name waits in line here, across all copies of the API, until this transaction ends."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:n, 0))"), {"n": name})


LIMITS = {"statement_timeout": "30s", "lock_timeout": "10s", "idle_in_transaction_session_timeout": "15min"}


def set_limits(connection):
    """Nothing may run, wait for a lock or sit on an open transaction forever. Saved with the account in this database, so
    it also holds behind a connection pooler, which refuses such settings from the app."""
    connection.execute(text("DO $$ BEGIN " + " ".join(f"EXECUTE format('ALTER ROLE %I IN DATABASE %I SET {k} = %L', current_user, current_database(), '{v}');" for k, v in LIMITS.items()) + " END $$"))


AT_ONCE = 8  # requests served together; jobs and the rate limiter use the connections left over
engine = create_engine(get_settings().database_url, pool_size=AT_ONCE, max_overflow=8, pool_pre_ping=True, pool_recycle=300, connect_args={"prepare_threshold": None})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
EVERYONE = {"everyone": True}  # execution option for the few questions that really are about all workspaces


def enter(db, organization_id: int):
    """From here on this session reads, changes and adds rows of this workspace only."""
    db.info["org"] = organization_id


@event.listens_for(SessionLocal, "do_orm_execute")
def _only_this_workspace(state):
    """Adds "and it belongs to this workspace" to every query, including each subquery, join, update and delete inside it.

    It happens here and not in each query, so a forgotten filter can't leak. A session that never said where it
    works gets an error instead of everyone's rows."""
    if state.execution_options.get("everyone") or state.is_insert:  # an insert without a workspace is refused by the table
        return
    org = state.session.info.get("org")
    if org is None:
        if any(isinstance(x, Table) and "organization_id" in x.c for x in visitors.iterate(state.statement)):
            raise Outside("This session has not entered a workspace")
        return
    state.statement = state.statement.options(with_loader_criteria(Tenant, lambda cls: cls.organization_id == org, include_aliases=True))


@event.listens_for(SessionLocal, "before_flush")
def _stamp(db, *_):
    org = db.info.get("org")
    for x in [*db.new, *db.dirty, *db.deleted]:
        if isinstance(x, Tenant):
            if x.organization_id is None:
                x.organization_id = org
            if x.organization_id != org:
                raise Outside(f"A {type(x).__name__} of another workspace can't be saved here")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
