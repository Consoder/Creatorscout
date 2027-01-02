"""Ingesting, deduplicating, enriching and scoring creators."""
from collections import defaultdict
from datetime import timedelta

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import Text, cast, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from .. import similar
from ..discovery import http, openlibrary, website, wikidata
from ..discovery.base import AuthorRecord, WorkRecord
from ..llm import tasks as ai
from ..models import (Campaign, CampaignCreator, CommunityMembership, CommunityMessage, Conversation, Creator, CreatorScore, CreatorSource,
                      CreatorWork, Delivery, DuplicatePair, Notification, OutreachDraft, OutreachEvent, PipelineEvent, ScoringConfig, Suppression, now)
from ..normalise import detect_genres, detect_series, import_key, name_key, title_key, website_key
from ..pipeline import ORDER, move, record_discovery
from ..scoring import DEFAULT_THRESHOLDS, DEFAULT_WEIGHTS, ScoreInput, score
from .notify import add_task, close_tasks, notify


def suppression_keys(c: Creator) -> list[str]:
    return [f"{k}:{v}" for k, v in (("email", (c.contact_email or "").lower()), ("wikidata", c.wikidata_id), ("openlibrary", c.openlibrary_id),
                                    ("import", c.import_key), ("name", f"{c.name_key}|{c.country or ''}")) if v]


def is_suppressed(db: Session, c: Creator) -> bool:
    return c.suppressed or bool(db.scalar(select(Suppression.id).where(Suppression.key.in_(suppression_keys(c))).limit(1)))


class BadAddress(ValueError):
    pass


def check_address(email: str):
    """Is it written correctly, and does its domain accept mail at all? It can't tell whose mailbox it is: a person has to."""
    try:
        validate_email(email, check_deliverability=True, timeout=5)
    except EmailNotValidError as e:
        raise BadAddress(str(e))


def verify_contact(c: Creator, source_url: str):
    """A person confirmed on `source_url` that this address belongs to this writer."""
    check_address(c.contact_email)
    c.contact_status, c.contact_source, c.contact_checked_at = "verified", source_url[:700], now()


# --- Ingest ---------------------------------------------------------------------------------------------------------
def add_works(db: Session, c: Creator, works: list[WorkRecord], source: str) -> int:
    have = {w.title_key: w for w in db.scalars(select(CreatorWork).where(CreatorWork.creator_id == c.id))}
    added = 0
    for w in works:
        k = title_key(w.title)
        if not k:
            continue
        genres, series = detect_genres(w.subjects), detect_series(w.title, w.subjects)
        if k in have:
            old = have[k]
            old.year = old.year or w.year
            old.languages = old.languages or w.languages
            old.genres = old.genres or genres
            old.series = old.series or series
            continue
        have[k] = CreatorWork(creator_id=c.id, title=w.title[:500], title_key=k, year=w.year, languages=w.languages, genres=genres,
                              series=series, source=source, url=w.url[:700])
        db.add(have[k])
        added += 1
    return added


def apply_record(db: Session, c: Creator, r: AuthorRecord):
    """Fill blanks from a source record. Existing values are never overwritten; all evidence is kept."""
    for f in ("country", "birth_year", "description", "website", "wikipedia_url", "contact_email", "cover"):
        if getattr(c, f) is None and getattr(r, f):
            setattr(c, f, getattr(r, f))
            if f == "contact_email":
                c.contact_status = "unverified" if r.source in ("csv", "manual") else "discovered"  # typed by someone, or read on a public page
                c.contact_source = next((x.url for x in r.facts if x.field == f), r.url)[:700]
    for f in ("wikidata_id", "openlibrary_id"):
        v = getattr(r, f)
        if v and getattr(c, f) is None and not db.scalar(select(Creator.id).where(getattr(Creator, f) == v, Creator.id != c.id)):
            setattr(c, f, v)
    for f in ("languages", "genres", "occupations"):
        merged = list(dict.fromkeys((getattr(c, f) or []) + getattr(r, f)))
        if merged != getattr(c, f):
            setattr(c, f, merged)
    if r.socials:
        c.socials = {**r.socials, **(c.socials or {})}
    db.flush()
    have = {(s.url, s.field, s.value) for s in db.scalars(select(CreatorSource).where(CreatorSource.creator_id == c.id))}
    for x in r.facts:
        key = (x.url[:700], x.field, x.value)
        if key not in have:
            have.add(key)
            db.add(CreatorSource(creator_id=c.id, source=r.source, url=key[0], field=x.field, value=x.value))
    add_works(db, c, r.works, r.source)
    db.flush()


def find_existing(db: Session, r: AuthorRecord) -> Creator | None:
    """Certain matches only: the same identifier or the same import row. Lookalikes go to human review instead."""
    conds = []
    if r.wikidata_id:
        conds.append(Creator.wikidata_id == r.wikidata_id)
    if r.openlibrary_id:
        conds.append(Creator.openlibrary_id == r.openlibrary_id)
    if not conds:
        conds.append(Creator.import_key == import_key(r.name, r.country, r.website))
    c = db.scalar(select(Creator).where(or_(*conds)).order_by(Creator.id).limit(1))
    while c and c.merged_into_id:
        c = db.get(Creator, c.merged_into_id)
    return c


def flag_duplicates(db: Session, c: Creator):
    """Pairs for a person to check. The index offers the few names that could match (see similar.py); only those are compared."""
    maybe = [Creator.name_parts.overlap(cast(similar.probes(c.name_key), ARRAY(Text)))]
    if c.site_key:
        maybe.append(Creator.site_key == c.site_key)
    others = db.execute(select(Creator.id, Creator.name_key, Creator.wikidata_id, Creator.openlibrary_id, Creator.site_key)
                        .where(or_(*maybe), Creator.id != c.id, Creator.merged_into_id.is_(None)).order_by(Creator.id)).all()
    for o in others:
        if (c.wikidata_id and o.wikidata_id) or (c.openlibrary_id and o.openlibrary_id):
            continue  # two different catalogue identities
        sim = similar.alike(c.name_key, o.name_key)
        same_site = bool(c.site_key) and c.site_key == o.site_key
        if sim < similar.FUZZY and not same_site:
            continue
        a, b = sorted((c.id, o.id))
        if db.scalar(select(DuplicatePair.id).where(DuplicatePair.a_id == a, DuplicatePair.b_id == b)):
            continue
        db.add(DuplicatePair(a_id=a, b_id=b, similarity=round(sim, 1), reason="Same website" if same_site else f"Names match {sim:.0f}%"))
        add_task(db, "duplicate", f"Check whether {c.name} is a duplicate", c.id)


def ingest(db: Session, r: AuthorRecord, campaign: Campaign | None, actor_id=None) -> tuple[Creator, bool]:
    c = find_existing(db, r)
    created = c is None
    if created:
        c = Creator(name=r.name[:255], name_key=name_key(r.name)[:255], first_source=r.source, languages=[], genres=[], occupations=[], socials={}, research={},
                    import_key=None if (r.wikidata_id or r.openlibrary_id) else import_key(r.name, r.country, r.website))
        db.add(c)
        db.flush()
        record_discovery(db, c, actor_id)
    apply_record(db, c, r)
    if created:
        if is_suppressed(db, c):
            c.suppressed = True
            move(db, c, "rejected", system=True, reason="Opted out earlier")
        else:
            add_task(db, "research", f"Research {c.name}", c.id)
        flag_duplicates(db, c)
    if campaign and not db.scalar(select(CampaignCreator.id).where(CampaignCreator.campaign_id == campaign.id, CampaignCreator.creator_id == c.id)):
        db.add(CampaignCreator(campaign_id=campaign.id, creator_id=c.id, source=r.source))
    db.flush()
    return c, created


def merge(db: Session, keep: Creator, drop: Creator, actor_id=None):
    """Fold `drop` into `keep`. The dropped row stays as a pointer so later imports still resolve."""
    ids = {f: getattr(drop, f) for f in ("wikidata_id", "openlibrary_id", "import_key")}
    for f in ids:
        setattr(drop, f, None)
    db.flush()
    for f, v in ids.items():
        if v and getattr(keep, f) is None:
            setattr(keep, f, v)
        elif v:
            setattr(drop, f, v)
    for f in ("country", "birth_year", "description", "website", "wikipedia_url", "contact_email", "cover"):
        if getattr(keep, f) is None:
            setattr(keep, f, getattr(drop, f))
            if f == "contact_email":
                keep.contact_status, keep.contact_source, keep.contact_checked_at = drop.contact_status, drop.contact_source, drop.contact_checked_at
    for f in ("languages", "genres", "occupations"):
        setattr(keep, f, list(dict.fromkeys(getattr(keep, f) + getattr(drop, f))))
    keep.socials = {**drop.socials, **keep.socials}
    keep.suppressed = keep.suppressed or drop.suppressed
    if keep.suppressed and keep.stage != "rejected":
        move(db, keep, "rejected", actor_id=actor_id, system=True, reason="Merged with a record that opted out")
    have = set(db.scalars(select(CreatorWork.title_key).where(CreatorWork.creator_id == keep.id)))
    db.execute(delete(CreatorWork).where(CreatorWork.creator_id == drop.id, CreatorWork.title_key.in_(have)))
    mine = set(db.scalars(select(CampaignCreator.campaign_id).where(CampaignCreator.creator_id == keep.id)))
    db.execute(delete(CampaignCreator).where(CampaignCreator.creator_id == drop.id, CampaignCreator.campaign_id.in_(mine)))
    for m in (CreatorWork, CreatorSource, CampaignCreator, OutreachDraft, Delivery, OutreachEvent, Conversation, CommunityMembership, CommunityMessage):
        db.execute(update(m).where(m.creator_id == drop.id).values(creator_id=keep.id))
    close_tasks(db, creator_id=drop.id)
    drop.merged_into_id = keep.id
    db.flush()
    db.expire(keep, ["works", "sources"])
    db.expire(drop, ["works", "sources"])
    rescore(db, keep)


# --- Scoring --------------------------------------------------------------------------------------------------------
def active_config(db: Session) -> ScoringConfig:
    cfg = db.scalar(select(ScoringConfig).where(ScoringConfig.active).order_by(ScoringConfig.id.desc()).limit(1))
    if not cfg:
        cfg = ScoringConfig(version="v1", weights=DEFAULT_WEIGHTS, thresholds=DEFAULT_THRESHOLDS, active=True)
        db.add(cfg)
        db.flush()
    return cfg


def current_weights(db: Session) -> dict:
    """Only looks, so pages that just show numbers save nothing."""
    return db.scalar(select(ScoringConfig.weights).where(ScoringConfig.active).order_by(ScoringConfig.id.desc()).limit(1)) or DEFAULT_WEIGHTS


def latest_campaign(db: Session, creator_id: int) -> Campaign | None:
    return db.scalar(select(Campaign).join(CampaignCreator, CampaignCreator.campaign_id == Campaign.id)
                     .where(CampaignCreator.creator_id == creator_id).order_by(CampaignCreator.id.desc()).limit(1))


def rescore(db: Session, c: Creator) -> CreatorScore:
    return rescore_all(db, [c])[0]


def rescore_all(db: Session, rows: list[Creator]) -> list[CreatorScore]:
    """Score many creators with the same four queries that one needs. The newest campaign and score of each win."""
    cfg, ids, out = active_config(db), [c.id for c in rows], []
    camps = {cid: camp for cid, camp in db.execute(
        select(CampaignCreator.creator_id, Campaign).join(Campaign, Campaign.id == CampaignCreator.campaign_id).where(CampaignCreator.creator_id.in_(ids))
        .distinct(CampaignCreator.creator_id).order_by(CampaignCreator.creator_id, CampaignCreator.id.desc()))}
    lasts = {s.creator_id: s for s in db.scalars(select(CreatorScore).where(CreatorScore.creator_id.in_(ids)).distinct(CreatorScore.creator_id).order_by(CreatorScore.creator_id, CreatorScore.id.desc()))}
    works = defaultdict(list)
    for cid, year, series in db.execute(select(CreatorWork.creator_id, CreatorWork.year, CreatorWork.series).where(CreatorWork.creator_id.in_(ids)).order_by(CreatorWork.id)):
        works[cid].append((year, series))
    for c in rows:
        camp, mine, last = camps.get(c.id), works[c.id], lasts.get(c.id)
        res = score(ScoreInput(
            genres=c.genres, languages=c.languages, country=c.country, occupations=c.occupations, work_years=[y for y, _ in mine],
            series_works=sum(bool(s) for _, s in mine), website=bool(c.website), wikipedia=bool(c.wikipedia_url), socials=len(c.socials or {}),
            contact=bool(c.contact_email), description=bool(c.description), target_genres=camp.genres if camp else [],
            target_languages=camp.languages if camp else [], target_countries=camp.countries if camp else [], current_year=now().year,
        ), cfg.weights, cfg.thresholds)
        camp_id = camp.id if camp else None
        c.fit_score, c.priority = res["total"], res["priority"]
        if last and (last.total, last.priority, last.breakdown, last.model_version, last.campaign_id) == (res["total"], res["priority"], res["breakdown"], cfg.version, camp_id):
            out.append(last)
            continue
        out.append(CreatorScore(creator_id=c.id, campaign_id=camp_id, model_version=cfg.version, **res))
        db.add(out[-1])
    keen = {f"high:{c.id}": c for c in rows if c.priority == "high" and c.research_status == "enriched"}
    told = set(db.scalars(select(Notification.dedupe_key).where(Notification.dedupe_key.in_(list(keen))))) if keen else set()
    db.add_all(Notification(kind="high_fit", title=f"{c.name} scored {c.fit_score:g}"[:300], link=f"/creators/{c.id}", dedupe_key=k) for k, c in keen.items() if k not in told)
    db.flush()
    return out


def rescore_everyone(db: Session) -> int:
    """In pages by id, so memory stays flat however many creators there are."""
    n, last = 0, 0
    while rows := list(db.scalars(select(Creator).where(Creator.merged_into_id.is_(None), Creator.research_status == "enriched", Creator.id > last).order_by(Creator.id).limit(1000))):
        n, last = n + len(rows), rows[-1].id
        for x in [*rescore_all(db, rows), *rows]:
            db.expunge(x)
    return n


# --- Enrichment -----------------------------------------------------------------------------------------------------
def bibliography(name: str, ol_id: str, works: list[WorkRecord]) -> AuthorRecord:
    """Genres count only if at least 15% of an author's works carry them, so one odd tag proves nothing."""
    tagged = [(w, detect_genres(w.subjects)) for w in works]
    hits = {g: sum(g in gs for _, gs in tagged) for g in dict.fromkeys(g for _, gs in tagged for g in gs)}
    strong = [g for g in sorted(hits, key=lambda g: -hits[g]) if hits[g] >= max(1, len(works) * 0.15)]
    r = AuthorRecord(name=name, source="openlibrary", url=f"{openlibrary.BASE}/authors/{ol_id}", genres=strong, works=works)
    for g in strong:
        r.fact("genre", g.replace("_", " "), next(w.url for w, gs in tagged if g in gs))
    if works:
        r.fact("works", f"{len(works)} works in the Open Library catalogue")
    return r


def enrich(db: Session, c: Creator, actor_id=None, fetch=True, use_ai=False):
    """Collect more evidence, write the research summary, score. Source failures are recorded, not hidden."""
    problems = []
    if fetch and c.openlibrary_id:
        try:
            with http.client() as hc:
                works = openlibrary.author_works(hc, c.openlibrary_id)
                art = None if c.cover else openlibrary.cover(hc, c.openlibrary_id)
            r = bibliography(c.name, c.openlibrary_id, works)
            r.cover = art
            apply_record(db, c, r)
        except http.SourceError as e:
            problems.append(str(e))
    if fetch and c.website:
        try:
            page = website.read(c.website)
            r = AuthorRecord(name=c.name, source="website", url=page["url"][:700], contact_email=page["email"])
            r.fact("contact_email", page["email"])
            r.fact("website_description", page["description"])
            apply_record(db, c, r)
        except http.SourceError as e:
            problems.append(str(e))
    db.flush()
    evidence = [{"id": s.id, "field": s.field, "value": s.value, "url": s.url} for s in
                db.scalars(select(CreatorSource).where(CreatorSource.creator_id == c.id).order_by(CreatorSource.id)) if s.field != "contact_email"]
    works = [{"title": w.title, "year": w.year, "series": w.series} for w in
             db.scalars(select(CreatorWork).where(CreatorWork.creator_id == c.id).order_by(CreatorWork.year.desc().nulls_last(), CreatorWork.id))]
    profile = {"name": c.name, "description": c.description, "country": c.country, "languages": c.languages, "genres": c.genres,
               "website": c.website, "contact_email": bool(c.contact_email)}
    out, by = ai.research(db, profile, evidence, works, use_ai)
    c.summary = out.summary
    c.research = {**out.model_dump(exclude={"summary"}), "generated_by": by, "prompt_version": ai.RESEARCH_V}
    c.research_status, c.enriched_at = "enriched", now()
    c.research_error = "; ".join(problems) or None
    if c.stage == "discovered":
        move(db, c, "researching", actor_id=actor_id, reason="Research collected")
    close_tasks(db, creator_id=c.id, kind="research")
    rescore(db, c)
    if c.priority == "needs_verification":
        add_task(db, "verify", f"Confirm missing details for {c.name}", c.id)


def apply_retention(db: Session, days: int) -> int:
    """Delete contact details we have no ongoing reason to hold."""
    cutoff = now() - timedelta(days=days)
    last_move = select(func.max(PipelineEvent.created_at)).where(PipelineEvent.creator_id == Creator.id).scalar_subquery()
    early = [s for s in ORDER if ORDER[s] < ORDER["contacted"]] + ["rejected"]
    ids = list(db.scalars(select(Creator.id).where(Creator.contact_email.is_not(None), Creator.stage.in_(early), last_move < cutoff)))
    db.execute(update(Creator).where(Creator.id.in_(ids)).values(contact_email=None, contact_status=None, contact_source=None, contact_checked_at=None))
    db.execute(delete(CreatorSource).where(CreatorSource.creator_id.in_(ids), CreatorSource.field == "contact_email"))
    return len(ids)
