"""Creator pipeline. The only module allowed to change Creator.stage."""
from sqlalchemy.orm import Session

from .models import Creator, PipelineEvent

STAGES = ["discovered", "researching", "qualified", "approved", "contacted", "replied", "interested",
          "meeting", "onboarding", "onboarded", "active", "rejected"]
ORDER = {s: n for n, s in enumerate(STAGES)}
TRANSITIONS = {
    "discovered": {"researching", "rejected"},
    "researching": {"qualified", "rejected"},
    "qualified": {"approved", "researching", "rejected"},
    "approved": {"contacted", "qualified", "rejected"},
    "contacted": {"replied", "rejected"},
    "replied": {"interested", "meeting", "rejected"},
    "interested": {"meeting", "onboarding", "rejected"},
    "meeting": {"interested", "onboarding", "rejected"},
    "onboarding": {"onboarded", "rejected"},
    "onboarded": {"active", "rejected"},
    "active": {"onboarded", "rejected"},
    "rejected": {"researching"},
}
# Reached only as a consequence of a recorded event, never by dragging a card.
SYSTEM_ONLY = {"approved", "contacted", "replied"}


class TransitionError(ValueError):
    pass


def allowed_manual(creator: Creator) -> list[str]:
    if creator.suppressed:
        return []
    return [s for s in STAGES if s in TRANSITIONS[creator.stage] and s not in SYSTEM_ONLY]


def record_discovery(db: Session, creator: Creator, actor_id=None):
    db.add(PipelineEvent(creator_id=creator.id, from_stage=None, to_stage="discovered", actor_id=actor_id))


def move(db: Session, creator: Creator, to: str, *, actor_id=None, reason=None, system=False, simulated=False, at=None) -> PipelineEvent:
    if to not in ORDER:
        raise TransitionError(f"Unknown stage '{to}'")
    if to not in TRANSITIONS[creator.stage]:
        raise TransitionError(f"A creator cannot move from {creator.stage} to {to}")
    if to in SYSTEM_ONLY and not system:
        raise TransitionError(f"'{to}' is set automatically when the matching event is recorded")
    if creator.suppressed and to != "rejected":
        raise TransitionError("This creator opted out. They cannot re-enter the pipeline")
    ev = PipelineEvent(creator_id=creator.id, from_stage=creator.stage, to_stage=to, reason=reason, actor_id=actor_id, simulated=simulated)
    if at:
        ev.created_at = at
    db.add(ev)
    creator.stage = to
    return ev
