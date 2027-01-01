"""columns and indexes for finding similar names, searching titles and reading the board

Revision ID: d52e8a13bc06
Revises: c41d7f02ab95
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

from app.normalise import website_key
from app.similar import pieces

revision = "d52e8a13bc06"
down_revision = "c41d7f02ab95"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.add_column("creators", sa.Column("name_parts", ARRAY(sa.Text()), nullable=True))
    op.add_column("creators", sa.Column("site_key", sa.String(300), nullable=True))
    db, last = op.get_bind(), 0
    while rows := db.execute(sa.text("SELECT id, name_key, website FROM creators WHERE id > :last ORDER BY id LIMIT 2000"), {"last": last}).all():
        new = [{"i": i, "p": pieces(name), "s": (website_key(site) or "")[:300] or None} for i, name, site in rows]
        db.execute(sa.text("""UPDATE creators c SET name_parts = ARRAY(SELECT json_array_elements_text(x.p)), site_key = x.s
                              FROM json_to_recordset(CAST(:rows AS json)) AS x(i int, p json, s text) WHERE c.id = x.i"""), {"rows": json.dumps(new)})
        last = rows[-1].id
    op.create_index("ix_creators_name_parts", "creators", ["name_parts"], postgresql_using="gin")
    op.create_index("ix_creators_site_key", "creators", ["site_key"])
    op.create_index("ix_creators_board", "creators", ["stage", sa.text("fit_score DESC NULLS LAST"), "id"], postgresql_where=sa.text("merged_into_id IS NULL"))
    op.create_index("ix_creators_name_trgm", "creators", ["name"], postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"})
    op.create_index("ix_creators_name_key_trgm", "creators", ["name_key"], postgresql_using="gin", postgresql_ops={"name_key": "gin_trgm_ops"})
    op.create_index("ix_creator_works_title_trgm", "creator_works", ["title"], postgresql_using="gin", postgresql_ops={"title": "gin_trgm_ops"})
    op.execute("ANALYZE creators")


def downgrade() -> None:
    op.drop_index("ix_creator_works_title_trgm", "creator_works")
    for name in ("name_key_trgm", "name_trgm", "board", "site_key", "name_parts"):
        op.drop_index(f"ix_creators_{name}", "creators")
    op.drop_column("creators", "site_key")
    op.drop_column("creators", "name_parts")
