import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import accounts, workspace
from ..config import get_settings
from ..db import EVERYONE, SessionLocal, enter, get_db
from ..models import NO_LOGIN, Organization, SignedIn, User, now
from ..schemas import Code, Forgot, Login, Password, PasswordAndCode, PasswordChange, Reset, UserIn, UserPatch
from ..security import COOKIE, ROLES, Admin, Viewer, allow, audit, current_user, hash_password, not_demo, person_limit, rate_limit, verify_password, visitor
from ..services import post
from .common import get_or_404

router = APIRouter(tags=["users"])
log = logging.getLogger("creatorscout.accounts")
DUMMY = hash_password("not-a-real-password")


def public(u: User):
    return {k: getattr(u, k) for k in ("id", "name", "email", "role", "active", "mfa_on", "created_at")}


def sign_in(u: User, request: Request, response: Response, db: Session, action: str, demo: bool = False):
    s = get_settings()
    enter(db, u.organization_id)
    response.set_cookie(COOKIE, accounts.open_session(db, u, request.headers.get("user-agent", ""), demo), max_age=s.session_hours * 3600, httponly=True, samesite="lax", secure=s.environment == "production")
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
        allow("demo-copy", visitor(request), 10, 3600)
        try:
            here = workspace.copy(db, u.organization_id).id
        except workspace.Full as e:
            raise HTTPException(503, str(e))
    if here:
        enter(db, here)
        u = db.scalar(select(User).where(User.email == u.email, User.role == role))
    return sign_in(u, request, response, db, "login.demo", demo=True)


@router.post("/auth/login", dependencies=[rate_limit("login", 10, 60)])
def login(body: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(func.lower(User.email) == body.email.lower(), User.password_hash != NO_LOGIN), execution_options=EVERYONE)
    ok = verify_password(u.password_hash if u else DUMMY, body.password)  # same work either way
    if not (u and ok and u.active):
        raise HTTPException(401, "That email and password don't match an active account")
    if u.mfa_on:
        if not body.code:
            return JSONResponse({"detail": "Enter the code from your authenticator app", "code_needed": True}, 401)
        allow("code", u.id, 8, 900)  # reached only with the right password, so a stranger can't lock anyone out
        if not accounts.right_code(db, u, body.code):
            return JSONResponse({"detail": "That code is not right, or was used already", "code_needed": True}, 401)
    return sign_in(u, request, response, db, "login")


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Ends the session on the server too, so a copied cookie is worthless afterwards."""
    db.execute(delete(SignedIn).where(SignedIn.token_hash == accounts.fingerprint(request.cookies.get(COOKIE, ""))), execution_options={**EVERYONE, "synchronize_session": False})
    db.commit()
    response.delete_cookie(COOKIE)


@router.post("/auth/forgot", status_code=204, dependencies=[rate_limit("forgot", 5, 900)])
def forgot(body: Forgot, later: BackgroundTasks):
    """Always the same answer, just as fast, so it doesn't tell a stranger who has an account."""
    later.add_task(send_link, body.email)


def send_link(email: str):
    with SessionLocal() as db:
        u = db.scalar(select(User).where(func.lower(User.email) == email.lower(), User.password_hash != NO_LOGIN, User.active), execution_options=EVERYONE)
        if not u or not post.real():
            return
        enter(db, u.organization_id)
        link = accounts.reset_link(db, u)
        audit(db, u, "password.link", "user", u.id)
        db.commit()
    try:
        post.hand_over(get_settings().email_mode, u.email, "Choose a new password", f"Hello {u.name},\n\nopen this link to choose a new password. It works once, for 30 minutes.\n\n{link}\n\nIf you didn't ask for this, nothing has changed and you can ignore it.", uuid.uuid4().hex)
    except (post.NotSent, post.Unsure) as e:
        log.warning("A password link could not be sent: %s", type(e).__name__)


@router.post("/auth/reset", status_code=204, dependencies=[rate_limit("reset", 10, 900)])
def reset_password(body: Reset, db: Session = Depends(get_db)):
    u = accounts.use_link(db, body.token)
    if not u:
        raise HTTPException(410, "This link was used already or is too old. Ask for a new one")
    enter(db, u.organization_id)
    u.password_hash = hash_password(body.password)
    accounts.sign_out(db, u.id)
    audit(db, u, "password.reset", "user", u.id)
    db.commit()


@router.post("/auth/password", status_code=204, dependencies=[Depends(not_demo), person_limit("password", 8, 900)])
def change_password(body: PasswordChange, request: Request, user: User = Viewer, db: Session = Depends(get_db)):
    """Other devices are signed out."""
    if not verify_password(user.password_hash, body.current):
        raise HTTPException(403, "That is not your current password")
    user.password_hash = hash_password(body.password)
    accounts.sign_out(db, user.id, but=request.state.session.id)
    audit(db, user, "password.change", "user", user.id)
    db.commit()


@router.get("/auth/sessions", dependencies=[Depends(not_demo)])
def sessions(request: Request, user: User = Viewer, db: Session = Depends(get_db)):
    """Where this account is signed in."""
    return [{"id": x.id, "device": x.device, "created_at": x.created_at, "seen_at": x.seen_at, "this_one": x.id == request.state.session.id}
            for x in db.scalars(select(SignedIn).where(SignedIn.user_id == user.id, SignedIn.expires_at > now()).order_by(SignedIn.seen_at.desc()))]


@router.delete("/auth/sessions", status_code=204, dependencies=[Depends(not_demo)])
def end_others(request: Request, user: User = Viewer, db: Session = Depends(get_db)):
    """Signs out every other device."""
    accounts.sign_out(db, user.id, but=request.state.session.id)
    audit(db, user, "session.end_others", "user", user.id)
    db.commit()


@router.delete("/auth/sessions/{sid}", status_code=204, dependencies=[Depends(not_demo)])
def end_one(sid: int, user: User = Viewer, db: Session = Depends(get_db)):
    if not db.execute(delete(SignedIn).where(SignedIn.id == sid, SignedIn.user_id == user.id)).rowcount:
        raise HTTPException(404, "That device is not signed in")
    audit(db, user, "session.end", "user", user.id)
    db.commit()


@router.post("/auth/two-step/start", dependencies=[Depends(not_demo), person_limit("password", 8, 900)])
def two_step_start(body: Password, user: User = Viewer, db: Session = Depends(get_db)):
    """A key and a picture for an authenticator app. Nothing changes until a code from the app is confirmed."""
    if not verify_password(user.password_hash, body.password):
        raise HTTPException(403, "That is not your password")
    if user.mfa_on:
        raise HTTPException(409, "Two-step sign-in is already on")
    out = accounts.start_two_step(user)
    db.commit()
    return out


@router.post("/auth/two-step/confirm", dependencies=[Depends(not_demo)])
def two_step_confirm(body: Code, request: Request, user: User = Viewer, db: Session = Depends(get_db)):
    """Turns it on, signs out other devices, and returns the spare codes once."""
    allow("code", user.id, 8, 900)
    if user.mfa_on or not accounts.right_code(db, user, body.code):
        raise HTTPException(422, "That code is not right. Check the time on your phone and try the next one")
    db.refresh(user)
    spare = accounts.finish_two_step(user)
    accounts.sign_out(db, user.id, but=request.state.session.id)
    audit(db, user, "two_step.on", "user", user.id)
    db.commit()
    return {"spare_codes": spare}


@router.post("/auth/two-step/off", status_code=204, dependencies=[Depends(not_demo), person_limit("password", 8, 900)])
def two_step_off(body: PasswordAndCode, user: User = Viewer, db: Session = Depends(get_db)):
    allow("code", user.id, 8, 900)
    if not verify_password(user.password_hash, body.password) or not accounts.right_code(db, user, body.code):
        raise HTTPException(403, "The password or the code is not right")
    db.refresh(user)
    accounts.stop_two_step(user)
    audit(db, user, "two_step.off", "user", user.id)
    db.commit()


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
    sign_in(db.scalar(select(User).where(User.email == user.email)), request, response, db, "login.demo", demo=True)
    db.execute(delete(Organization).where(Organization.id == here, Organization.id != new.id))
    db.commit()


@router.get("/auth/me")
def me(request: Request, user: User = Viewer, db: Session = Depends(get_db)):
    org = db.get(Organization, user.organization_id)
    return {**public(user), "demo": request.state.session.demo, "workspace": {"name": org.name, "kind": org.kind}}


@router.get("/users")
def users(user: User = Viewer, db: Session = Depends(get_db)):
    rows = [public(u) for u in db.scalars(select(User).order_by(User.name))]
    for r in rows:
        if user.role != "admin" and r["id"] != user.id:
            del r["mfa_on"]  # who is easier to break into is not everyone's business
    return rows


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
    if body.active is False:
        accounts.sign_out(db, u.id)
    audit(db, user, "user.update", "user", u.id, **changes)
    db.commit()
    return public(u)


@router.post("/users/{uid}/reset-link", dependencies=[Depends(not_demo), person_limit("reset-link", 10, 900)])
def make_link(uid: int, user: User = Admin, db: Session = Depends(get_db)):
    """For someone who can't get email: an admin hands them the link. It is shown once and works once."""
    u = get_or_404(db, User, uid, "User")
    link = accounts.reset_link(db, u)
    audit(db, user, "password.link", "user", u.id)
    db.commit()
    return {"link": link}


@router.post("/users/{uid}/two-step/off", status_code=204, dependencies=[Depends(not_demo)])
def lost_phone(uid: int, user: User = Admin, db: Session = Depends(get_db)):
    """For someone who lost both the phone and the spare codes. They are signed out everywhere."""
    u = get_or_404(db, User, uid, "User")
    if u.id == user.id:
        raise HTTPException(400, "Turn off your own in your settings")
    accounts.stop_two_step(u)
    accounts.sign_out(db, u.id)
    audit(db, user, "two_step.admin_off", "user", u.id)
    db.commit()
