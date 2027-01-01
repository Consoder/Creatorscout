import csv
import io
import re

from ..normalise import country_code, detect_genres, language_code
from .base import AuthorRecord, WorkRecord
from .http import SourceError

COLUMNS = ["name", "country", "languages", "genres", "website", "email", "works", "description", "source_url"]
MAX_ROWS = 2000


def parse(raw: bytes, filename: str) -> tuple[list[AuthorRecord], list[dict]]:
    """Returns (records, rejected rows). Lists inside a cell are separated by ';' or '|'."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    header = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=header.count)  # Excel writes ';' in much of Europe
    rows = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    heads = {h.strip().lower() for h in rows.fieldnames or [] if h}
    if "name" not in heads:
        raise SourceError(f"The file needs a 'name' column. Supported columns: {', '.join(COLUMNS)}")
    out, bad = [], []
    for n, raw_row in enumerate(rows, start=2):
        if n > MAX_ROWS + 1:
            bad.append({"row": n, "reason": f"Only the first {MAX_ROWS} rows are imported"})
            break
        row = {k.strip().lower(): (v or "").strip() for k, v in raw_row.items() if k and not isinstance(v, list)}
        if not row.get("name"):
            bad.append({"row": n, "reason": "Name is empty"})
            continue
        split = lambda k, seps=";|,": [x.strip() for x in re.split(f"[{seps}]", row.get(k, "")) if x.strip()]
        url = row.get("source_url") or f"csv:{filename}#row{n}"
        r = AuthorRecord(name=row["name"], source="csv", url=url, country=country_code(row.get("country")))
        if row.get("country") and not r.country:
            bad.append({"row": n, "reason": f"Country '{row['country']}' not recognised; imported without it"})
        r.languages = list(dict.fromkeys(filter(None, map(language_code, split("languages")))))
        r.genres = detect_genres(split("genres"))
        r.website = row.get("website") or None
        r.contact_email = (row.get("email") or "").lower() or None
        r.description = row.get("description") or None
        r.works = [WorkRecord(title=t, url=url) for t in split("works", ";|")]
        for f, v in (("name", r.name), ("country", r.country and row["country"]), ("language", ", ".join(split("languages"))),
                     ("genre", ", ".join(split("genres"))), ("website", r.website), ("contact_email", r.contact_email),
                     ("description", r.description)):
            r.fact(f, v)
        out.append(r)
    return out, bad
