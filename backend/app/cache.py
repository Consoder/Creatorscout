"""A shared cache in Redis for the heavy number pages. Off unless CACHE_URL is set, and never needed: without Redis the answer is simply worked out again.

Nothing stale is served. Each workspace has a version number, which is part of every key. Saving anything in a
workspace raises it, so old answers are never looked up again and expire by themselves.
"""
import hashlib
import json
import logging
from functools import lru_cache

from fastapi.encoders import jsonable_encoder
from sqlalchemy import event

from .breaker import Open, breaker
from .config import get_settings
from .db import SessionLocal

log = logging.getLogger("creatorscout.cache")
KEEP = 60  # seconds. Some numbers depend on the clock, such as "overdue"


@lru_cache(1)
def _redis():
    import redis
    return redis.Redis.from_url(get_settings().cache_url, socket_timeout=0.25, socket_connect_timeout=0.25, decode_responses=True)


def _ask(what):
    """Redis is a helper: if it is slow or down, carry on without it."""
    import redis
    try:
        with breaker("cache").watch(redis.RedisError):
            return what(_redis())
    except Open:
        return None
    except redis.RedisError as e:
        log.warning("The cache did not answer (%s)", type(e).__name__)
        return None


def _version(org: int) -> str:
    return f"v:{org}"


def remember(db, name: str, work, **args):
    """The saved answer for these arguments, or `work()`."""
    if not get_settings().cache_url:
        return work()
    org = db.info["org"]
    # Read before the work starts. If someone saves meanwhile, this answer is filed under the old number and never found.
    version = _ask(lambda r: r.get(_version(org)) or "0")
    if version is None:
        return work()
    key = f"a:{org}:{version}:{name}:" + hashlib.sha256(json.dumps(args, sort_keys=True).encode()).hexdigest()[:16]
    saved = _ask(lambda r: r.get(key))
    if saved:
        return json.loads(saved)
    out = jsonable_encoder(work())
    _ask(lambda r: r.set(key, json.dumps(out), ex=KEEP))
    return out


@event.listens_for(SessionLocal, "after_flush")
def _rows_changed(db, *_):
    db.info["changed"] = True


@event.listens_for(SessionLocal, "do_orm_execute")
def _bulk_change(state):
    if state.is_update or state.is_delete or state.is_insert:
        state.session.info["changed"] = True


@event.listens_for(SessionLocal, "after_commit")
def _forget(db):
    org = db.info.get("org")
    if db.info.pop("changed", False) and org and get_settings().cache_url:
        _ask(lambda r: r.pipeline().incr(_version(org)).expire(_version(org), 7 * 86400).execute())


@event.listens_for(SessionLocal, "after_rollback")
def _nothing_changed(db):
    db.info.pop("changed", None)
