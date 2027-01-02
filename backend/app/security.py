import hmac
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .config import get_settings
from .db import EVERYONE, SessionLocal, enter, get_db
from .models import AuditLog, Organization, RateHit, User, now

COOKIE = "cs_session"
ROLES = ["viewer", "member", "manager", "admin"]
_ph = PasswordHasher()


def hash_password(p: str) -> str:
    return _ph.hash(p)


def verify_password(hashed: str, p: str) -> bool:
    try:
        return _ph.verify(hashed, p)
    except (VerificationError, InvalidHashError):
        return False


def make_token(user: User, demo: bool = False) -> str:
    s = get_settings()
    return jwt.encode({"sub": str(user.id), "demo": demo, "exp": datetime.now(timezone.utc) + timedelta(hours=s.session_hours)}, s.secret_key, "HS256")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue")
    try:
        uid = int(jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Your session has expired. Sign in again")
    found = db.execute(select(User, Organization).join(Organization, Organization.id == User.organization_id).where(User.id == uid), execution_options=EVERYONE).first()
    if not found or not found[0].active:
        raise HTTPException(401, "This account is not active")
    user, org = found
    enter(db, org.id)
    if org.kind == "demo" and org.used_at < now() - timedelta(minutes=5):
        org.used_at = now()  # copies nobody uses are deleted
        db.commit()
    return user


def not_demo(request: Request):
    """The demo has no real people to add, and nobody can sign in to a copy later."""
    if jwt.decode(request.cookies.get(COOKIE, ""), get_settings().secret_key, algorithms=["HS256"]).get("demo"):
        raise HTTPException(403, "People can't be changed in the demo")


def require(role: str):
    """Dependency: the user has at least this role."""
    def check(user: User = Depends(current_user)) -> User:
        if ROLES.index(user.role) < ROLES.index(role):
            raise HTTPException(403, f"This needs the {role} role. You are signed in as {user.role}")
        return user
    return check


Viewer, Member, Manager, Admin = (Depends(require(r)) for r in ROLES)

_hits: dict[str, deque] = defaultdict(deque)


def shared_hits(key: str, seconds: int) -> float:
    """Count this request in one atomic statement, so two copies of the API can never both read the old number.

    A sliding window counter: the part of the last slot still inside the window counts too, so a burst across the edge
    of two slots can't get twice the limit."""
    name, slot = hmac.new(get_settings().secret_key.encode(), key.encode(), "sha256").hexdigest(), int(time.time() // seconds)
    still_counts = 1 - time.time() % seconds / seconds
    with SessionLocal() as db:
        q = insert(RateHit).values(key=name, slot=slot, count=1)
        n = db.scalar(q.on_conflict_do_update(index_elements=["key", "slot"], set_={"count": RateHit.count + 1}).returning(RateHit.count))
        before = db.scalar(select(RateHit.count).where(RateHit.key == name, RateHit.slot == slot - 1)) or 0
        if n == 1:
            db.execute(delete(RateHit).where(RateHit.slot < slot - 1))
        db.commit()
    return n + before * still_counts


def rate_limit(bucket: str, limit: int, seconds: int):
    """At most `limit` requests per client. One API process counts in memory; several copies count together in the database."""
    def check(request: Request):
        # On Vercel every request arrives from its proxy, which sets this header itself and drops any copy a visitor sends.
        who = request.headers.get("x-real-ip") if os.environ.get("VERCEL") else request.client and request.client.host
        key = f"{bucket}:{who or '-'}"
        if get_settings().task_mode == "request":
            if shared_hits(key, seconds) > limit:
                raise HTTPException(429, "Too many requests. Wait a minute and try again")
            return
        q, t = _hits[key], time.monotonic()
        while q and q[0] < t - seconds:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many requests. Wait a minute and try again")
        q.append(t)
    return Depends(check)


def audit(db: Session, user: User | None, action: str, entity: str, entity_id: int | None = None, **detail):
    db.add(AuditLog(actor_id=user.id if user else None, action=action, entity=entity, entity_id=entity_id, detail=detail))
