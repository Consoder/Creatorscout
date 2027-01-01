from dataclasses import dataclass, field


@dataclass
class Fact:
    field: str
    value: str
    url: str


@dataclass
class WorkRecord:
    title: str
    url: str
    year: int | None = None
    languages: list = field(default_factory=list)
    subjects: list = field(default_factory=list)


@dataclass
class AuthorRecord:
    """What every source adapter returns. `facts` carries the evidence for each field."""
    name: str
    source: str
    url: str
    wikidata_id: str | None = None
    openlibrary_id: str | None = None
    country: str | None = None
    languages: list = field(default_factory=list)
    genres: list = field(default_factory=list)
    occupations: list = field(default_factory=list)
    birth_year: int | None = None
    deceased: bool = False
    description: str | None = None
    website: str | None = None
    wikipedia_url: str | None = None
    contact_email: str | None = None
    socials: dict = field(default_factory=dict)
    cover: dict | None = None  # {"id": Open Library cover id, "title": the book it belongs to}
    works: list[WorkRecord] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)

    def fact(self, name: str, value, url: str | None = None):
        if value:
            self.facts.append(Fact(name, str(value), url or self.url))


@dataclass
class Query:
    countries: list
    languages: list
    genres: list
    limit: int
    creator_type: str = "any"
