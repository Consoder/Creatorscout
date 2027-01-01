from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..models import Notification, Task, User, now


def notify(db: Session, kind: str, title: str, link: str | None = None, key: str | None = None):
    if key and db.scalar(select(Notification.id).where(Notification.dedupe_key == key)):
        return
    db.add(Notification(kind=kind, title=title[:300], link=link, dedupe_key=key))
    db.flush()


def least_busy(db: Session) -> int | None:
    load = select(func.count(Task.id)).where(Task.assignee_id == User.id, Task.status == "open").correlate(User).scalar_subquery()
    return db.scalar(select(User.id).where(User.active, User.role.in_(["member", "manager"])).order_by(load, User.id).limit(1))


def add_task(db: Session, kind: str, title: str, creator_id=None, *, message_id=None, due_days: int = 3, auto=True, assignee_id=None) -> Task:
    """One open automatic task of each kind per creator or message."""
    if auto:
        q = select(Task).where(Task.kind == kind, Task.status == "open", Task.creator_id == creator_id, Task.message_id == message_id)
        old = db.scalar(q.limit(1))
        if old:
            return old
    t = Task(kind=kind, title=title[:300], creator_id=creator_id, message_id=message_id, auto=auto, due_at=now() + timedelta(days=due_days),
             assignee_id=assignee_id or (least_busy(db) if auto else None))
    db.add(t)
    db.flush()
    return t


def close_tasks(db: Session, *, creator_id=None, message_id=None, kind: str | None = None):
    q = update(Task).where(Task.status == "open")
    if creator_id is not None:
        q = q.where(Task.creator_id == creator_id)
    if message_id is not None:
        q = q.where(Task.message_id == message_id)
    if kind:
        q = q.where(Task.kind == kind)
    db.execute(q.values(status="done", completed_at=now()))
