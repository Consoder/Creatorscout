from ..config import get_settings
from ..normalise import LANGUAGES, detect_genres, name_key
from . import http
from .base import AuthorRecord, Query, WorkRecord

URL = "https://www.googleapis.com/books/v1/volumes"


def discover(q: Query) -> list[AuthorRecord]:
    key = get_settings().google_books_api_key
    if not key:
        raise http.SourceError("Google Books needs an API key. Set GOOGLE_BOOKS_API_KEY to use this source")
    seen: dict[str, AuthorRecord] = {}
    with http.client() as c:
        for lang in q.languages or ["en"]:
            for g in q.genres or ["fiction"]:
                data = http.get_json(c, URL, {"q": f'subject:"{g.replace("_", " ")}"', "langRestrict": lang, "maxResults": 40,
                                              "orderBy": "newest", "printType": "books", "key": key})
                for item in data.get("items", []):
                    v = item.get("volumeInfo", {})
                    if not v.get("authors") or not v.get("title"):
                        continue
                    name = v["authors"][0]
                    url = f"https://books.google.com/books?id={item['id']}"
                    r = seen.setdefault(name_key(name), AuthorRecord(name=name, source="googlebooks", url=url))
                    year = str(v.get("publishedDate", ""))[:4]
                    r.works.append(WorkRecord(v["title"], url, int(year) if year.isdigit() else None, [lang], v.get("categories", [])))
                    r.fact("name", name, url)
                    if lang not in r.languages:
                        r.languages.append(lang)
                        r.fact("language", LANGUAGES[lang][0] if lang in LANGUAGES else lang, url)
                    for got in detect_genres(v.get("categories", [])):
                        if got not in r.genres:
                            r.genres.append(got)
                            r.fact("genre", got, url)
    return list(seen.values())[:q.limit]
