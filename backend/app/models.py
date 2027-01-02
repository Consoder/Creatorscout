from datetime import datetime, timezone

from sqlalchemy import DDL, JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, event, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from . import similar
from .db import Base, Tenant
from .normalise import website_key

# Lets PostgreSQL search inside names and titles with an index.
event.listen(Base.metadata, "before_create", DDL("CREATE EXTENSION IF NOT EXISTS pg_trgm"))


def now() -> datetime:
    return datetime.now(timezone.utc)


def fk(target: str, **kw):
    return mapped_column(ForeignKey(target, ondelete=kw.pop("ondelete", "CASCADE")), index=True, **kw)


class TS:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class Organization(TS, Base):
    """A workspace. Everything below belongs to exactly one, and a signed-in person only ever sees their own (see db.py)."""
    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10), default="team")  # team | demo: one visitor's private copy, deleted when unused
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


NO_LOGIN = "!"  # the password hash of a visitor's copy of a demo account: nobody can sign in with it


class User(TS, Tenant, Base):
    __tablename__ = "users"
    # An email signs in to one account. The copies in demo workspaces can't sign in, so they may repeat it.
    __table_args__ = (Index("uq_users_email", text("lower(email)"), unique=True, postgresql_where=text(f"password_hash <> '{NO_LOGIN}'")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20), default="member")  # admin | manager | member | viewer
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    mfa_on: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret: Mapped[str | None] = mapped_column(String(200))  # encrypted with a key made from SECRET_KEY
    mfa_step: Mapped[int] = mapped_column(Integer, default=0)  # the newest code used, so none works twice
    mfa_spare: Mapped[list | None] = mapped_column(JSON)  # fingerprints of the spare codes


class SignedIn(TS, Tenant, Base):
    """One browser that is signed in. Deleting the row signs it out at once."""
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = fk("users.id")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    device: Mapped[str] = mapped_column(String(60))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PasswordReset(TS, Tenant, Base):
    __tablename__ = "password_resets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = fk("users.id")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Campaign(TS, Tenant, Base):
    __tablename__ = "campaigns"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    countries: Mapped[list] = mapped_column(JSON, default=list)
    languages: Mapped[list] = mapped_column(JSON, default=list)
    genres: Mapped[list] = mapped_column(JSON, default=list)
    creator_type: Mapped[str] = mapped_column(String(60), default="any")
    sources: Mapped[list] = mapped_column(JSON, default=list)
    discovery_limit: Mapped[int] = mapped_column(Integer, default=100)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | active | archived
    created_by: Mapped[int | None] = fk("users.id", nullable=True, ondelete="SET NULL")


class CampaignCreator(TS, Tenant, Base):
    __tablename__ = "campaign_creators"
    __table_args__ = (UniqueConstraint("campaign_id", "creator_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = fk("campaigns.id")
    creator_id: Mapped[int] = fk("creators.id")
    source: Mapped[str] = mapped_column(String(30))


class Creator(TS, Tenant, Base):
    __tablename__ = "creators"
    __table_args__ = (UniqueConstraint("organization_id", "wikidata_id"), UniqueConstraint("organization_id", "openlibrary_id"), UniqueConstraint("organization_id", "import_key"),
                      Index("ix_creators_name_parts", "name_parts", postgresql_using="gin"),
                      Index("ix_creators_board", "organization_id", "stage", text("fit_score DESC NULLS LAST"), "id", postgresql_where=text("merged_into_id IS NULL")),
                      Index("ix_creators_name_trgm", "name", postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"}),
                      Index("ix_creators_name_key_trgm", "name_key", postgresql_using="gin", postgresql_ops={"name_key": "gin_trgm_ops"}))
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    name_key: Mapped[str] = mapped_column(String(255), index=True)
    name_parts: Mapped[list | None] = mapped_column(ARRAY(Text))  # pieces of name_key, see similar.py
    site_key: Mapped[str | None] = mapped_column(String(300), index=True)  # the website without https, www and so on
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    languages: Mapped[list] = mapped_column(JSON, default=list)
    genres: Mapped[list] = mapped_column(JSON, default=list)  # ordered, first is primary
    occupations: Mapped[list] = mapped_column(JSON, default=list)
    birth_year: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    cover: Mapped[dict | None] = mapped_column(JSON)
    website: Mapped[str | None] = mapped_column(String(500))
    wikipedia_url: Mapped[str | None] = mapped_column(String(500))
    contact_email: Mapped[str | None] = mapped_column(String(255))
    contact_status: Mapped[str | None] = mapped_column(String(12))  # discovered | unverified | verified | bounced | invalid | suppressed
    contact_source: Mapped[str | None] = mapped_column(String(700))  # where the address was found, or confirmed
    contact_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    socials: Mapped[dict] = mapped_column(JSON, default=dict)
    wikidata_id: Mapped[str | None] = mapped_column(String(30))
    openlibrary_id: Mapped[str | None] = mapped_column(String(30))
    import_key: Mapped[str | None] = mapped_column(String(64))
    first_source: Mapped[str] = mapped_column(String(30))
    stage: Mapped[str] = mapped_column(String(30), default="discovered", index=True)
    research_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | enriched | failed
    research_error: Mapped[str | None] = mapped_column(Text)
    verification: Mapped[str] = mapped_column(String(20), default="pending")  # pending | verified
    summary: Mapped[str | None] = mapped_column(Text)
    research: Mapped[dict] = mapped_column(JSON, default=dict)
    fit_score: Mapped[float | None] = mapped_column(Float, index=True)
    priority: Mapped[str | None] = mapped_column(String(20), index=True)
    suppressed: Mapped[bool] = mapped_column(Boolean, default=False)
    merged_into_id: Mapped[int | None] = fk("creators.id", nullable=True, ondelete="SET NULL")
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    works: Mapped[list["CreatorWork"]] = relationship(cascade="all, delete-orphan")
    sources: Mapped[list["CreatorSource"]] = relationship(cascade="all, delete-orphan")

    @validates("name_key", "website", "contact_email")
    def _follow(self, field, value):
        """What depends on a field always follows it. A new address has never been checked, whatever the old one was."""
        if field == "contact_email":
            if value != self.contact_email:
                self.contact_status, self.contact_source, self.contact_checked_at = "unverified" if value else None, None, None
        elif field == "name_key":
            self.name_parts = similar.pieces(value)
        else:
            self.site_key = (website_key(value) or None) and website_key(value)[:300]
        return value


class CreatorSource(TS, Tenant, Base):
    """One piece of evidence: this field had this value at this URL."""
    __tablename__ = "creator_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = fk("creators.id")
    source: Mapped[str] = mapped_column(String(30))
    url: Mapped[str] = mapped_column(String(700))
    field: Mapped[str] = mapped_column(String(40))
    value: Mapped[str] = mapped_column(Text)


class CreatorWork(TS, Tenant, Base):
    __tablename__ = "creator_works"
    __table_args__ = (UniqueConstraint("creator_id", "title_key"), Index("ix_creator_works_title_trgm", "title", postgresql_using="gin", postgresql_ops={"title": "gin_trgm_ops"}))
    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = fk("creators.id")
    title: Mapped[str] = mapped_column(String(500))
    title_key: Mapped[str] = mapped_column(String(300))
    year: Mapped[int | None] = mapped_column(Integer)
    languages: Mapped[list] = mapped_column(JSON, default=list)
    genres: Mapped[list] = mapped_column(JSON, default=list)
    series: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(30))
    url: Mapped[str] = mapped_column(String(700))


class ScoringConfig(TS, Tenant, Base):
    __tablename__ = "scoring_configs"
    __table_args__ = (UniqueConstraint("organization_id", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(20))
    weights: Mapped[dict] = mapped_column(JSON)
    thresholds: Mapped[dict] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = fk("users.id", nullable=True, ondelete="SET NULL")


class CreatorScore(TS, Tenant, Base):
    __tablename__ = "creator_scores"
    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = fk("creators.id")
    campaign_id: Mapped[int | None] = fk("campaigns.id", nullable=True, ondelete="SET NULL")
    model_version: Mapped[str] = mapped_column(String(20))
    total: Mapped[float] = mapped_column(Float)
    priority: Mapped[str] = mapped_column(String(20))
    breakdown: Mapped[list] = mapped_column(JSON)


class PipelineEvent(TS, Tenant, Base):
    """Append-only stage history. Every funnel number is computed from these rows."""
    __tablename__ = "pipeline_stages"
    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = fk("creators.id")
    from_stage: Mapped[str | None] = mapped_column(String(30))
    to_stage: Mapped[str] = mapped_column(String(30), index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[int | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)


class OutreachDraft(TS, Tenant, Base):
    __tablename__ = "outreach_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = fk("creators.id")
    campaign_id: Mapped[int | None] = fk("campaigns.id", nullable=True, ondelete="SET NULL")
    kind: Mapped[str] = mapped_column(String(20), default="initial")  # initial | followup | reply
    language: Mapped[str] = mapped_column(String(5))
    variant: Mapped[str] = mapped_column(String(20), default="work_led")
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    english_subject: Mapped[str | None] = mapped_column(String(300))
    english_body: Mapped[str | None] = mapped_column(Text)
    translation_stale: Mapped[bool] = mapped_column(Boolean, default=False)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    generated_by: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending|approved|rejected|sending|unsure|sent|failed
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[int | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OutreachEvent(TS, Tenant, Base):
    __tablename__ = "outreach_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = fk("creators.id")
    draft_id: Mapped[int | None] = fk("outreach_drafts.id", nullable=True, ondelete="SET NULL")
    event: Mapped[str] = mapped_column(String(20), index=True)  # sent | delivered | bounced | replied | failed
    channel: Mapped[str] = mapped_column(String(20))
    detail: Mapped[str | None] = mapped_column(Text)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)


class Delivery(TS, Tenant, Base):
    """The outbox. A row is saved together with the decision to send, before anything leaves, so a crash never loses a letter.

    waiting > sending > sent > delivered | bounced. From sending also: back to waiting (it surely didn't go out),
    failed (and never will), or unsure (it may have gone out, and a person has to look)."""
    __tablename__ = "deliveries"
    __table_args__ = (Index("ix_deliveries_due", "state", "next_try_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = fk("outreach_drafts.id")
    creator_id: Mapped[int] = fk("creators.id")
    actor_id: Mapped[int | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    key: Mapped[str] = mapped_column(String(32), unique=True)  # the same for every try, so the mail service can spot a repeat
    provider: Mapped[str] = mapped_column(String(12))  # simulated | smtp | resend
    provider_id: Mapped[str | None] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(String(255))  # cleared once the outcome is known
    state: Mapped[str] = mapped_column(String(12), default="waiting")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)


class Conversation(TS, Tenant, Base):
    """One message in the thread with a creator."""
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = fk("creators.id")
    draft_id: Mapped[int | None] = fk("outreach_drafts.id", nullable=True, ondelete="SET NULL")
    direction: Mapped[str] = mapped_column(String(10))  # out | in
    channel: Mapped[str] = mapped_column(String(20), default="email")
    subject: Mapped[str | None] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    english: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(30))
    sentiment: Mapped[str | None] = mapped_column(String(20))
    rationale: Mapped[str | None] = mapped_column(Text)
    classified_by: Mapped[str | None] = mapped_column(String(80))
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)


class Suppression(TS, Tenant, Base):
    """Opt-outs outlive the creator record, so a re-import cannot re-contact someone."""
    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("organization_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(300))
    reason: Mapped[str] = mapped_column(String(200))


class CommunityMembership(TS, Tenant, Base):
    __tablename__ = "community_memberships"
    __table_args__ = (UniqueConstraint("organization_id", "platform", "handle"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = fk("creators.id")
    platform: Mapped[str] = mapped_column(String(20))
    handle: Mapped[str] = mapped_column(String(120))
    community: Mapped[str | None] = mapped_column(String(200))


class CommunityMessage(TS, Tenant, Base):
    __tablename__ = "community_messages"
    __table_args__ = (UniqueConstraint("organization_id", "platform", "external_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(120))
    handle: Mapped[str] = mapped_column(String(120))
    channel: Mapped[str | None] = mapped_column(String(200))
    creator_id: Mapped[int | None] = fk("creators.id", nullable=True, ondelete="SET NULL")
    body: Mapped[str] = mapped_column(Text)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    category: Mapped[str | None] = mapped_column(String(30))
    needs_response: Mapped[bool] = mapped_column(Boolean, default=False)
    suggestion: Mapped[str | None] = mapped_column(Text)
    guidance: Mapped[list] = mapped_column(JSON, default=list)
    classified_by: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)  # open | answered | resolved
    response: Mapped[str | None] = mapped_column(Text)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)


class Task(TS, Tenant, Base):
    __tablename__ = "engagement_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)  # research|verify|followup|meeting|reply|community|duplicate|general
    title: Mapped[str] = mapped_column(String(300))
    creator_id: Mapped[int | None] = fk("creators.id", nullable=True)
    message_id: Mapped[int | None] = fk("community_messages.id", nullable=True)
    assignee_id: Mapped[int | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)  # open | done | cancelled
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto: Mapped[bool] = mapped_column(Boolean, default=True)


class DuplicatePair(TS, Tenant, Base):
    __tablename__ = "duplicate_pairs"
    __table_args__ = (UniqueConstraint("a_id", "b_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    a_id: Mapped[int] = fk("creators.id")
    b_id: Mapped[int] = fk("creators.id")
    similarity: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | merged | distinct


class Job(TS, Tenant, Base):
    """Background work. Whoever runs it holds a lease that ends soon unless it keeps renewing it (see services/jobs.py)."""
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_due", "status", "next_try_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    campaign_id: Mapped[int | None] = fk("campaigns.id", nullable=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued | running | done | failed
    progress: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    worker_id: Mapped[str | None] = mapped_column(String(32))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(TS, Tenant, Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("organization_id", "dedupe_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(300))
    link: Mapped[str | None] = mapped_column(String(300))
    dedupe_key: Mapped[str | None] = mapped_column(String(120))
    read: Mapped[bool] = mapped_column(Boolean, default=False)


class Report(TS, Tenant, Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("organization_id", "period", "starts_on"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    period: Mapped[str] = mapped_column(String(10))  # daily | weekly
    starts_on: Mapped[str] = mapped_column(String(10))
    data: Mapped[dict] = mapped_column(JSON)
    narrative: Mapped[str] = mapped_column(Text)
    generated_by: Mapped[str] = mapped_column(String(80))


class LLMCall(TS, Tenant, Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    task: Mapped[str] = mapped_column(String(40))
    prompt_version: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(80))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)


class AuditLog(TS, Tenant, Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer, index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Answer(TS, Tenant, Base):
    """The answer to a request that carried an Idempotency-Key, kept for an hour. Gone with the session it belongs to."""
    __tablename__ = "answers"
    __table_args__ = (UniqueConstraint("session_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = fk("sessions.id")
    key: Mapped[str] = mapped_column(String(100))
    what: Mapped[str] = mapped_column(String(64))  # fingerprint of the request
    status: Mapped[int | None] = mapped_column(Integer)  # empty while it is being worked on
    body: Mapped[str | None] = mapped_column(Text)


class RequestStat(Base):
    """How many requests took about how long, in one hour. See watch.py."""
    __tablename__ = "request_stats"
    hour: Mapped[int] = mapped_column(Integer, primary_key=True)
    route: Mapped[str] = mapped_column(String(120), primary_key=True)
    bucket: Mapped[int] = mapped_column(Integer, primary_key=True)
    broke: Mapped[bool] = mapped_column(Boolean, primary_key=True)
    n: Mapped[int] = mapped_column(Integer)


class ErrorGroup(Base):
    """One kind of unexpected error at one place. Holds no message and no personal detail."""
    __tablename__ = "error_groups"
    __table_args__ = (UniqueConstraint("kind", "place", "route"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(80))
    place: Mapped[str] = mapped_column(String(160))
    route: Mapped[str] = mapped_column(String(160))
    n: Mapped[int] = mapped_column(Integer)
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_ref: Mapped[str] = mapped_column(String(80))  # the request or job whose log line has the details


class RateHit(Base):
    """How often one visitor did one thing in one time slot. The visitor is stored only as a keyed hash."""
    __tablename__ = "rate_hits"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    slot: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)  # when the slot began, in seconds, so slots of any length compare
    count: Mapped[int] = mapped_column(Integer)
