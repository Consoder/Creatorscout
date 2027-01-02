from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, func, or_, select, union, union_all
from sqlalchemy.orm import Session, aliased

from ..confidence import judge
from ..db import get_db
from ..llm import tasks as ai
from ..models import (AuditLog, Campaign, CampaignCreator, CommunityMembership, Conversation, Creator, CreatorScore, CreatorSource, CreatorWork, DuplicatePair, OutreachDraft,
                      PipelineEvent, Task, User, now)
from ..normalise import COUNTRIES, LANGUAGES, name_key
from ..pipeline import STAGES, allowed_manual, move
from ..once import Once
from ..schemas import ContactIn, CreatorPatch, Ids, StageIn
from ..security import ROLES, Manager, Member, Viewer, audit, person_limit
from ..services import analytics, creators as svc, jobs, outreach
from ..services.notify import close_tasks
from .common import Page, creator_brief, get_or_404, row

router = APIRouter(tags=["creators"], route_class=Once)
SORTS = {"score": Creator.fit_score.desc().nulls_last(), "name": Creator.name.asc(), "newest": Creator.created_at.desc()}


def with_scores(db: Session, rows: list[Creator]) -> list[dict]:
    last = select(func.max(CreatorScore.id)).where(CreatorScore.creator_id.in_([c.id for c in rows])).group_by(CreatorScore.creator_id)
    found = dict(db.execute(select(CreatorScore.creator_id, CreatorScore.breakdown).where(CreatorScore.id.in_(last))).all())
    return [{**creator_brief(c), "breakdown": found.get(c.id)} for c in rows]


@router.get("/creators")
def index(q: str = "", campaign: int | None = None, country: str | None = None, genre: str | None = None, priority: str | None = None, stage: str | None = None,
          source: str | None = None, research: str | None = None, sort: str = "score", limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
          user: User = Viewer, db: Session = Depends(get_db)):
    s = select(Creator).where(Creator.merged_into_id.is_(None))
    if campaign:
        s = s.join(CampaignCreator, CampaignCreator.creator_id == Creator.id).where(CampaignCreator.campaign_id == campaign)
    if q.strip():
        # Three searches, each with its own index. Written as one OR, the database could use none of them.
        key = name_key(q)
        ways = [select(Creator.id).where(Creator.name.icontains(q.strip(), autoescape=True)), select(CreatorWork.creator_id).where(CreatorWork.title.icontains(q.strip(), autoescape=True))]
        if key:
            ways.append(select(Creator.id).where(Creator.name_key.contains(key, autoescape=True)))
        s = s.where(Creator.id.in_(union(*ways)))
    if genre:
        s = s.where(cast(Creator.genres, String).contains(f'"{genre}"', autoescape=True))
    for col, v in ((Creator.priority, priority), (Creator.stage, stage), (Creator.first_source, source), (Creator.research_status, research)):
        if v:
            s = s.where(col.in_(v.split(",")))
    if country:
        s = s.where(Creator.country.is_(None) if country == "unknown" else Creator.country == country)
    total = db.scalar(select(func.count()).select_from(s.subquery()))
    rows = list(db.scalars(s.order_by(SORTS.get(sort, SORTS["score"]), Creator.id).limit(limit).offset(offset)))
    return {"total": total, "items": with_scores(db, rows)}


@router.get("/creators/{cid}")
def show(cid: int, user: User = Viewer, db: Session = Depends(get_db)):
    c = get_or_404(db, Creator, cid, "Creator")
    if c.merged_into_id:
        return {"merged_into_id": c.merged_into_id}
    can_see = ROLES.index(user.role) >= ROLES.index("member")
    alls = lambda m, *o: [row(x) for x in db.scalars(select(m).where(m.creator_id == cid).order_by(*o))]
    sources = alls(CreatorSource, CreatorSource.id)
    data = row(c, "name_key", "import_key")
    if not can_see:
        data["contact_email"] = "Hidden for your role" if c.contact_email else None
        data["contact_source"] = None
        sources = [s for s in sources if s["field"] != "contact_email"]
    names = dict(db.execute(select(User.id, User.name)).all())
    line = [{"at": e.created_at, "type": "stage", "text": f"{e.from_stage or 'new'} to {e.to_stage}", "detail": e.reason, "actor": names.get(e.actor_id), "simulated": e.simulated}
            for e in db.scalars(select(PipelineEvent).where(PipelineEvent.creator_id == cid))]
    line += [{"at": m.created_at, "type": "message", "text": "Message sent" if m.direction == "out" else f"Reply: {m.category}", "detail": m.subject or m.body[:140], "actor": None, "simulated": m.simulated}
             for m in db.scalars(select(Conversation).where(Conversation.creator_id == cid))]
    line += [{"at": a.created_at, "type": "change", "text": a.action, "detail": None, "actor": names.get(a.actor_id), "simulated": False}
             for a in db.scalars(select(AuditLog).where(AuditLog.entity == "creator", AuditLog.entity_id == cid, AuditLog.action != "creator.stage"))]
    works = alls(CreatorWork, CreatorWork.year.desc().nulls_last(), CreatorWork.id)
    twins = db.scalar(select(func.count(DuplicatePair.id)).where(DuplicatePair.status == "open", or_(DuplicatePair.a_id == cid, DuplicatePair.b_id == cid)))
    return {**data, "allowed_stages": allowed_manual(c), "sources": sources, "works": works, "confidence": judge(c, sources, works, twins, now()),
            "scores": alls(CreatorScore, CreatorScore.id.desc()), "drafts": alls(OutreachDraft, OutreachDraft.id.desc()), "memberships": alls(CommunityMembership, CommunityMembership.id),
            "tasks": [row(t) for t in db.scalars(select(Task).where(Task.creator_id == cid, Task.status == "open"))],
            "campaigns": [{"id": x.id, "name": x.name} for x in db.scalars(select(Campaign).join(CampaignCreator, CampaignCreator.campaign_id == Campaign.id).where(CampaignCreator.creator_id == cid))],
            "timeline": sorted(line, key=lambda x: x["at"], reverse=True)}


@router.patch("/creators/{cid}")
def verify(cid: int, body: CreatorPatch, user: User = Member, db: Session = Depends(get_db)):
    """Corrections by a person, always with the source they checked."""
    c = get_or_404(db, Creator, cid, "Creator")
    changes = body.model_dump(exclude_none=True, exclude={"source_url", "verified"})
    for f, v in changes.items():
        setattr(c, f, v)
        for x in (v if isinstance(v, list) else [v]):
            text = COUNTRIES[x][0] if f == "country" else LANGUAGES[x][0] if f == "languages" else str(x).replace("_", " ") if f == "genres" else x
            db.add(CreatorSource(creator_id=cid, source="manual", url=body.source_url, field={"languages": "language", "genres": "genre"}.get(f, f), value=text))
    if body.contact_email:
        svc.verify_contact(c, body.source_url)
    if body.verified:
        c.verification = "verified"
        close_tasks(db, creator_id=cid, kind="verify")
    db.flush()
    svc.rescore(db, c)
    audit(db, user, "creator.verify", "creator", cid, fields=list(changes), source=body.source_url)
    db.commit()
    return show(cid, user, db)


@router.post("/creators/{cid}/contact", dependencies=[person_limit("contact", 20, 60)])
def contact(cid: int, body: ContactIn, user: User = Member, db: Session = Depends(get_db)):
    """A person checked the address. Real letters only go to addresses confirmed here."""
    c = get_or_404(db, Creator, cid, "Creator")
    if not c.contact_email or c.suppressed:
        raise HTTPException(409, "There is no address to check")
    if body.status == "verified":
        if not body.source_url:
            raise HTTPException(422, "Say where you confirmed the address")
        svc.verify_contact(c, body.source_url)
    else:
        outreach._bad_address(db, c, "invalid")
    audit(db, user, "creator.contact", "creator", cid, status=c.contact_status, source=body.source_url)
    db.commit()
    return show(cid, user, db)


@router.post("/creators/{cid}/stage")
def stage(cid: int, body: StageIn, user: User = Member, db: Session = Depends(get_db)):
    c = get_or_404(db, Creator, cid, "Creator")
    before = c.stage
    if body.stage == "qualified" and c.research_status != "enriched":
        raise HTTPException(409, "Research this creator before qualifying them")
    move(db, c, body.stage, actor_id=user.id, reason=body.reason)
    audit(db, user, "creator.stage", "creator", cid, before=before, after=body.stage)
    if body.stage == "rejected":
        close_tasks(db, creator_id=cid)
    if body.stage == "meeting":
        close_tasks(db, creator_id=cid, kind="meeting")
    db.commit()
    if body.stage == "qualified" and before == "researching":
        jobs.enqueue(db, "draft", creator_id=cid)
    return {**creator_brief(c), "allowed_stages": allowed_manual(c)}


@router.post("/creators/{cid}/suppress")
def suppress(cid: int, user: User = Member, db: Session = Depends(get_db)):
    c = get_or_404(db, Creator, cid, "Creator")
    outreach.suppress(db, c, "Opt-out recorded by the team", actor_id=user.id)
    audit(db, user, "creator.suppress", "creator", cid)
    db.commit()
    return creator_brief(c)


@router.post("/creators/enrich", status_code=202, dependencies=[person_limit("enrich", 10, 60)])
def enrich(body: Ids, user: User = Member, db: Session = Depends(get_db)):
    return row(jobs.enqueue(db, "enrich", creator_ids=body.creator_ids, use_ai=len(body.creator_ids) <= 5))


@router.post("/creators/{cid}/translate", dependencies=[person_limit("translate", 20, 60)])
def translate(cid: int, language: str, user: User = Viewer, db: Session = Depends(get_db)):
    c = get_or_404(db, Creator, cid, "Creator")
    if language not in ai.T:
        raise HTTPException(422, "Choose English, French, German or Spanish")
    text = ai.translate(db, c.summary, language) if c.summary else None
    db.commit()
    if text is None:
        raise HTTPException(409, "Translation needs a connected language model. Add one in the server settings")
    return {"text": text}


@router.get("/pipeline")
def board(campaign: int | None = None, user: User = Viewer, db: Session = Depends(get_db)):
    mine = lambda *what: analytics._mine(select(*what), campaign)  # noqa: E731
    counts = dict(db.execute(mine(Creator.stage, func.count()).group_by(Creator.stage)).all())
    # The best 40 of each stage, each read straight from the index instead of sorting everyone.
    tops = [mine(Creator.id).where(Creator.stage == s).order_by(Creator.fit_score.desc().nulls_last(), Creator.id).limit(40).subquery() for s in counts]
    cols: dict[str, list] = {s: [] for s in STAGES}
    if tops:
        for c in db.scalars(select(Creator).where(Creator.id.in_(union_all(*(select(t.c.id) for t in tops)))).order_by(Creator.fit_score.desc().nulls_last(), Creator.id)):
            cols[c.stage].append(c)
    return [{"stage": s, "count": counts.get(s, 0), "items": [{**creator_brief(c), "allowed_stages": allowed_manual(c)} for c in v]} for s, v in cols.items()]


@router.get("/duplicates")
def duplicates(cut=Depends(Page(200, 500)), user: User = Viewer, db: Session = Depends(get_db)):
    out = []
    one, two = aliased(Creator), aliased(Creator)
    for p, a, b in db.execute(cut(db, select(DuplicatePair, one, two).join(one, one.id == DuplicatePair.a_id).join(two, two.id == DuplicatePair.b_id)
                              .where(DuplicatePair.status == "open", one.merged_into_id.is_(None), two.merged_into_id.is_(None)).order_by(DuplicatePair.similarity.desc(), DuplicatePair.id))):
        out.append({**row(p), "a": creator_brief(a), "b": creator_brief(b)})
    return out


@router.post("/duplicates/{pid}/merge")
def merge(pid: int, keep: int, user: User = Manager, db: Session = Depends(get_db)):
    p = get_or_404(db, DuplicatePair, pid, "Duplicate pair")
    if p.status != "open" or keep not in (p.a_id, p.b_id):
        raise HTTPException(409, "This pair is already resolved, or the record to keep is not part of it")
    k, d = db.get(Creator, keep), db.get(Creator, p.b_id if keep == p.a_id else p.a_id)
    if k.merged_into_id or d.merged_into_id:
        raise HTTPException(409, "One of these records was already merged")
    svc.merge(db, k, d, user.id)
    p.status = "merged"
    close_tasks(db, creator_id=keep, kind="duplicate")
    audit(db, user, "creator.merge", "creator", keep, merged=d.id)
    db.commit()
    return creator_brief(k)


@router.post("/duplicates/{pid}/distinct")
def distinct(pid: int, user: User = Member, db: Session = Depends(get_db)):
    p = get_or_404(db, DuplicatePair, pid, "Duplicate pair")
    p.status = "distinct"
    for i in (p.a_id, p.b_id):
        close_tasks(db, creator_id=i, kind="duplicate")
    audit(db, user, "creator.distinct", "creator", p.a_id, other=p.b_id)
    db.commit()
    return {"status": p.status}
