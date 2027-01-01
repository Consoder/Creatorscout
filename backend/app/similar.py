"""Finding names that are nearly the same without comparing every pair (the Pass-Join idea).

Two names match when rapidfuzz gives them 92 or more:  100 * (1 - d / (len a + len b)) >= 92, where d counts the letters
to add or remove. So for two known lengths there is a largest allowed d; call it k. Cut one name into k + 1 pieces. Each
of the k changes can spoil at most one piece, so at least one piece must appear whole in the other name. That is the
pigeonhole principle, and it means the search can never miss a true match.

The piece cannot have moved far either. If it moved by s places, and the names differ in length by d, then the letters
before it cost at least |s| changes and the letters after it at least |d - s|. Together that is at most k. And some
unspoiled piece has no more changes before it than pieces before it, and no more after it than pieces after it.

Each name stores its pieces in an indexed column. A new name asks the index for the few pieces a match would have to
contain, and only the names that come back are compared letter by letter.
"""
from rapidfuzz import fuzz

FUZZY = 92
SLACK = 100 - FUZZY  # percent of both lengths together that may differ


def most(a: int, b: int) -> int:
    """The largest number of changes allowed between names of these lengths."""
    return SLACK * (a + b) // 100


def lengths(n: int) -> range:
    """The lengths a match for a name of n letters can have."""
    return range(-(-n * (100 - SLACK) // (100 + SLACK)), n * (100 + SLACK) // (100 - SLACK) + 1)


def cuts(n: int) -> list[tuple[int, int]]:
    """Where a name of n letters is cut: enough pieces for the longest name it could match. (start, size) of each."""
    parts = most(n, lengths(n)[-1]) + 1
    small, extra, out, at = n // parts, n % parts, [], 0
    for i in range(parts):
        size = small + (i >= parts - extra)
        out.append((at, size))
        at += size
    return out


def pieces(name: str) -> list[str]:
    """What is stored with a name."""
    return [f"{len(name)}:{i}:{name[at:at + size]}" for i, (at, size) in enumerate(cuts(len(name)))] if name else []


def probes(name: str) -> list[str]:
    """What to look for: every piece that some match of this name would have to share with it."""
    n, out = len(name), set()
    for length in lengths(n) if n else ():
        k = most(n, length)
        if abs(n - length) > k:
            continue
        cut, d = cuts(length), n - length
        for i, (at, size) in enumerate(cut):
            after = len(cut) - 1 - i
            for s in range(max(-i, d - after, -at), min(i, d + after, n - size - at) + 1):
                if abs(s) + abs(d - s) <= k:
                    out.add(f"{length}:{i}:{name[at + s:at + s + size]}")
    return sorted(out)


def alike(a: str, b: str) -> float:
    return fuzz.ratio(a, b)
