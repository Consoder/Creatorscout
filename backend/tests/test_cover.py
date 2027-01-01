from app.discovery.openlibrary import pick_cover


def doc(**k):
    return {"title": "Novel", "cover_i": 7, "author_key": ["A"], "first_publish_year": 2010, "subject": ["Fantasy fiction"], **k}


def test_cover_skips_namesakes_contributors_and_missing_art():
    wrong = [doc(title="A Digest of the Laws", subject=["Law"]), doc(title="Old", first_publish_year=1783), doc(title="Anthology", author_key=["B", "A"]), doc(cover_i=None), doc(cover_i=-1)]
    assert pick_cover(wrong, "A") is None
    assert pick_cover([*wrong, doc()], "A") == {"id": 7, "title": "Novel"}
