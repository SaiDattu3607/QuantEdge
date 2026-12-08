"""Celery entrypoints for durable background processing."""

from quantedge.backend.jobs.celery_app import celery_app
from quantedge.backend.jobs.execution import execute_backtest


@celery_app.task(name="quantedge.run_backtest")
def run_backtest_task(run_identifier: str) -> None:
    execute_backtest(run_identifier)
