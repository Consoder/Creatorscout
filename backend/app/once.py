"""Makes a repeated request safe. A browser that lost the answer sends the same request again with the same
`Idempotency-Key`, and gets the first answer back instead of doing the work twice.

Answers are tied to the signed-in session: signing out deletes them, and nobody else can ask for them.
Failed requests are not kept, so a retry really tries again. Everything is deleted after an hour.
"""
import hashlib
from datetime import timedelta

from fastapi import HTTPException, Request
from fastapi.responses import Response
from fastapi.routing import APIRoute
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from starlette.concurrency import run_in_threadpool

from .accounts import fingerprint
from .db import EVERYONE, SessionLocal
from .models import Answer, SignedIn, now

KEEP, GAVE_UP = timedelta(hours=1), timedelta(minutes=5)
COOKIE, LONGEST = "cs_session", 500_000
ALL = {**EVERYONE, "synchronize_session": False}


def _begin(token: str, key: str, what: str):
    """Reserve the key. Returns our row's id, or the saved answer, or None when nobody is signed in."""
    with SessionLocal() as db:
        who = db.execute(select(SignedIn.id, SignedIn.organization_id).where(SignedIn.token_hash == fingerprint(token), SignedIn.expires_at > now()), execution_options=EVERYONE).first()
        if not who:
            return None  # the route itself answers that
        db.execute(delete(Answer).where(Answer.session_id == who.id, (Answer.created_at < now() - KEEP) | Answer.status.is_(None) & (Answer.created_at < now() - GAVE_UP)), execution_options=ALL)
        mine = db.scalar(insert(Answer).values(organization_id=who.organization_id, session_id=who.id, key=key, what=what, created_at=now()).on_conflict_do_nothing(index_elements=["session_id", "key"]).returning(Answer.id))
        old = None if mine else db.execute(select(Answer.what, Answer.status, Answer.body).where(Answer.session_id == who.id, Answer.key == key), execution_options=EVERYONE).first()
        db.commit()
    return mine or old or "gone"


def _finish(row: int, status: int | None, body: str | None):
    with SessionLocal() as db:
        if status is None:
            db.execute(delete(Answer).where(Answer.id == row), execution_options=ALL)
        else:
            db.execute(update(Answer).where(Answer.id == row).values(status=status, body=body), execution_options=ALL)
        db.commit()


class Once(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def once(request: Request) -> Response:
            key, token = request.headers.get("idempotency-key"), request.cookies.get(COOKIE)
            if not key or not token or request.method in ("GET", "HEAD"):
                return await handle(request)
            if not 8 <= len(key) <= 100:
                raise HTTPException(400, "Idempotency-Key must have 8 to 100 characters")
            what = hashlib.sha256(f"{request.method} {request.url.path}?{request.url.query}\n".encode() + await request.body()).hexdigest()
            got = await run_in_threadpool(_begin, token, key, what)
            if got is None:
                return await handle(request)
            if got == "gone" or not isinstance(got, int) and got.status is None and got.what == what:
                raise HTTPException(409, "This is already being done. Wait a moment")
            if not isinstance(got, int):
                if got.what != what:
                    raise HTTPException(422, "This Idempotency-Key was used for another request")
                return Response(got.body, got.status, media_type="application/json", headers={"idempotent-replay": "true"})
            keep = None
            try:
                r = await handle(request)
                if r.status_code < 400 and isinstance(getattr(r, "body", None), bytes) and len(r.body) <= LONGEST:
                    keep = r.status_code, r.body.decode()
                return r
            finally:
                await run_in_threadpool(_finish, got, *(keep or (None, None)))

        return once
