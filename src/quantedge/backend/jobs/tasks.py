"""Celery entrypoints for durable background processing."""

from celery import Task

from quantedge.backend.jobs.celery_app import celery_app
from quantedge.backend.jobs.execution import execute_backtest


@celery_app.task(bind=True, name="quantedge.run_backtest")
def run_backtest_task(task: Task, run_identifier: str) -> None:
    delivery_info = task.request.delivery_info or {}
    execute_backtest(
        run_identifier,
        allow_recovery=bool(delivery_info.get("redelivered", False)),
    )
