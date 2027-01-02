"""The public demo must never show a real person as contacted, replying or joining."""
import pytest
from sqlalchemy import select

from app import models as m
from app import seed
from app.db import SessionLocal
from app.llm.tasks import classify_community


def test_only_fictional_authors_carry_outreach(db, monkeypatch, capsys):
    monkeypatch.setenv("DEMO_PASSWORD", "a-test-password")
    seed.main(per_campaign=15)
    assert "simulated messages" in capsys.readouterr().out
    with SessionLocal(info=db.info) as s:
        fictional = set(s.scalars(select(m.Creator.id).where(m.Creator.first_source == "demo")))
        for table in (m.Conversation, m.OutreachEvent, m.CommunityMembership):
            rows = list(s.scalars(select(table)))
            assert rows and {r.creator_id for r in rows} <= fictional
        assert all(c.simulated for c in s.scalars(select(m.Conversation)))
        reached = s.scalars(select(m.Creator).where(m.Creator.stage.not_in(["discovered", "researching", "qualified"])))
        assert all(c.id in fictional for c in reached)
        assert all("fictional" in (c.description or "").lower() for c in s.scalars(select(m.Creator).where(m.Creator.id.in_(fictional))))


@pytest.mark.parametrize("text,category,needs", [
    ("How do I upload a corrected version of an episode?", "platform_question", True),
    ("Just finished recording chapter one today. Very happy with how it came out!", "showcase", False),
    ("Just finished chapter three and I am stuck on the next one", "writing_support", True),
    ("When is the next payment date for episode bonuses?", "payment_question", True),
    ("How do I write a better cliffhanger?", "writing_support", True),
    ("It would be great to have a weekly feedback thread.", "feedback", False),
])
def test_community_rules(db, text, category, needs):
    out, _ = classify_community(db, text, [], use_ai=False)
    assert (out.category, out.needs_response) == (category, needs)
