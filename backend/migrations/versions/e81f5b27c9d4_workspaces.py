"""every row belongs to a workspace

Everything that exists goes into one workspace. After this the previous version of the app can read but not add rows.

Revision ID: e81f5b27c9d4
Revises: d52e8a13bc06
"""
import sqlalchemy as sa
from alembic import op

revision = "e81f5b27c9d4"
down_revision = "d52e8a13bc06"
branch_labels = None
depends_on = None

TABLES = ["users", "campaigns", "campaign_creators", "creators", "creator_sources", "creator_works", "scoring_configs", "creator_scores", "pipeline_stages", "outreach_drafts", "outreach_events", "conversations",
          "suppressions", "community_memberships", "community_messages", "engagement_tasks", "duplicate_pairs", "jobs", "notifications", "reports", "llm_calls", "audit_logs"]
# table: (columns that were unique everywhere, and are now unique inside a workspace)
UNIQUE = [("creators", ["wikidata_id"]), ("creators", ["openlibrary_id"]), ("creators", ["import_key"]), ("scoring_configs", ["version"]), ("suppressions", ["key"]), ("notifications", ["dedupe_key"]),
          ("community_memberships", ["platform", "handle"]), ("community_messages", ["platform", "external_id"]), ("reports", ["period", "starts_on"])]
BOARD = [sa.text("fit_score DESC NULLS LAST"), "id"]


def drop_unique(table, columns):
    for c in sa.inspect(op.get_bind()).get_unique_constraints(table):
        if c["column_names"] == columns:
            op.drop_constraint(c["name"], table, type_="unique")


def upgrade() -> None:
    op.create_table("organizations", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(120), nullable=False), sa.Column("kind", sa.String(10), nullable=False),
                    sa.Column("used_at", sa.DateTime(timezone=True), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_organizations_used_at", "organizations", ["used_at"])
    op.create_index("ix_organizations_created_at", "organizations", ["created_at"])
    db = op.get_bind()
    filled = any(db.scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {t})")) for t in TABLES)
    org = db.scalar(sa.text("INSERT INTO organizations (name, kind, used_at, created_at) VALUES ('CreatorScout demo', 'team', now(), now()) RETURNING id")) if filled else None
    for t in TABLES:
        # A constant default fills the whole column at once without rewriting the table. It is removed straight after.
        op.add_column(t, sa.Column("organization_id", sa.Integer(), nullable=False, server_default=str(org) if org else None))
        if org:
            op.alter_column(t, "organization_id", server_default=None)
        op.create_foreign_key(f"{t}_organization_id_fkey", t, "organizations", ["organization_id"], ["id"], ondelete="CASCADE")
        op.create_index(f"ix_{t}_organization_id", t, ["organization_id"])
    for t, columns in UNIQUE:
        drop_unique(t, columns)
        op.create_unique_constraint(None, t, ["organization_id", *columns])
    drop_unique("users", ["email"])
    op.create_index("uq_users_email", "users", [sa.text("lower(email)")], unique=True, postgresql_where=sa.text("password_hash <> '!'"))
    op.drop_index("ix_creators_board", "creators")
    op.create_index("ix_creators_board", "creators", ["organization_id", "stage", *BOARD], postgresql_where=sa.text("merged_into_id IS NULL"))


def downgrade() -> None:
    """Only the first workspace survives: the old tables can't hold two."""
    op.execute("DELETE FROM organizations WHERE id <> (SELECT min(id) FROM organizations)")
    op.drop_index("ix_creators_board", "creators")
    op.create_index("ix_creators_board", "creators", ["stage", *BOARD], postgresql_where=sa.text("merged_into_id IS NULL"))
    op.drop_index("uq_users_email", "users")
    op.create_unique_constraint("users_email_key", "users", ["email"])
    for t, columns in UNIQUE:
        drop_unique(t, ["organization_id", *columns])
        op.create_unique_constraint(f"{t}_{'_'.join(columns)}_key", t, columns)
    for t in TABLES:
        op.drop_column(t, "organization_id")
    op.drop_table("organizations")
