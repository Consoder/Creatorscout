from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import helper
from ..security import rate_limit

router = APIRouter(tags=["helper"])


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=helper.LIMIT)


@router.post("/ask", dependencies=[rate_limit("ask", 30, 60)])
def ask(body: Question):
    """Open to everyone. Nothing about the question is stored."""
    return helper.ask(body.question)
