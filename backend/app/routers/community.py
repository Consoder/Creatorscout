import secrets

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from .. import workspace
from ..db import enter, get_db
from ..models import CommunityMembership, CommunityMessage, Creator, User
from ..once import Once
from ..schemas import MembershipIn, MessageIn, Messages, ResponseIn
from ..security import Member, Viewer, audit, person_limit, rate_limit
from ..services import community as svc
from .common import Page, creator_brief, get_or_404, row

router = APIRouter(prefix="/community", tags=["community"], route_class=Once)


@router.get("/messages")
def messages(status: str | None = None, platform: str | None = None, cut=Depends(Page(300, 500)), user: User = Viewer, db: Session = Depends(get_db)):
    q = select(CommunityMessage, Creator).outerjoin(Creator, Creator.id == CommunityMessage.creator_id).order_by(CommunityMessage.posted_at.desc(), CommunityMessage.id.desc())
    if status:
        q = q.where(CommunityMessage.status == status)
    if platform:
        q = q.where(CommunityMessage.platform == platform)
    return [{**row(m), "creator": creator_brief(c) if c else None} for m, c in db.execute(cut(db, q))]


def _ingest(db, items: list[MessageIn]):
    new = sum(svc.ingest_message(db, **m.model_dump(), use_ai=len(items) <= 2)[1] for m in items)
    return {"created": new, "already_known": len(items) - new}


@router.post("/import", dependencies=[person_limit("community-import", 10, 60)])
def import_messages(body: Messages, user: User = Member, db: Session = Depends(get_db)):
    res = _ingest(db, body.messages)
    audit(db, user, "community.import", "community", None, **res)
    db.commit()
    return res


@router.post("/ingest", dependencies=[rate_limit("ingest", 300, 60)])
def ingest(body: Messages, x_ingest_token: str = Header(default=""), db: Session = Depends(get_db)):
    """For the Discord bot. It belongs to the first team on this server."""
    want = get_settings().ingest_token
    if not want or not secrets.compare_digest(want.encode(), x_ingest_token.encode()):
        raise HTTPException(401, "Invalid ingest token")
    enter(db, workspace.first_team(db))
    res = _ingest(db, body.messages)
    db.commit()
    return res


@router.post("/messages/{mid}/respond")
def respond(mid: int, body: ResponseIn, user: User = Member, db: Session = Depends(get_db)):
    m = get_or_404(db, CommunityMessage, mid, "Message")
    svc.respond(db, m, body.response)
    audit(db, user, "community.respond", "community", mid)
    db.commit()
    return row(m)


@router.post("/messages/{mid}/resolve")
def resolve(mid: int, user: User = Member, db: Session = Depends(get_db)):
    m = get_or_404(db, CommunityMessage, mid, "Message")
    svc.resolve(db, m)
    audit(db, user, "community.resolve", "community", mid)
    db.commit()
    return row(m)


@router.post("/memberships", status_code=201)
def link(body: MembershipIn, user: User = Member, db: Session = Depends(get_db)):
    get_or_404(db, Creator, body.creator_id, "Creator")
    if db.scalar(select(CommunityMembership.id).where(CommunityMembership.platform == body.platform, func.lower(CommunityMembership.handle) == body.handle.lower())):
        raise HTTPException(409, "That handle is already linked to a creator")
    m = CommunityMembership(**body.model_dump())
    db.add(m)
    db.execute(update(CommunityMessage).where(CommunityMessage.platform == body.platform, func.lower(CommunityMessage.handle) == body.handle.lower()).values(creator_id=body.creator_id))
    audit(db, user, "community.link", "creator", body.creator_id, platform=body.platform, handle=body.handle)
    db.commit()
    return row(m)


@router.get("/engagement")
def engagement(user: User = Viewer, db: Session = Depends(get_db)):
    return svc.engagement(db)
