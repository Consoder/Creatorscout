import hmac
import os
import time
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .accounts import fingerprint
from .config import get_settings
from .db import EVERYONE, SessionLocal, enter, get_db
from .models import AuditLog, Organization, RateHit, SignedIn, User, now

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


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue")
    found = db.execute(select(User, Organization, SignedIn).join(Organization, Organization.id == User.organization_id).join(SignedIn, SignedIn.user_id == User.id)
                       .where(SignedIn.token_hash == fingerprint(token), SignedIn.expires_at > now()), execution_options=EVERYONE).first()
    if not found:
        raise HTTPException(401, "Your session has ended. Sign in again")
    user, org, session = found
    if not user.active:
        raise HTTPException(401, "This account is not active")
    enter(db, org.id)
    request.state.session = session
    if session.seen_at < now() - timedelta(minutes=5):
        session.seen_at = org.used_at = now()  # demo copies nobody uses are deleted
        db.commit()
    return user


def not_demo(request: Request, _: User = Depends(current_user)):
    """The demo's accounts belong to everyone who visits, so nobody may change how they sign in."""
    if request.state.session.demo:
        raise HTTPException(403, "People can't be changed in the demo")


def require(role: str):
    """Dependency: the user has at least this role."""
    def check(request: Request, user: User = Depends(current_user)) -> User:
        if ROLES.index(user.role) < ROLES.index(role):
            raise HTTPException(403, f"This needs the {role} role. You are signed in as {user.role}")
        if role in ("manager", "admin") and get_settings().mfa_required and not (user.mfa_on or request.state.session.demo):
            raise HTTPException(403, "Turn on two-step sign-in in Settings first")
        return user
    return check


Viewer, Member, Manager, Admin = (Depends(require(r)) for r in ROLES)

LONGEST = 86400  # no limit looks back further than a day


def shared_hits(key: str, seconds: int) -> float:
    """Count this request in one atomic statement, so two copies of the API can never both read the old number.

    A sliding window counter: the part of the last slot still inside the window counts too, so a burst across the edge
    of two slots can't get twice the limit."""
    name, slot = hmac.new(get_settings().secret_key.encode(), key.encode(), "sha256").hexdigest(), int(time.time() // seconds) * seconds
    still_counts = 1 - time.time() % seconds / seconds
    with SessionLocal() as db:
        q = insert(RateHit).values(key=name, slot=slot, count=1)
        n = db.scalar(q.on_conflict_do_update(index_elements=["key", "slot"], set_={"count": RateHit.count + 1}).returning(RateHit.count))
        before = db.scalar(select(RateHit.count).where(RateHit.key == name, RateHit.slot == slot - seconds)) or 0
        if n == 1:
            db.execute(delete(RateHit).where(RateHit.slot < slot - LONGEST))
        db.commit()
    return n + before * still_counts


def allow(bucket: str, who, limit: int, seconds: int):
    """Counted in the database in every setup, so two copies of the API never allow twice as much."""
    if shared_hits(f"{bucket}:{who}", seconds) > limit:
        raise HTTPException(429, "Too many requests. Wait a minute and try again")


def visitor(request: Request) -> str:
    # On Vercel every request arrives from its proxy, which sets this header itself and drops any copy a visitor sends.
    return (request.headers.get("x-real-ip") if os.environ.get("VERCEL") else request.client and request.client.host) or "-"


def rate_limit(bucket: str, limit: int, seconds: int):
    """At most `limit` requests from one address."""
    def check(request: Request):
        allow(bucket, visitor(request), limit, seconds)
    return Depends(check)


def person_limit(bucket: str, limit: int, seconds: int):
    """At most `limit` requests from one signed-in person, wherever they are. An office that shares an address is not one person."""
    def check(user: User = Depends(current_user)):
        allow(bucket, f"user-{user.id}", limit, seconds)
    return Depends(check)


def audit(db: Session, user: User | None, action: str, entity: str, entity_id: int | None = None, **detail):
    db.add(AuditLog(actor_id=user.id if user else None, action=action, entity=entity, entity_id=entity_id, detail=detail))
