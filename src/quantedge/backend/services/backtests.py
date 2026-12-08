"""Backtest job submission, status access, and result retrieval."""

import logging
from datetime import date
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from quantedge.backend.errors import BackendError
from quantedge.backend.models import BacktestRun, User
from quantedge.backend.repositories import BacktestRepository, StrategyRepository
from quantedge.backend.schemas import BacktestCreate
from quantedge.data.symbols import normalize_symbol

logger = logging.getLogger(__name__)


class BacktestService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.runs = BacktestRepository(session)
        self.strategies = StrategyRepository(session)

    def submit(self, user: User, request: BacktestCreate, enqueue):
        version = self.strategies.get_version_owned(
            request.strategy_version_id, user.id
        )
        if version is None:
            raise BackendError(404, "strategy_version_not_found", "Strategy version not found.")
        try:
            symbols = [normalize_symbol(symbol) for symbol in request.symbols]
        except ValueError as exc:
            raise BackendError(422, "invalid_symbol", "One or more symbols are not supported.") from exc
        if len(set(symbols)) != len(symbols):
            raise BackendError(
                422,
                "duplicate_symbols",
                "Symbols must be unique after normalization.",
            )

        run = BacktestRun(
            id=uuid4(),
            owner_id=user.id,
            strategy_version_id=version.id,
            symbols=symbols,
            start_date=request.start_date,
            end_date=request.end_date,
            initial_capital=request.initial_capital,
            config=request.config_payload(),
            status="queued",
        )
        self.runs.create(run)
        self.session.commit()
        try:
            async_result = enqueue(str(run.id))
            run.job_id = str(getattr(async_result, "id", async_result))
            self.session.commit()
        except Exception as exc:
            self.session.rollback()
            failed = self.session.get(BacktestRun, run.id)
            if failed is not None:
                failed.status = "failed"
                failed.error_message = "Background job could not be submitted."
                self.session.commit()
            logger.exception("Could not enqueue backtest run %s.", run.id)
            raise BackendError(
                503, "job_submission_failed", "The backtest job could not be queued."
            ) from exc
        self.session.refresh(run)
        return run

    def get(self, run_id: UUID, user: User):
        run = self.runs.get_owned(run_id, user.id)
        if run is None:
            raise BackendError(404, "backtest_not_found", "Backtest run not found.")
        return run

    def results(self, run_id: UUID, user: User) -> dict:
        run = self.get(run_id, user)
        if run.status in ("queued", "running"):
            raise BackendError(409, "backtest_not_complete", "Backtest results are not ready.")
        if run.status == "failed":
            raise BackendError(409, "backtest_failed", "This backtest did not complete successfully.")
        if run.results is None:
            logger.error("Completed backtest %s has no result row.", run.id)
            raise BackendError(500, "result_missing", "Completed backtest results are unavailable.")
        return run.results.payload


def build_backtest_config(config: dict, start_date: date, end_date: date):
    from quantedge.backtesting.models import BacktestConfig

    return BacktestConfig(
        start_date=start_date,
        end_date=end_date,
        **config,
    )
