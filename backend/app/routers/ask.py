import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .. import counts, helper
from ..db import get_db
from ..security import current_user, rate_limit

router = APIRouter(tags=["helper"])


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=helper.LIMIT)
    page: Literal["overview", "find", "choose", "letters", "replies", "creators", "campaigns", "research", "outreach", "conversations", "pipeline", "community", "tasks", "analytics"] | None = None


@router.post("/ask", dependencies=[rate_limit("ask", 30, 60)])
def ask(body: Question, request: Request, db: Session = Depends(get_db)):
    """Open to everyone. Someone who is signed in also gets live numbers, from their own workspace only. Nothing about
    the question is stored."""
    try:
        current_user(request, db)
        mine = db
    except HTTPException:
        mine = None
    try:
        return counts.ask(body.question, body.page, mine) or helper.ask(body.question)
    except SQLAlchemyError:  # the written answers need no database
        logging.getLogger("creatorscout").exception("The helper could not count")
        return helper.ask(body.question)
