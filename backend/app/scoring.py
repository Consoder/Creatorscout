"""Creator fit score. Pure arithmetic over recorded facts: same inputs, same score. No LLM involved."""
from dataclasses import dataclass, field

from .normalise import COUNTRIES, LANGUAGES

DEFAULT_WEIGHTS = {"genre": 25, "experience": 20, "serial": 20, "market": 15, "presence": 10, "completeness": 10}
DEFAULT_THRESHOLDS = {"high": 70, "medium": 45}
LABELS = {"genre": "Genre relevance", "experience": "Published writing experience", "serial": "Serial storytelling potential",
          "market": "Language and market fit", "presence": "Public professional presence", "completeness": "Data completeness"}
SCRIPT_WORDS = ("screenwriter", "scriptwriter", "playwright", "comics", "scenarist", "podcast", "radio")


@dataclass
class ScoreInput:
    genres: list = field(default_factory=list)
    languages: list = field(default_factory=list)
    country: str | None = None
    occupations: list = field(default_factory=list)
    work_years: list = field(default_factory=list)  # one entry per work, None when the year is unknown
    series_works: int = 0
    website: bool = False
    wikipedia: bool = False
    socials: int = 0
    contact: bool = False
    description: bool = False
    target_genres: list = field(default_factory=list)
    target_languages: list = field(default_factory=list)
    target_countries: list = field(default_factory=list)
    current_year: int = 2027


def _genre(i):
    if not i.genres:
        return 0, "No genre evidence found"
    if not i.target_genres:
        return 0.6, "No target genre set for this campaign; fiction genres known"
    if i.genres[0] in i.target_genres:
        return 1, f"Primary genre {i.genres[0]} is a campaign target"
    hit = [g for g in i.genres if g in i.target_genres]
    if hit:
        return 0.7, f"Secondary genre {hit[0]} is a campaign target"
    return 0.25, f"Writes {', '.join(i.genres[:2])}, outside the campaign targets"


def _experience(i):
    n = len(i.work_years)
    base = 0 if n == 0 else 0.35 if n <= 2 else 0.55 if n <= 5 else 0.7 if n <= 14 else 0.8
    years = [y for y in i.work_years if y]
    recent = bool(years) and max(years) >= i.current_year - 5
    why = f"{n} works on record" + (f", latest {max(years)}" if years else "")
    return base + (0.2 if recent else 0), why


def _serial(i):
    r, why = 0.0, []
    if i.series_works:
        r += 0.5 if i.series_works >= 3 else 0.35
        why.append(f"{i.series_works} works carry a series marker")
    years = sorted(y for y in i.work_years if y)
    if any(years[k + 2] - years[k] <= 4 for k in range(len(years) - 2)):
        r += 0.3
        why.append("published 3+ works inside five years")
    script = [o for o in i.occupations if any(w in o.lower() for w in SCRIPT_WORDS)]
    if script:
        r += 0.2
        why.append(f"also works as {script[0]}")
    return r, "; ".join(why) or "No evidence of series or episodic work"


def _market(i):
    r, why = 0.0, []
    if i.country and (not i.target_countries or i.country in i.target_countries):
        r += 0.5
        why.append(f"{COUNTRIES[i.country][0] if i.country in COUNTRIES else i.country} matches the campaign")
    if i.languages and (not i.target_languages or set(i.languages) & set(i.target_languages)):
        r += 0.5
        why.append("writes in " + ", ".join(LANGUAGES[x][0] if x in LANGUAGES else x for x in i.languages[:3]))
    return r, "; ".join(why) or "Country and language unconfirmed or off target"


def _presence(i):
    parts = [("website", 0.4, i.website), ("Wikipedia article", 0.3, i.wikipedia), ("public social profile", 0.3, i.socials > 0)]
    got = [n for n, _, ok in parts if ok]
    return sum(w for _, w, ok in parts if ok), ", ".join(got) or "No public profile found"


def _completeness(i):
    checks = {"country": i.country, "language": i.languages, "genre": i.genres, "works": i.work_years,
              "description": i.description, "contact route": i.contact or i.website}
    missing = [k for k, v in checks.items() if not v]
    return 1 - len(missing) / len(checks), ("Missing " + ", ".join(missing)) if missing else "All key fields present"


def _unknown(i) -> dict[str, float]:
    """The share of each part that nobody could judge, because a fact is missing. Missing is not the same as bad."""
    n, dated = len(i.work_years), sum(bool(y) for y in i.work_years)
    return {
        "genre": 0 if i.genres else 1,
        "experience": 1 if not n else 0 if dated else 0.2,
        "serial": 1 if not n else 0.3 if dated < min(n, 3) else 0,
        "market": (0 if i.country else 0.5) + (0 if i.languages else 0.5),
        "presence": (0 if i.website else 0.4) + (0 if i.wikipedia else 0.3) + (0 if i.socials else 0.3),
        "completeness": 1 - _completeness(i)[0],
    }


FACTORS = {"genre": _genre, "experience": _experience, "serial": _serial, "market": _market,
           "presence": _presence, "completeness": _completeness}


def score(i: ScoreInput, weights=None, thresholds=None) -> dict:
    w, t = weights or DEFAULT_WEIGHTS, thresholds or DEFAULT_THRESHOLDS
    rows, gaps = [], _unknown(i)
    for key, fn in FACTORS.items():
        ratio, why = fn(i)
        points = round(min(ratio, 1) * w[key], 1)
        rows.append({"factor": key, "label": LABELS[key], "points": points, "max": w[key], "reason": why, "unknown": round(min(gaps[key] * w[key], w[key] - points), 1)})
    total = round(sum(r["points"] for r in rows), 1)
    if not (i.country and i.languages and i.genres):
        priority = "needs_verification"
    else:
        priority = "high" if total >= t["high"] else "medium" if total >= t["medium"] else "low"
    return {"total": total, "priority": priority, "breakdown": rows}
