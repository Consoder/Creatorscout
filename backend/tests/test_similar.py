"""The fast name search must find exactly what comparing every pair finds."""
import random

from app.similar import FUZZY, alike, pieces, probes

LETTERS = "abcdeilmnorst "


def change(rnd, name, times):
    for _ in range(times):
        at = rnd.randrange(len(name) + 1)
        name = name[:at] + rnd.choice(LETTERS) + name[at:] if rnd.random() < 0.5 else name[:at] + name[at + 1:]
    return name or "a"


def found(a, b):
    return bool(set(probes(a)) & set(pieces(b)))


def test_no_match_is_ever_missed():
    rnd, matches = random.Random(1), 0
    for _ in range(40_000):
        a = "".join(rnd.choice(LETTERS) for _ in range(rnd.randint(1, 45)))
        b = change(rnd, a, rnd.randint(0, 7))
        if alike(a, b) >= FUZZY:
            matches += 1
            assert found(a, b) and found(b, a), (a, b)
    assert matches > 10_000


def test_most_strangers_are_never_compared():
    rnd = random.Random(2)
    syllables = [c + v for c in "bdfgklmnprstvwz" for v in "aeiou"]
    names = ["".join(rnd.choice(syllables) for _ in range(rnd.randint(3, 5))) + " " + "".join(rnd.choice(syllables) for _ in range(rnd.randint(2, 4))) for _ in range(2000)]
    index = {}
    for i, n in enumerate(names):
        for p in pieces(n):
            index.setdefault(p, set()).add(i)
    compared = sum(len(set().union(*(index.get(p, set()) for p in probes(n)))) for n in names[:300])
    assert compared < 0.02 * 300 * len(names)


def test_empty_and_tiny_names_are_safe():
    assert pieces("") == probes("") == [] and found("a", "a") and not found("a", "b")
