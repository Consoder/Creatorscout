from fastapi import HTTPException, Query, Response
from sqlalchemy import func, inspect, literal, select
from sqlalchemy.orm import Session

from ..models import Creator


def row(obj, *skip) -> dict:
    return {a.key: getattr(obj, a.key) for a in inspect(obj).mapper.column_attrs if a.key not in ("organization_id", *skip)}


def get_or_404(db: Session, model, id_: int, label: str):
    x = db.get(model, id_)
    if not x:
        raise HTTPException(404, f"{label} not found")
    return x


class Page:
    """`limit` and `offset` for a list. The whole number of rows is sent as X-Total-Count."""

    def __init__(self, limit: int, most: int):
        self.default, self.most = limit, most

    def __call__(self, response: Response, limit: int | None = Query(None, ge=1), offset: int = Query(0, ge=0, le=1_000_000)):
        size = min(limit or self.default, self.most)

        def cut(db: Session, q):
            response.headers["X-Total-Count"] = str(db.scalar(select(func.count()).select_from(q.with_only_columns(literal(1), maintain_column_froms=True).order_by(None).subquery())))
            return q.limit(size).offset(offset)
        return cut


def creator_brief(c: Creator) -> dict:
    return {k: getattr(c, k) for k in ("id", "name", "country", "languages", "genres", "description", "stage", "fit_score", "priority", "research_status",
                                       "verification", "first_source", "suppressed", "website", "wikipedia_url", "cover", "contact_status")}
