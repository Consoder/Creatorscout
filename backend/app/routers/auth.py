from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import workspace
from ..config import get_settings
from ..db import EVERYONE, enter, get_db
from ..models import NO_LOGIN, Organization, User
from ..schemas import Login, UserIn, UserPatch
from ..security import COOKIE, ROLES, Admin, Viewer, audit, current_user, hash_password, make_token, not_demo, rate_limit, verify_password
from .common import get_or_404, row

router = APIRouter(tags=["users"])
DUMMY = hash_password("not-a-real-password")


def public(u: User):
    return row(u, "password_hash")


def sign_in(u: User, response: Response, db: Session, action: str, demo: bool = False):
    s = get_settings()
    enter(db, u.organization_id)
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
    return db.scalar(select(User).where(func.lower(User.email) == email, User.password_hash != NO_LOGIN, User.role == role, User.active), execution_options=EVERYONE) if email else None


def copy_in_use(request: Request, db: Session) -> int | None:
    """The visitor's own demo workspace, if this browser has one."""
    try:
        user = current_user(request, db)
    except HTTPException:
        return None
    return user.organization_id if db.scalar(select(Organization.kind).where(Organization.id == user.organization_id)) == "demo" else None


@router.get("/auth/demo")
def demo_available(db: Session = Depends(get_db)):
    roles = [r for r in ROLES if demo_user(db, r)]
    return {"available": "viewer" in roles, "roles": roles}


@router.post("/auth/demo", dependencies=[rate_limit("demo", 30, 60)])
def demo(request: Request, response: Response, role: str = "viewer", db: Session = Depends(get_db)):
    """Anyone who can change things gets a private copy of the demo, and keeps it while trying the other roles."""
    u = demo_user(db, role)
    if not u:
        raise HTTPException(404, "The open demo is turned off. Sign in with an account")
    here = copy_in_use(request, db)
    if not here and role != "viewer":
        try:
            here = workspace.copy(db, u.organization_id).id
        except workspace.Full as e:
            raise HTTPException(503, str(e))
    if here:
        enter(db, here)
        u = db.scalar(select(User).where(User.email == u.email, User.role == role))
    return sign_in(u, response, db, "login.demo", demo=True)


@router.post("/auth/login", dependencies=[rate_limit("login", 10, 60)])
def login(body: Login, response: Response, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(func.lower(User.email) == body.email.lower(), User.password_hash != NO_LOGIN), execution_options=EVERYONE)
    ok = verify_password(u.password_hash if u else DUMMY, body.password)  # same work either way
    if not (u and ok and u.active):
        raise HTTPException(401, "That email and password don't match an active account")
    return sign_in(u, response, db, "login")


@router.post("/auth/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE)


@router.post("/auth/demo/reset", status_code=204, dependencies=[rate_limit("demo-copy", 10, 3600)])
def reset(request: Request, response: Response, user: User = Viewer, db: Session = Depends(get_db)):
    """Throws away the visitor's copy of the demo and starts a fresh one in the same role."""
    here = copy_in_use(request, db)
    original = demo_user(db, user.role)
    if not here or not original:
        raise HTTPException(409, "There is no demo copy to start over")
    try:
        new = workspace.copy(db, original.organization_id)
    except workspace.Full as e:
        raise HTTPException(503, str(e))
    sign_in(db.scalar(select(User).where(User.email == user.email)), response, db, "login.demo", demo=True)
    db.execute(delete(Organization).where(Organization.id == here, Organization.id != new.id))
    db.commit()


@router.get("/auth/me")
def me(user: User = Viewer, db: Session = Depends(get_db)):
    org = db.get(Organization, user.organization_id)
    return {**public(user), "workspace": {"name": org.name, "kind": org.kind}}


@router.get("/users")
def users(user: User = Viewer, db: Session = Depends(get_db)):
    return [public(u) for u in db.scalars(select(User).order_by(User.name))]


@router.post("/users", status_code=201, dependencies=[Depends(not_demo)])
def create(body: UserIn, user: User = Admin, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(func.lower(User.email) == body.email.lower(), User.password_hash != NO_LOGIN), execution_options=EVERYONE):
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
