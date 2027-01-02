"""an outbox for letters, and how sure we are of each address

Revision ID: 0a94c7e35f61
Revises: f2c67d10ab38
"""
import sqlalchemy as sa
from alembic import op

revision = "0a94c7e35f61"
down_revision = "f2c67d10ab38"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("creators", sa.Column("contact_status", sa.String(12), nullable=True))
    op.add_column("creators", sa.Column("contact_source", sa.String(700), nullable=True))
    op.add_column("creators", sa.Column("contact_checked_at", sa.DateTime(timezone=True), nullable=True))
    # Nobody confirmed the addresses we already have, so none of them may be written to until someone does.
    op.execute("""UPDATE creators c SET contact_status = CASE WHEN c.suppressed THEN 'suppressed' ELSE 'unverified' END,
                  contact_source = (SELECT s.url FROM creator_sources s WHERE s.creator_id = c.id AND s.field = 'contact_email' ORDER BY s.id LIMIT 1) WHERE c.contact_email IS NOT NULL""")
    when = sa.DateTime(timezone=True)
    op.create_table(
        "deliveries", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("draft_id", sa.Integer(), sa.ForeignKey("outreach_drafts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("creator_id", sa.Integer(), sa.ForeignKey("creators.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("key", sa.String(32), nullable=False, unique=True), sa.Column("provider", sa.String(12), nullable=False), sa.Column("provider_id", sa.String(120), nullable=True),
        sa.Column("address", sa.String(255), nullable=True), sa.Column("state", sa.String(12), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("started_at", when, nullable=True), sa.Column("next_try_at", when, nullable=True), sa.Column("error", sa.Text(), nullable=True), sa.Column("created_at", when, nullable=False))
    for c in ("organization_id", "draft_id", "creator_id", "actor_id", "created_at"):
        op.create_index(f"ix_deliveries_{c}", "deliveries", [c])
    op.create_index("ix_deliveries_due", "deliveries", ["state", "next_try_at"])
    # Letters a server dropped half way under the old rules: a person decides what happened.
    op.execute("""INSERT INTO deliveries (organization_id, draft_id, creator_id, key, provider, state, attempts, started_at, created_at, error)
                  SELECT organization_id, id, creator_id, md5(random()::text || id), 'smtp', 'sending', 1, created_at, created_at, NULL FROM outreach_drafts WHERE status = 'sending'""")


def downgrade() -> None:
    op.drop_table("deliveries")
    for c in ("contact_checked_at", "contact_source", "contact_status"):
        op.drop_column("creators", c)
