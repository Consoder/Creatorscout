from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import User
from ..schemas import Login, UserIn, UserPatch
from ..security import COOKIE, ROLES, Admin, Viewer, audit, hash_password, make_token, not_demo, rate_limit, verify_password
from .common import get_or_404, row

router = APIRouter(tags=["users"])
DUMMY = hash_password("not-a-real-password")


def public(u: User):
    return row(u, "password_hash")


def sign_in(u: User, response: Response, db: Session, action: str, demo: bool = False):
    s = get_settings()
    response.set_cookie(COOKIE, make_token(u, demo), max_age=s.session_hours * 3600, httponly=True, samesite="lax", secure=s.environment == "production")
    audit(db, u, action, "user", u.id)
    db.commit()
    return public(u)


def demo_user(db: Session, role: str = "viewer"):
    """The account a visitor may open for this role, if the server allows it. An account whose role was changed is never opened."""
    s = get_settings()
    if role == "viewer":
        email = s.demo_email.lower()
    else:
        email = f"{role}@example.com" if s.email_mode == "simulated" and role in s.demo_roles.replace(" ", "").split(",") else ""
    return db.scalar(select(User).where(func.lower(User.email) == email, User.role == role, User.active)) if email else None


@router.get("/auth/demo")
def demo_available(db: Session = Depends(get_db)):
    roles = [r for r in ROLES if demo_user(db, r)]
    return {"available": "viewer" in roles, "roles": roles}


@router.post("/auth/demo", dependencies=[rate_limit("demo", 30, 60)])
def demo(response: Response, role: str = "viewer", db: Session = Depends(get_db)):
    u = demo_user(db, role)
    if not u:
        raise HTTPException(404, "The open demo is turned off. Sign in with an account")
    return sign_in(u, response, db, "login.demo", demo=True)


@router.post("/auth/login", dependencies=[rate_limit("login", 10, 60)])
def login(body: Login, response: Response, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    ok = verify_password(u.password_hash if u else DUMMY, body.password)  # same work either way
    if not (u and ok and u.active):
        raise HTTPException(401, "That email and password don't match an active account")
    return sign_in(u, response, db, "login")


@router.post("/auth/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE)


@router.get("/auth/me")
def me(user: User = Viewer):
    return public(user)


@router.get("/users")
def users(user: User = Viewer, db: Session = Depends(get_db)):
    return [public(u) for u in db.scalars(select(User).order_by(User.name))]


@router.post("/users", status_code=201, dependencies=[Depends(not_demo)])
def create(body: UserIn, user: User = Admin, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "Someone already uses that email")
    u = User(email=body.email.lower(), name=body.name, role=body.role, password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    audit(db, user, "user.create", "user", u.id, role=u.role)
    db.commit()
    return public(u)


@router.patch("/users/{uid}", dependencies=[Depends(not_demo)])
def update(uid: int, body: UserPatch, user: User = Admin, db: Session = Depends(get_db)):
    u = get_or_404(db, User, uid, "User")
    if u.id == user.id:
        raise HTTPException(400, "You can't change your own role or access")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(u, k, v)
    audit(db, user, "user.update", "user", u.id, **changes)
    db.commit()
    return public(u)
