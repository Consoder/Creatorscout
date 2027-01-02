"""answers to repeated requests, request times and kinds of errors

Revision ID: c58e1f9a7d24
Revises: 6b3d08f1ce72
"""
import sqlalchemy as sa
from alembic import op

revision = "c58e1f9a7d24"
down_revision = "6b3d08f1ce72"
branch_labels = None
depends_on = None


def upgrade() -> None:
    when = sa.DateTime(timezone=True)
    op.create_table("answers", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("session_id", sa.Integer(), sa.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False), sa.Column("key", sa.String(100), nullable=False), sa.Column("what", sa.String(64), nullable=False),
                    sa.Column("status", sa.Integer(), nullable=True), sa.Column("body", sa.Text(), nullable=True), sa.Column("created_at", when, nullable=False), sa.UniqueConstraint("session_id", "key"))
    for c in ("organization_id", "session_id", "created_at"):
        op.create_index(f"ix_answers_{c}", "answers", [c])
    op.create_table("request_stats", sa.Column("hour", sa.Integer(), primary_key=True, autoincrement=False), sa.Column("route", sa.String(120), primary_key=True), sa.Column("bucket", sa.Integer(), primary_key=True, autoincrement=False),
                    sa.Column("broke", sa.Boolean(), primary_key=True), sa.Column("n", sa.Integer(), nullable=False))
    op.create_table("error_groups", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("kind", sa.String(80), nullable=False), sa.Column("place", sa.String(160), nullable=False), sa.Column("route", sa.String(160), nullable=False),
                    sa.Column("n", sa.Integer(), nullable=False), sa.Column("first_at", when, nullable=False), sa.Column("last_at", when, nullable=False), sa.Column("last_ref", sa.String(80), nullable=False), sa.UniqueConstraint("kind", "place", "route"))
    op.create_index("ix_error_groups_last_at", "error_groups", ["last_at"])


def downgrade() -> None:
    for t in ("error_groups", "request_stats", "answers"):
        op.drop_table(t)
