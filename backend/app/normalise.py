"""Pure functions that turn messy source values into canonical ones."""
import hashlib
import re
import unicodedata

COUNTRIES = {  # code: (name, wikidata id, primary languages)
    "FR": ("France", "Q142", ["fr"]), "DE": ("Germany", "Q183", ["de"]), "MX": ("Mexico", "Q96", ["es"]),
    "ES": ("Spain", "Q29", ["es"]), "AR": ("Argentina", "Q414", ["es"]), "CO": ("Colombia", "Q739", ["es"]),
    "CL": ("Chile", "Q298", ["es"]), "IT": ("Italy", "Q38", ["it"]), "BR": ("Brazil", "Q155", ["pt"]),
    "AT": ("Austria", "Q40", ["de"]), "CH": ("Switzerland", "Q39", ["de", "fr", "it"]),
    "BE": ("Belgium", "Q31", ["fr", "nl"]), "CA": ("Canada", "Q16", ["en", "fr"]),
    "GB": ("United Kingdom", "Q145", ["en"]), "US": ("United States", "Q30", ["en"]),
}
QID_TO_COUNTRY = {v[1]: k for k, v in COUNTRIES.items()}
LANGUAGES = {"fr": ("French", "fre", "Q150"), "de": ("German", "ger", "Q188"), "es": ("Spanish", "spa", "Q1321"),
             "en": ("English", "eng", "Q1860"), "it": ("Italian", "ita", "Q652"), "pt": ("Portuguese", "por", "Q5146"),
             "nl": ("Dutch", "dut", "Q7411")}
MARC_TO_LANG = {v[1]: k for k, v in LANGUAGES.items()}
QID_TO_LANG = {v[2]: k for k, v in LANGUAGES.items()}

# Checked in order. Patterns run on accent-free lowercase text.
GENRE_PATTERNS = {
    "science_fiction": r"science[ -]?fiction|sci-?fi|\bsf\b|ciencia ficcion|dystop|cyberpunk|space opera|speculative",
    "fantasy": r"fantas(y|tique|ia|tik)|fantastic fiction|fantastico|magic|dragons?\b|vampir|urban fantasy|fairy tale",
    "romance": r"romance|romantic|love stor|sentimental|liebesroman|novela rosa|romantica|feel-good|chick[ -]?lit",
    "mystery": r"myster|detective|crime|police|policier|polar\b|krimi|kriminal|policiac|noir|whodunit|murder|negra",
    "thriller": r"thriller|suspense|espionage|espionnage|spy\b",
    "horror": r"horror|horreur|terror\b|gothic|ghost stor",
    "historical": r"historical (fiction|novel|romance)|roman historique|historischer roman|novela historica",
    "young_adult": r"young adult|jeunesse|jugend|juvenil|children'?s|teen",
    "drama": r"drama|family saga|domestic fiction",
    "literary": r"literary fiction|literary|autofiction|psychological novel|magic(al)? realism",
}
GENRES = list(GENRE_PATTERNS)
SERIES_RE = re.compile(
    r"(?:\b(?:tomes?|t\.|vol(?:ume|umen)?\.?|band|bd\.|teil|livre|libro|book|episode|saison|folge|parte)\s*(?:\d+|[ivx]+)\b|#\s*\d+)", re.I)


def strip_accents(s: str) -> str:
    if s.isascii():
        return s
    s = s.replace("ß", "ss").replace("œ", "oe").replace("æ", "ae").replace("ø", "o")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def name_key(name: str) -> str:
    """'Lévy, Marc' and 'Marc Levy' share a key."""
    return " ".join(sorted(re.findall(r"[^\W_]+", strip_accents(name).lower())))


def title_key(title: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", strip_accents(title).lower()))[:300]


def import_key(name: str, country: str | None, website: str | None) -> str:
    return hashlib.sha256(f"{name_key(name)}|{country or ''}|{website_key(website)}".encode()).hexdigest()


def website_key(url: str | None) -> str:
    return re.sub(r"^(https?://)?(www\.)?", "", (url or "").strip().lower()).rstrip("/")


def detect_genres(texts) -> list[str]:
    """Canonical genres, most frequently evidenced first."""
    counts: dict[str, int] = {}
    for t in texts:
        plain = strip_accents(str(t)).lower()
        for g, p in GENRE_PATTERNS.items():
            if re.search(p, plain):
                counts[g] = counts.get(g, 0) + 1
    return sorted(counts, key=lambda g: (-counts[g], GENRES.index(g)))


def detect_series(title: str, subjects=()) -> str | None:
    for s in subjects:
        m = re.match(r"series?:(.+)", str(s), re.I)
        if m:
            return m.group(1).replace("_", " ").strip()[:300]
    m = SERIES_RE.search(title)
    return m.group(0).strip() if m else None


def country_code(value: str | None) -> str | None:
    if not value:
        return None
    v = strip_accents(value).strip().lower()
    alias = {"deutschland": "DE", "allemagne": "DE", "mexique": "MX", "espana": "ES", "uk": "GB", "usa": "US", "brasil": "BR"}
    return alias.get(v) or next((c for c, (n, *_) in COUNTRIES.items() if v in (c.lower(), n.lower())), None)


def language_code(value: str | None) -> str | None:
    if not value:
        return None
    v = strip_accents(value).strip().lower()
    alias = {"francais": "fr", "deutsch": "de", "espanol": "es", "castellano": "es"}
    return alias.get(v) or next((c for c, (n, m, _) in LANGUAGES.items() if v in (c, n.lower(), m)), None)
