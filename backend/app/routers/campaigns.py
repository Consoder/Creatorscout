from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..discovery import csv_import
from ..models import Campaign, CampaignCreator, Creator, Job, User
from ..once import Once
from ..schemas import CampaignIn
from ..security import Manager, Member, Viewer, audit, person_limit
from ..services import creators as svc, jobs
from .common import Page, get_or_404, row

router = APIRouter(tags=["campaigns"], route_class=Once)
MAX_UPLOAD = 5_000_000


def view(db: Session, c: Campaign):
    return views(db, [c])[0]


def views(db: Session, rows: list[Campaign]):
    """Campaigns with their counts and newest job, in two queries however many campaigns there are."""
    ids = [c.id for c in rows]
    counts = {i: n for i, *n in db.execute(select(CampaignCreator.campaign_id, func.count(), func.count().filter(Creator.research_status == "enriched"), func.count().filter(Creator.priority == "high"))
                                           .join(Creator, Creator.id == CampaignCreator.creator_id).where(CampaignCreator.campaign_id.in_(ids), Creator.merged_into_id.is_(None)).group_by(CampaignCreator.campaign_id))}
    jobs_ = {j.campaign_id: row(j) for j in db.scalars(select(Job).where(Job.campaign_id.in_(ids)).distinct(Job.campaign_id).order_by(Job.campaign_id, Job.id.desc()))}
    return [{**row(c), **dict(zip(("creators", "enriched", "high"), counts.get(c.id, (0, 0, 0)))), "latest_job": jobs_.get(c.id)} for c in rows]


@router.get("/campaigns")
def index(cut=Depends(Page(100, 500)), user: User = Viewer, db: Session = Depends(get_db)):
    return views(db, list(db.scalars(cut(db, select(Campaign).order_by(Campaign.id.desc())))))


@router.post("/campaigns", status_code=201)
def create(body: CampaignIn, user: User = Member, db: Session = Depends(get_db)):
    c = Campaign(**body.model_dump(), created_by=user.id)
    db.add(c)
    db.flush()
    audit(db, user, "campaign.create", "campaign", c.id, name=c.name)
    db.commit()
    return view(db, c)


@router.get("/campaigns/{cid}")
def show(cid: int, user: User = Viewer, db: Session = Depends(get_db)):
    c = get_or_404(db, Campaign, cid, "Campaign")
    return {**view(db, c), "jobs": [row(j) for j in db.scalars(select(Job).where(Job.campaign_id == cid).order_by(Job.id.desc()).limit(10))]}


@router.put("/campaigns/{cid}")
def update(cid: int, body: CampaignIn, user: User = Member, db: Session = Depends(get_db)):
    c = get_or_404(db, Campaign, cid, "Campaign")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    db.flush()
    for cr in db.scalars(select(Creator).join(CampaignCreator, CampaignCreator.creator_id == Creator.id).where(CampaignCreator.campaign_id == cid, Creator.research_status == "enriched")):
        svc.rescore(db, cr)
    audit(db, user, "campaign.update", "campaign", cid)
    db.commit()
    return view(db, c)


@router.post("/campaigns/{cid}/archive")
def archive(cid: int, user: User = Manager, db: Session = Depends(get_db)):
    c = get_or_404(db, Campaign, cid, "Campaign")
    c.status = "archived"
    audit(db, user, "campaign.archive", "campaign", cid)
    db.commit()
    return view(db, c)


@router.post("/campaigns/{cid}/discover", status_code=202, dependencies=[person_limit("discover", 6, 60)])
def discover(cid: int, user: User = Member, db: Session = Depends(get_db)):
    c = get_or_404(db, Campaign, cid, "Campaign")
    if c.status == "archived":
        raise HTTPException(409, "This campaign is archived")
    audit(db, user, "campaign.discover", "campaign", cid)
    return row(jobs.enqueue(db, "discover", campaign_id=cid, actor_id=user.id))


@router.post("/campaigns/{cid}/enrich", status_code=202, dependencies=[person_limit("enrich", 10, 60)])
def enrich(cid: int, user: User = Member, db: Session = Depends(get_db)):
    get_or_404(db, Campaign, cid, "Campaign")
    return row(jobs.enqueue(db, "enrich", campaign_id=cid))


@router.post("/campaigns/{cid}/import", dependencies=[person_limit("import", 10, 60)])
def import_csv(cid: int, file: UploadFile, user: User = Member, db: Session = Depends(get_db)):
    c = get_or_404(db, Campaign, cid, "Campaign")
    raw = file.file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "The file is larger than 5 MB")
    records, rejected = csv_import.parse(raw, file.filename or "import.csv")
    created = sum(svc.ingest(db, r, c, user.id)[1] for r in records)
    audit(db, user, "campaign.import", "campaign", cid, file=file.filename, created=created, matched=len(records) - created)
    db.commit()
    if created:
        jobs.enqueue(db, "enrich", campaign_id=cid)
    return {"created": created, "matched": len(records) - created, "rejected": rejected}


@router.get("/jobs")
def job_list(status: str = "failed", cut=Depends(Page(100, 500)), user: User = Manager, db: Session = Depends(get_db)):
    """The newest jobs in one state. Failed ones used up their tries and wait for a person."""
    return [row(j) for j in db.scalars(cut(db, select(Job).where(Job.status == status).order_by(Job.id.desc())))]


@router.post("/jobs/{jid}/retry", status_code=202, dependencies=[person_limit("job-retry", 10, 60)])
def retry(jid: int, user: User = Member, db: Session = Depends(get_db)):
    j = get_or_404(db, Job, jid, "Job")
    if j.status != "failed":
        raise HTTPException(409, "Only a failed job can be started again")
    audit(db, user, "job.retry", "job", jid)
    return row(jobs.restart(db, j))


@router.get("/jobs/{jid}")
def job(jid: int, user: User = Viewer, db: Session = Depends(get_db)):
    return row(get_or_404(db, Job, jid, "Job"))


@router.get("/sources")
def sources(user: User = Viewer):
    return [{"id": "wikidata", "name": "Wikidata", "ready": True}, {"id": "openlibrary", "name": "Open Library", "ready": True},
            {"id": "googlebooks", "name": "Google Books", "ready": bool(get_settings().google_books_api_key)}]
