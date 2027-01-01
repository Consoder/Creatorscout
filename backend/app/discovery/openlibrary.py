import re

from ..normalise import LANGUAGES, MARC_TO_LANG, detect_genres
from . import http, wikidata
from .base import AuthorRecord, Query, WorkRecord

BASE = "https://openlibrary.org"
FIELDS = "key,title,author_key,author_name,first_publish_year,language,subject"
SUBJECTS = {"science_fiction": "science fiction", "young_adult": "young adult fiction", "mystery": "detective and mystery stories",
            "historical": "historical fiction", "literary": "literary fiction"}


def _work(doc) -> WorkRecord:
    return WorkRecord(title=doc["title"], url=BASE + doc["key"], year=doc.get("first_publish_year"),
                      languages=[MARC_TO_LANG[x] for x in doc.get("language", []) if x in MARC_TO_LANG],
                      subjects=doc.get("subject", [])[:40])


def author_works(c, ol_id: str, limit: int = 60) -> list[WorkRecord]:
    data = http.get_json(c, f"{BASE}/search.json", {"q": f"author_key:{ol_id}", "fields": FIELDS, "limit": limit, "sort": "new"})
    return [_work(d) for d in data.get("docs", []) if d.get("title") and ol_id in d.get("author_key", [])]


def pick_cover(docs: list, ol_id: str) -> dict | None:
    """Catalogue entries sometimes mix up namesakes, so only recent fiction led by this author counts."""
    for d in docs:
        if (d.get("cover_i") or 0) > 0 and (d.get("author_key") or [None])[0] == ol_id and (d.get("first_publish_year") or 0) >= 1950 and detect_genres(d.get("subject", [])):
            return {"id": d["cover_i"], "title": d["title"]}
    return None


def cover(c, ol_id: str) -> dict | None:
    """The cover of the author's most widely published novel."""
    data = http.get_json(c, f"{BASE}/search.json", {"q": f"author_key:{ol_id}", "fields": "title,cover_i,author_key,first_publish_year,subject", "limit": 25, "sort": "editions"})
    return pick_cover(data.get("docs", []), ol_id)


def discover(q: Query) -> list[AuthorRecord]:
    """Find authors through their books.

    The catalogue lists translations under the same author, so a French edition does not make
    a French author. We keep works catalogued in the target language only, then use the author's
    linked Wikidata record for nationality. Authors known to be from another country are dropped.
    """
    langs = [x for x in q.languages if x in LANGUAGES]
    if not langs:
        raise http.SourceError("Open Library discovery needs at least one target language")
    genres = q.genres or ["romance", "fantasy"]
    seen: dict[str, AuthorRecord] = {}
    with http.client() as c:
        per = max(20, min(100, q.limit * 2 // (len(langs) * len(genres)) + 10))
        for lang in langs:
            for g in genres:
                skip = "" if lang == "en" else " -language:eng"  # drops most translated bestsellers
                query = f'language:{LANGUAGES[lang][1]}{skip} subject:"{SUBJECTS.get(g, g)}" first_publish_year:[2000 TO 2100]'
                data = http.get_json(c, f"{BASE}/search.json", {"q": query, "fields": FIELDS, "limit": per})
                for d in data.get("docs", []):
                    if not d.get("author_key") or d.get("language") != [LANGUAGES[lang][1]]:
                        continue
                    key, name = d["author_key"][0], d["author_name"][0]
                    r = seen.get(key)
                    if not r:
                        r = seen[key] = AuthorRecord(name=name, source="openlibrary", url=f"{BASE}/authors/{key}", openlibrary_id=key)
                        r.fact("name", name)
                    w = _work(d)
                    r.works.append(w)
                    if lang not in r.languages:
                        r.languages.append(lang)
                        r.fact("language", LANGUAGES[lang][0], w.url)
                    for got in detect_genres(w.subjects):
                        if got not in r.genres:
                            r.genres.append(got)
                            r.fact("genre", got, w.url)
        out, links = [], {}
        for key, r in list(seen.items())[:q.limit]:
            try:
                a = http.get_json(c, f"{BASE}/authors/{key}.json", attempts=2)
            except http.SourceError:
                continue  # unreadable author record: cannot check who this is, so leave it out
            years = re.findall(r"\b(1[89]\d\d|20\d\d)\b", str(a.get("birth_date", "")))
            r.birth_year = int(years[0]) if years else None
            r.fact("birth_year", r.birth_year)
            if a.get("death_date"):
                continue
            wd = (a.get("remote_ids") or {}).get("wikidata")
            if wd:
                links[wd] = r
            out.append(r)
        for w in (wikidata.records(c, list(links), q.countries) if links else []):
            r = links.pop(w.wikidata_id, None)
            if r:
                merge_identity(r, w)
        gone = {id(r) for r in links.values()}  # deceased or deleted on Wikidata
    return [r for r in out if id(r) not in gone and (r.country is None or not q.countries or r.country in q.countries)]


def merge_identity(r: AuthorRecord, w: AuthorRecord):
    for f in ("wikidata_id", "country", "description", "website", "wikipedia_url", "birth_year"):
        setattr(r, f, getattr(r, f) or getattr(w, f))
    for f in ("languages", "genres", "occupations"):
        setattr(r, f, list(dict.fromkeys(getattr(r, f) + getattr(w, f))))
    r.socials = {**w.socials, **r.socials}
    r.works += w.works
    r.facts += w.facts
