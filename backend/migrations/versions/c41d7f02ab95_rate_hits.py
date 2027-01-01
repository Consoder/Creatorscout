"""request counts shared by every copy of the API

Revision ID: c41d7f02ab95
Revises: 8a3e6b90c1d7
"""
import sqlalchemy as sa
from alembic import op

revision = "c41d7f02ab95"
down_revision = "8a3e6b90c1d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("rate_hits", sa.Column("key", sa.String(64), primary_key=True), sa.Column("slot", sa.Integer(), primary_key=True), sa.Column("count", sa.Integer(), nullable=False))
    op.create_index("ix_rate_hits_slot", "rate_hits", ["slot"])


def downgrade() -> None:
    op.drop_table("rate_hits")
