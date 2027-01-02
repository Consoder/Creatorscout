"""leases, tries and pauses for background jobs

Revision ID: f2c67d10ab38
Revises: e81f5b27c9d4
"""
import sqlalchemy as sa
from alembic import op

revision = "f2c67d10ab38"
down_revision = "e81f5b27c9d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("worker_id", sa.String(32), nullable=True))
    op.add_column("jobs", sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("jobs", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    op.alter_column("jobs", "attempts", server_default=None)
    op.add_column("jobs", sa.Column("next_try_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_jobs_due", "jobs", ["status", "next_try_at"])
    op.execute("UPDATE jobs SET lease_until = now() WHERE status = 'running'")  # the sweep picks these up


def downgrade() -> None:
    op.drop_index("ix_jobs_due", "jobs")
    for c in ("next_try_at", "attempts", "lease_until", "worker_id"):
        op.drop_column("jobs", c)
