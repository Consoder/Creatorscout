"""reply in english

Revision ID: 8a3e6b90c1d7
Revises: 5c1f0a7d2e94
"""
import sqlalchemy as sa
from alembic import op

revision = "8a3e6b90c1d7"
down_revision = "5c1f0a7d2e94"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("conversations", sa.Column("english", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("conversations", "english")
