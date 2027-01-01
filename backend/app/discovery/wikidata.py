from ..normalise import COUNTRIES, QID_TO_COUNTRY, QID_TO_LANG, detect_genres
from . import http
from .base import AuthorRecord, Query, WorkRecord

SPARQL = "https://query.wikidata.org/sparql"
API = "https://www.wikidata.org/w/api.php"
OCCUPATIONS = {
    "any": ["Q6625963", "Q18844224", "Q11774202"],
    "novelist": ["Q6625963"],
    "screenwriter": ["Q28389"],
    "childrens": ["Q4853732"],
}
SOCIAL = {"P2002": ("x", "https://x.com/"), "P2003": ("instagram", "https://instagram.com/"),
          "P2013": ("facebook", "https://facebook.com/"), "P2397": ("youtube", "https://youtube.com/channel/")}


def _values(entity, prop):
    """Best-ranked, non-deprecated values of a property."""
    claims = [c for c in entity.get("claims", {}).get(prop, []) if c.get("rank") != "deprecated"]
    best = [c for c in claims if c.get("rank") == "preferred"] or claims
    return [c["mainsnak"]["datavalue"]["value"] for c in best if c["mainsnak"].get("snaktype") == "value"]


def _ids(entity, prop):
    return [v["id"] for v in _values(entity, prop) if isinstance(v, dict) and "id" in v]


def _label(entity, langs=("en", "fr", "de", "es", "mul")):
    labels = entity.get("labels", {})
    return next((labels[x]["value"] for x in langs if x in labels), None)


def fetch_entities(c, qids, props="labels|descriptions|claims|sitelinks"):
    out = {}
    qids = list(dict.fromkeys(qids))
    for i in range(0, len(qids), 50):
        data = http.get_json(c, API, {"action": "wbgetentities", "ids": "|".join(qids[i:i + 50]), "props": props,
                                      "languages": "en|fr|de|es|mul", "format": "json"})
        out.update({k: v for k, v in data.get("entities", {}).items() if "missing" not in v})
    return out


def parse_entity(q: str, e: dict, labels: dict, prefer=()) -> AuthorRecord | None:
    name = _label(e, ("mul", "en", "fr", "de", "es"))
    if not name:
        return None
    url = f"https://www.wikidata.org/wiki/{q}"
    r = AuthorRecord(name=name, source="wikidata", url=url, wikidata_id=q)
    r.fact("name", name)
    countries = [QID_TO_COUNTRY[i] for i in _ids(e, "P27") if i in QID_TO_COUNTRY]
    # Dual nationals count for the market being searched.
    r.country = next((x for x in countries if x in prefer), countries[0] if countries else None)
    for code in countries:
        r.fact("country", COUNTRIES[code][0])
    for i in _ids(e, "P6886") + _ids(e, "P1412"):
        code = QID_TO_LANG.get(i)
        if code and code not in r.languages:
            r.languages.append(code)
            r.fact("language", labels.get(i, code))
    genre_labels = [labels[i] for i in _ids(e, "P136") if i in labels]
    r.occupations = [labels[i] for i in _ids(e, "P106") if i in labels]
    r.genres = detect_genres(genre_labels + [o for o in r.occupations if "fiction" in o.lower()])
    for g in genre_labels:
        r.fact("genre", g)
    for o in r.occupations:
        r.fact("occupation", o)
    for award in [labels[i] for i in _ids(e, "P166") if i in labels][:8]:
        r.fact("award", award)
    births = [v["time"] for v in _values(e, "P569") if isinstance(v, dict) and "time" in v]
    if births and births[0][1:5].isdigit():
        r.birth_year = int(births[0][1:5])
        r.fact("birth_year", r.birth_year)
    r.deceased = bool(e.get("claims", {}).get("P570"))
    desc = e.get("descriptions", {})
    r.description = next((desc[x]["value"] for x in ("en", "fr", "de", "es") if x in desc), None)
    r.fact("description", r.description)
    sites = [v for v in _values(e, "P856") if isinstance(v, str)]
    if sites:
        r.website = sites[0]
        r.fact("website", r.website)
    for prop, (k, prefix) in SOCIAL.items():
        vals = [v for v in _values(e, prop) if isinstance(v, str)]
        if vals:
            r.socials[k] = prefix + vals[0]
            r.fact("social", r.socials[k])
    ol = [v for v in _values(e, "P648") if isinstance(v, str) and v.endswith("A")]
    r.openlibrary_id = ol[0] if ol else None
    links = e.get("sitelinks", {})
    order = [x + "wiki" for x in (r.languages or [])] + ["enwiki", "frwiki", "dewiki", "eswiki"]
    site = next((s for s in order if s in links), None)
    if site:
        r.wikipedia_url = f"https://{site[:-4]}.wikipedia.org/wiki/{links[site]['title'].replace(' ', '_')}"
        r.fact("wikipedia", r.wikipedia_url)
    for i in _ids(e, "P800")[:10]:
        if i in labels:
            r.works.append(WorkRecord(title=labels[i], url=f"https://www.wikidata.org/wiki/{i}"))
    return r


LABEL_PROPS = ("P136", "P106", "P166", "P800", "P6886", "P1412")


def records(c, qids, prefer=()) -> list[AuthorRecord]:
    ents = fetch_entities(c, qids)
    need = {i for e in ents.values() for p in LABEL_PROPS for i in _ids(e, p)[:12]}
    labels = {k: _label(v) for k, v in fetch_entities(c, sorted(need), "labels").items()}
    labels = {k: v for k, v in labels.items() if v}
    parsed = (parse_entity(q, ents[q], labels, prefer) for q in qids if q in ents)
    return [r for r in parsed if r and not r.deceased]


def discover(q: Query) -> list[AuthorRecord]:
    countries = [COUNTRIES[c][1] for c in q.countries if c in COUNTRIES]
    if not countries:
        raise http.SourceError("Wikidata discovery needs at least one target country")
    occ = " ".join("wd:" + o for o in OCCUPATIONS.get(q.creator_type, OCCUPATIONS["any"]))
    per_country = -(-q.limit // len(countries))
    found: list[AuthorRecord] = []
    with http.client(timeout=60) as c:
        for country in countries:  # one at a time: Wikimedia asks for no parallel requests
            ids: list[str] = []
            # Authors with a recorded genre first, then those linked to a bibliography, then the rest.
            for extra in ("?a wdt:P136 ?g.", "?a wdt:P648 ?ol.", ""):
                if len(ids) >= per_country:
                    break
                query = (f"SELECT DISTINCT ?a WHERE {{ VALUES ?occ {{ {occ} }} ?a wdt:P27 wd:{country}; wdt:P106 ?occ; wdt:P569 ?b. {extra} "
                         "FILTER(?b > '1945-01-01T00:00:00Z'^^xsd:dateTime) FILTER NOT EXISTS { ?a wdt:P570 ?d } } "
                         f"LIMIT {per_country * 2}")
                rows = http.get_json(c, SPARQL, {"query": query, "format": "json"})["results"]["bindings"]
                for row in rows:
                    i = row["a"]["value"].rsplit("/", 1)[1]
                    if i not in ids:
                        ids.append(i)
            found += records(c, ids[:per_country], (QID_TO_COUNTRY[country],))
    return found
