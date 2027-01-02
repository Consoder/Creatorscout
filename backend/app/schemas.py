from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, field_validator

from .normalise import COUNTRIES, GENRES, LANGUAGES
from .scoring import DEFAULT_WEIGHTS


def one_of(allowed, label):
    def check(v: list[str]):
        bad = [x for x in v if x not in allowed]
        if bad:
            raise ValueError(f"Unknown {label}: {', '.join(bad)}")
        return list(dict.fromkeys(v))
    return AfterValidator(check)


Countries = Annotated[list[str], one_of(COUNTRIES, "country")]
Languages = Annotated[list[str], one_of(LANGUAGES, "language")]
Genres = Annotated[list[str], one_of(GENRES, "genre")]
Platform = Literal["discord", "reddit", "facebook"]
Lang = Literal["en", "fr", "de", "es"]


class Login(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


    code: str | None = Field(default=None, max_length=20, description="From the authenticator app, or a spare code")


class Forgot(BaseModel):
    email: EmailStr


NewPassword = Annotated[str, Field(min_length=10, max_length=200)]


class Reset(BaseModel):
    token: str = Field(min_length=20, max_length=100)
    password: NewPassword


class PasswordChange(BaseModel):
    current: str = Field(max_length=200)
    password: NewPassword


class Code(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class Password(BaseModel):
    password: str = Field(max_length=200)


class PasswordAndCode(Password, Code):
    pass


class UserIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    role: Literal["viewer", "member", "manager", "admin"] = "member"
    password: NewPassword


class UserPatch(BaseModel):
    role: Literal["viewer", "member", "manager", "admin"] | None = None
    active: bool | None = None


class CampaignIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    countries: Countries = Field(min_length=1)
    languages: Languages = Field(min_length=1)
    genres: Genres = []
    creator_type: Literal["any", "novelist", "screenwriter", "childrens"] = "any"
    sources: list[Literal["wikidata", "openlibrary", "googlebooks"]] = Field(default=["wikidata", "openlibrary"], min_length=1)
    discovery_limit: int = Field(default=100, ge=5, le=500)


class StageIn(BaseModel):
    stage: str
    reason: str | None = Field(default=None, max_length=1000)


class CreatorPatch(BaseModel):
    country: str | None = None
    languages: Languages | None = None
    genres: Genres | None = None
    website: str | None = Field(default=None, max_length=500)
    contact_email: EmailStr | None = None
    source_url: str = Field(min_length=3, max_length=700, description="Where this was confirmed")
    verified: bool | None = None

    @field_validator("country")
    @classmethod
    def _country(cls, v):
        if v and v not in COUNTRIES:
            raise ValueError("Unknown country")
        return v


class ContactIn(BaseModel):
    status: Literal["verified", "invalid"]
    source_url: str | None = Field(default=None, min_length=3, max_length=700, description="Where the address was confirmed")


class SettleIn(BaseModel):
    arrived: bool


class Ids(BaseModel):
    creator_ids: list[int] = Field(min_length=1, max_length=500)


class DraftIn(BaseModel):
    creator_id: int
    language: Lang | None = None
    kind: Literal["initial", "followup", "reply"] = "initial"
    variant: Literal["work_led", "genre_led"] | None = None


class DraftPatch(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=8000)


class Note(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class ReplyIn(BaseModel):
    creator_id: int
    body: str = Field(min_length=1, max_length=20000)
    subject: str | None = Field(default=None, max_length=300)
    simulated: bool = False


class CategoryIn(BaseModel):
    category: Literal["interested", "requests_info", "not_interested", "requests_meeting", "wrong_contact", "opt_out", "unclear"]


class MembershipIn(BaseModel):
    creator_id: int
    platform: Platform
    handle: str = Field(min_length=1, max_length=120)
    community: str | None = Field(default=None, max_length=200)


class MessageIn(BaseModel):
    platform: Platform
    external_id: str = Field(min_length=1, max_length=120)
    handle: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=20000)
    channel: str | None = Field(default=None, max_length=200)
    posted_at: datetime | None = None
    simulated: bool = False


class Messages(BaseModel):
    messages: list[MessageIn] = Field(min_length=1, max_length=500)


class ResponseIn(BaseModel):
    response: str = Field(min_length=1, max_length=8000)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    creator_id: int | None = None
    assignee_id: int | None = None
    due_days: int = Field(default=3, ge=0, le=365)


class TaskPatch(BaseModel):
    status: Literal["open", "done", "cancelled"] | None = None
    assignee_id: int | None = None


class ScoringIn(BaseModel):
    weights: dict[str, int]
    high: int = Field(ge=1, le=100)
    medium: int = Field(ge=0, le=99)

    @field_validator("weights")
    @classmethod
    def _weights(cls, v):
        if set(v) != set(DEFAULT_WEIGHTS):
            raise ValueError(f"Weights must cover exactly: {', '.join(DEFAULT_WEIGHTS)}")
        if any(x < 0 for x in v.values()) or sum(v.values()) != 100:
            raise ValueError("Weights must be zero or more and add up to 100")
        return v
