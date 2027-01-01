"""Nobody should need the writer's language to follow a conversation."""
from app import seed
from app.llm import tasks as ai
from app.models import Conversation, OutreachDraft
from app.routers import outreach


def test_every_demo_reply_has_english():
    assert {r for rs in seed.REPLIES.values() for r in rs} == set(seed.ENGLISH)


def test_our_own_message_shows_the_english_it_was_approved_with():
    m = Conversation(direction="out", subject="Bonjour", body="Salut")
    d = OutreachDraft(language="fr", subject="Bonjour", body="Salut", english_subject="Hello", english_body="Hi", translation_stale=False)
    assert outreach.in_english(m, d) == ("Hello", "Hi")
    d.translation_stale = True  # edited since: the old English no longer says the same thing
    assert outreach.in_english(m, d) == (None, None)
    d.language = "en"
    assert outreach.in_english(m, d) == ("Bonjour", "Salut")


def test_without_a_model_nothing_is_invented():
    assert ai.classify_reply(None, "Non merci")[0].english == ""


def test_the_model_never_sees_a_genre_code(monkeypatch):
    seen = []
    monkeypatch.setattr(ai, "generate", lambda db, task, v, system, user, *a, **k: seen.append(user) or (None, "ai:test"))
    ai.outreach(None, {"name": "A", "genres": ["science_fiction", "young_adult"], "sender": "Team"}, "fr")
    assert "science fiction" in seen[0] and "science_fiction" not in seen[0] and "young_adult" not in seen[0]
