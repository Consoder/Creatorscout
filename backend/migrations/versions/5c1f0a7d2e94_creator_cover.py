"""creator cover

Revision ID: 5c1f0a7d2e94
Revises: 26b4bbe5e60d
"""
import sqlalchemy as sa
from alembic import op

revision = "5c1f0a7d2e94"
down_revision = "26b4bbe5e60d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("creators", sa.Column("cover", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("creators", "cover")
