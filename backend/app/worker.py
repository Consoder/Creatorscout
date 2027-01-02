from celery import Celery
from celery.schedules import crontab

from .config import get_settings

celery_app = Celery("creatorscout", broker=get_settings().redis_url)
celery_app.conf.update(
    task_acks_late=True, task_ignore_result=True, timezone="UTC", broker_connection_retry_on_startup=True,
    beat_schedule={"daily": {"task": "app.worker.daily", "schedule": crontab(hour=6, minute=0)}, "sweep": {"task": "app.worker.sweep_jobs", "schedule": 30.0}},
)


@celery_app.task
def run_job(job_id: int):
    from .services.jobs import execute
    execute(job_id)


@celery_app.task
def sweep_jobs():
    from .services.jobs import sweep
    sweep()


@celery_app.task
def daily():
    from .db import SessionLocal
    from .services.jobs import enqueue
    from .workspace import sweep, teams
    with SessionLocal() as db:
        sweep(db)
        db.commit()
        everyone = teams(db)
    for org in everyone:
        with SessionLocal(info={"org": org}) as db:
            enqueue(db, "daily")
