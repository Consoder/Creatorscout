"""Collects the demo dataset from live public sources into data/demo_authors.json.

    python -m app.collect

Only catalogue facts are stored (Wikidata and Open Library, both open data). No contact details.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from .discovery import http, openlibrary, wikidata
from .discovery.base import Query
from .services.creators import bibliography

OUT = Path(__file__).parent.parent / "data" / "demo_authors.json"
PLAN = [("French fiction authors", "FR", "fr", ["romance", "fantasy"], 100), ("German thriller and fantasy authors", "DE", "de", ["thriller", "fantasy", "mystery"], 40),
        ("Mexican fiction authors", "MX", "es", ["literary", "fantasy", "mystery"], 30)]


def main():
    data = []
    for name, country, lang, genres, n in PLAN:
        q = Query([country], [lang], genres, n)
        with ThreadPoolExecutor(2) as pool:  # two different hosts, each used one request at a time
            wd = pool.submit(wikidata.discover, q)
            ol = pool.submit(openlibrary.discover, Query([country], [lang], genres, max(10, n // 4)))
            records = wd.result() + ol.result()
        print(name, len(records), flush=True)
        out = []
        with http.client() as c:
            for r in records:
                items = [asdict(r)]
                if r.openlibrary_id:
                    try:
                        works = openlibrary.author_works(c, r.openlibrary_id, 40)
                        for w in works:
                            w.subjects = w.subjects[:12]
                        b = bibliography(r.name, r.openlibrary_id, works)
                        b.cover = openlibrary.cover(c, r.openlibrary_id)
                        items.append(asdict(b))
                    except http.SourceError as e:
                        print("  skipped works for", r.openlibrary_id, e, file=sys.stderr, flush=True)
                out.append(items)
        data.append({"name": name, "country": country, "language": lang, "genres": genres, "limit": n, "authors": out})
        OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print("saved", OUT.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
