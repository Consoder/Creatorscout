from fastapi import HTTPException
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from ..models import Creator


def row(obj, *skip) -> dict:
    return {a.key: getattr(obj, a.key) for a in inspect(obj).mapper.column_attrs if a.key not in ("organization_id", *skip)}


def get_or_404(db: Session, model, id_: int, label: str):
    x = db.get(model, id_)
    if not x:
        raise HTTPException(404, f"{label} not found")
    return x


def creator_brief(c: Creator) -> dict:
    return {k: getattr(c, k) for k in ("id", "name", "country", "languages", "genres", "description", "stage", "fit_score", "priority", "research_status",
                                       "verification", "first_source", "suppressed", "website", "wikipedia_url", "cover", "contact_status")}
