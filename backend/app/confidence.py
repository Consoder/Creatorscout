"""How sure are we of each thing we say about a writer, and why. Rules over recorded evidence: no model, no hidden number.

"unknown" means nobody looked or nothing was found. It is never the same as "no"."""
from datetime import datetime, timedelta
from urllib.parse import urlsplit

FRESH = timedelta(days=180)  # people change addresses


def _say(level: str, why: str) -> dict:
    return {"level": level, "why": why}


def _places(rows) -> set[str]:
    """Two pages of one site are one place, not two."""
    return {(urlsplit(r["url"]).hostname or r["source"]).removeprefix("www.") for r in rows}


def _identity(c, twins: int) -> dict:
    if twins:
        return _say("low", "Another record looks like the same person. Compare them first")
    if c.verification == "verified":
        return _say("high", "A person on the team checked this")
    if c.wikidata_id and c.openlibrary_id:
        return _say("high", "Found in two catalogues")
    if c.wikidata_id or c.openlibrary_id:
        return _say("medium", "Found in one catalogue")
    return _say("low", "Only a name so far, in no catalogue")


def _nationality(c, rows) -> dict:
    if not c.country:
        return _say("unknown", "No source names a country yet")
    if any(r["source"] == "manual" for r in rows):
        return _say("high", "A person on the team checked this")
    said = sorted({r["value"] for r in rows})
    if len(said) > 1:
        return _say("low", "Sources name different countries: " + ", ".join(said[:3]))
    n = len(_places(rows))
    return _say("high", f"{n} places agree") if n > 1 else _say("medium", "One place says so") if n else _say("low", "No source was kept for this")


def _genre(c, rows, works) -> dict:
    if not c.genres:
        return _say("unknown", "No book or catalogue names a genre yet")
    first = c.genres[0]
    if any(r["source"] == "manual" for r in rows):
        return _say("high", "A person on the team checked this")
    n = sum(first in (w["genres"] or []) for w in works)
    if n >= 5:
        return _say("high", f"{n} of their books are {first.replace('_', ' ')}")
    if n >= 2 or n and rows:
        return _say("medium", f"{n} of their books {'is' if n == 1 else 'are'} {first.replace('_', ' ')}")
    return _say("low", "One catalogue says so, no book confirms it" if not n else "Only one book says so")


def _books(works) -> dict:
    if not works:
        return _say("unknown", "No books collected yet. They may still have written some")
    n, dated = len(works), sum(bool(w["year"]) for w in works)
    text = f"{n} {'book' if n == 1 else 'books'} found, {dated} with a year"
    return _say("high" if n >= 5 and dated >= 0.6 * n else "medium" if n >= 2 else "low", text)


def _contact(c, at: datetime) -> dict:
    if not c.contact_email:
        return _say("unknown", "No public address found yet")
    if c.contact_status == "verified":
        return _say("high", "A person on the team checked it") if c.contact_checked_at and at - c.contact_checked_at < FRESH else _say("medium", "Checked more than half a year ago")
    return {"discovered": _say("medium", "Read on a public page, not checked yet"), "bounced": _say("low", "A letter came back"), "invalid": _say("low", "The address does not work"),
            "suppressed": _say("low", "They asked not to be contacted")}.get(c.contact_status, _say("low", "Typed in or imported, not checked yet"))


def judge(c, evidence: list[dict], works: list[dict], twins: int, at: datetime) -> dict:
    of = lambda f: [r for r in evidence if r["field"] == f]  # noqa: E731
    return {"identity": _identity(c, twins), "nationality": _nationality(c, of("country")), "genre": _genre(c, of("genre"), works), "publications": _books(works), "contact": _contact(c, at)}
