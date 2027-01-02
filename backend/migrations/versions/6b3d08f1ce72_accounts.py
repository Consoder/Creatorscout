"""sessions kept on the server, reset links and two-step sign-in

Everyone signs in once more after this.

Revision ID: 6b3d08f1ce72
Revises: 0a94c7e35f61
"""
import sqlalchemy as sa
from alembic import op

revision = "6b3d08f1ce72"
down_revision = "0a94c7e35f61"
branch_labels = None
depends_on = None
WHEN = sa.DateTime(timezone=True)


def belongs(table, column="organization_id", to="organizations.id"):
    return sa.Column(column, sa.Integer(), sa.ForeignKey(to, ondelete="CASCADE"), nullable=False)


def upgrade() -> None:
    op.add_column("users", sa.Column("mfa_on", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("mfa_step", sa.Integer(), nullable=False, server_default="0"))
    op.alter_column("users", "mfa_on", server_default=None)
    op.alter_column("users", "mfa_step", server_default=None)
    op.add_column("users", sa.Column("mfa_secret", sa.String(200), nullable=True))
    op.add_column("users", sa.Column("mfa_spare", sa.JSON(), nullable=True))
    op.create_table("sessions", sa.Column("id", sa.Integer(), primary_key=True), belongs("sessions"), belongs("sessions", "user_id", "users.id"), sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
                    sa.Column("demo", sa.Boolean(), nullable=False), sa.Column("device", sa.String(60), nullable=False), sa.Column("seen_at", WHEN, nullable=False), sa.Column("expires_at", WHEN, nullable=False), sa.Column("created_at", WHEN, nullable=False))
    op.create_table("password_resets", sa.Column("id", sa.Integer(), primary_key=True), belongs("password_resets"), belongs("password_resets", "user_id", "users.id"), sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
                    sa.Column("expires_at", WHEN, nullable=False), sa.Column("created_at", WHEN, nullable=False))
    for t, columns in (("sessions", ("organization_id", "user_id", "expires_at", "created_at")), ("password_resets", ("organization_id", "user_id", "created_at"))):
        for c in columns:
            op.create_index(f"ix_{t}_{c}", t, [c])


def downgrade() -> None:
    op.drop_table("password_resets")
    op.drop_table("sessions")
    for c in ("mfa_spare", "mfa_secret", "mfa_step", "mfa_on"):
        op.drop_column("users", c)
