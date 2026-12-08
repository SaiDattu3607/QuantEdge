"""Celery application configured for JSON-only Redis-backed job transport."""

from celery import Celery

from quantedge.backend.settings import Settings

settings = Settings.from_environment()
celery_app = Celery(
    "quantedge",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["quantedge.backend.jobs.tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=settings.backtest_timeout_seconds,
    task_time_limit=settings.backtest_timeout_seconds + 30,
    result_expires=3600,
    visibility_timeout=settings.backtest_timeout_seconds + 60,
    broker_transport_options={
        "visibility_timeout": settings.backtest_timeout_seconds + 60
    },
    result_backend_transport_options={
        "visibility_timeout": settings.backtest_timeout_seconds + 60
    },
)
