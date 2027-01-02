"""Passwords, reset links, signed-in devices and two-step codes."""
import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote

import segno
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .db import EVERYONE
from .models import PasswordReset, SignedIn, User, now

LINK_LASTS = timedelta(minutes=30)


def fingerprint(token: str) -> str:
    """Only this is stored, so someone who reads the database can't use what they find."""
    return hashlib.sha256(token.encode()).hexdigest()


# --- Signed-in devices ----------------------------------------------------------------------------------------------
def device(agent: str) -> str:
    """'Chrome on Windows': enough to recognise a device, and nothing more is kept."""
    browser = next((n for n, p in (("Edge", "Edg"), ("Opera", "OPR/"), ("Firefox", "Firefox|FxiOS"), ("Chrome", "Chrome|CriOS"), ("Safari", "Safari")) if re.search(p, agent)), "A browser")
    system = next((n for n, p in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"), ("Mac", "Mac OS"), ("Linux", "Linux")) if re.search(p, agent)), "")
    return f"{browser} on {system}" if system else browser


def open_session(db: Session, user: User, agent: str, demo: bool = False) -> str:
    token = secrets.token_urlsafe(32)
    db.execute(delete(SignedIn).where(SignedIn.expires_at < now()))
    db.add(SignedIn(user_id=user.id, token_hash=fingerprint(token), demo=demo, device=device(agent), expires_at=now() + timedelta(hours=get_settings().session_hours)))
    return token


def sign_out(db: Session, user_id: int, but: int | None = None) -> int:
    """Ends every session of this person, or all but one."""
    return db.execute(delete(SignedIn).where(SignedIn.user_id == user_id, SignedIn.id != (but or 0))).rowcount


# --- Reset links ----------------------------------------------------------------------------------------------------
def reset_link(db: Session, user: User) -> str:
    """A link that works once, for half an hour. A newer link switches older ones off."""
    token = secrets.token_urlsafe(32)
    db.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))
    db.add(PasswordReset(user_id=user.id, token_hash=fingerprint(token), expires_at=now() + LINK_LASTS))
    # After '#', so the token never reaches a server log or another site.
    return f"{get_settings().public_url.rstrip('/')}/reset#{token}"


def use_link(db: Session, token: str) -> User | None:
    """One statement finds the link and uses it up, so two people with the same link can't both win."""
    uid = db.scalar(delete(PasswordReset).where(PasswordReset.token_hash == fingerprint(token), PasswordReset.expires_at > now()).returning(PasswordReset.user_id), execution_options={**EVERYONE, "synchronize_session": False})
    return db.scalar(select(User).where(User.id == uid, User.active), execution_options=EVERYONE) if uid else None


# --- Two-step codes (RFC 6238, what every authenticator app speaks) ---------------------------------------------------
STEP = 30


def _box() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hmac.new(get_settings().secret_key.encode(), b"two-step secrets", "sha256").digest()))


def code_at(secret: bytes, step: int, digits: int = 6) -> str:
    h = hmac.new(secret, struct.pack(">Q", step), "sha1").digest()
    at = h[-1] & 15
    return str((struct.unpack(">I", h[at:at + 4])[0] & 0x7FFFFFFF) % 10 ** digits).zfill(digits)


def start_two_step(user: User) -> dict:
    secret = secrets.token_bytes(20)
    user.mfa_secret, user.mfa_on, user.mfa_step = _box().encrypt(secret).decode(), False, 0
    key = base64.b32encode(secret).decode()
    return {"key": key, "qr": segno.make(f"otpauth://totp/CreatorScout:{quote(user.email)}?secret={key}&issuer=CreatorScout", error="m").svg_data_uri(scale=5, border=2)}


def right_code(db: Session, user: User, code: str) -> bool:
    """The code for now, or the one just before or after. Each works once, even if two people send it at the same moment."""
    code = code.replace(" ", "").replace("-", "").lower()
    if len(code) == 6 and code.isdigit() and user.mfa_secret:
        try:
            secret = _box().decrypt(user.mfa_secret.encode())
        except InvalidToken:  # SECRET_KEY was changed. A spare code still works
            return False
        at = int(time.time()) // STEP
        for step in (at, at - 1, at + 1):
            if hmac.compare_digest(code_at(secret, step), code):
                return bool(db.execute(update(User).where(User.id == user.id, User.mfa_step < step).values(mfa_step=step), execution_options=EVERYONE).rowcount)
        return False
    spare = fingerprint(code)
    locked = db.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True, **EVERYONE))
    if spare not in (locked.mfa_spare or []):
        return False
    locked.mfa_spare = [x for x in locked.mfa_spare if x != spare]
    return True


def finish_two_step(user: User) -> list[str]:
    """Ten spare codes for a lost phone. They are shown once."""
    codes = [secrets.token_hex(5) for _ in range(10)]
    user.mfa_on, user.mfa_spare = True, [fingerprint(c) for c in codes]
    return [f"{c[:5]}-{c[5:]}" for c in codes]


def stop_two_step(user: User):
    user.mfa_on, user.mfa_secret, user.mfa_spare, user.mfa_step = False, None, None, 0
