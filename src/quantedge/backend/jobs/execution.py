"""Long-running backtest job orchestration and result persistence."""

from datetime import date
import logging
import math
from typing import Any
from uuid import UUID

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session, sessionmaker

from quantedge.backend.database import (
    create_database_engine,
    create_session_factory,
)
from quantedge.backend.models import (
    BacktestResult as StoredBacktestResult,
    BacktestRun,
    ExperimentMetadata,
    StrategyVersion,
)
from quantedge.backend.services.backtests import build_backtest_config
from quantedge.backend.settings import Settings
from quantedge.backtesting import BacktestEngine, builtin_strategy
from quantedge.data import get_multiple_stocks

logger = logging.getLogger(__name__)


def execute_backtest(
    run_identifier: str,
    *,
    session_factory: sessionmaker[Session] | None = None,
    settings: Settings | None = None,
    allow_recovery: bool = False,
) -> None:
    """Run one persisted request; failures are stored without exposing traces."""
    settings = settings or Settings.from_environment()
    owned_engine = None
    if session_factory is None:
        owned_engine = create_database_engine(settings.database_url)
        session_factory = create_session_factory(owned_engine)
    try:
        run_id = UUID(run_identifier)
    except ValueError:
        logger.error("Backtest task received an invalid run id.")
        return

    try:
        run_data = _mark_running(
            run_id, session_factory, allow_recovery=allow_recovery
        )
        if run_data is None:
            return
        data = get_multiple_stocks(
            run_data["symbols"], run_data["start_date"], run_data["end_date"]
        )
        config = build_backtest_config(
            run_data["config"], run_data["start_date"], run_data["end_date"]
        )
        spec = builtin_strategy(
            run_data["identifier"], run_data["parameters"]
        )
        result = BacktestEngine().run(
            data,
            spec,
            config,
            dataset_id="phase1-local-parquet",
        )
        payload = _result_payload(result)
        _store_success(run_id, payload, result.metadata, session_factory)
    except Exception:
        logger.exception("Backtest run %s failed.", run_identifier)
        _store_failure(run_id, session_factory)
    finally:
        if owned_engine is not None:
            owned_engine.dispose()


def _mark_running(
    run_id: UUID,
    session_factory: sessionmaker[Session],
    *,
    allow_recovery: bool = False,
) -> dict[str, Any] | None:
    with session_factory() as session:
        run = session.get(BacktestRun, run_id)
        if run is None:
            logger.error("Backtest run %s does not exist.", run_id)
            return None
        if run.status != "queued" and not (
            allow_recovery and run.status == "running"
        ):
            return None
        version = session.get(StrategyVersion, run.strategy_version_id)
        if version is None:
            run.status = "failed"
            run.error_message = "Strategy version is no longer available."
            session.commit()
            return None
        run.status = "running"
        run.error_message = None
        snapshot = {
            "symbols": list(run.symbols),
            "start_date": run.start_date,
            "end_date": run.end_date,
            "initial_capital": run.initial_capital,
            "config": dict(run.config),
            "identifier": version.identifier,
            "parameters": dict(version.parameters),
        }
        session.commit()
        return snapshot


def _store_success(
    run_id: UUID,
    payload: dict[str, Any],
    experiment: dict[str, Any],
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        run = session.get(BacktestRun, run_id)
        if run is None:
            raise RuntimeError("Backtest run disappeared before result persistence.")
        session.merge(StoredBacktestResult(run_id=run_id, payload=payload))
        existing = session.query(ExperimentMetadata).filter_by(run_id=run_id).one_or_none()
        if existing is None:
            session.add(ExperimentMetadata(run_id=run_id, metadata_json=_json_safe(experiment)))
        else:
            existing.metadata_json = _json_safe(experiment)
        run.status = "completed"
        run.error_message = None
        session.commit()


def _store_failure(
    run_id: UUID, session_factory: sessionmaker[Session]
) -> None:
    try:
        with session_factory() as session:
            run = session.get(BacktestRun, run_id)
            if run is not None and run.status != "completed":
                run.status = "failed"
                run.error_message = "Backtest execution failed; consult service logs."
                session.commit()
    except Exception:
        logger.exception("Could not persist failure state for backtest %s.", run_id)


def _result_payload(result) -> dict[str, Any]:
    portfolio_history = result.portfolio_history.reset_index()
    return {
        "orders": _frame_records(result.orders),
        "fills": _frame_records(result.fills),
        "trades": _frame_records(result.trades),
        "portfolio_history": _frame_records(portfolio_history),
        "equity_curve": _series_records(result.equity_curve),
        "benchmark_equity_curve": _series_records(
            result.benchmark_equity_curve
        ),
        "metrics": _json_safe(result.metrics),
        "benchmark_metrics": _json_safe(result.benchmark_metrics),
        "metadata": _json_safe(result.metadata),
        "event_log": _json_safe(result.event_log),
    }


def _frame_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return [_json_safe(row) for row in frame.to_dict(orient="records")]


def _series_records(series: pd.Series | None) -> list[dict[str, Any]] | None:
    if series is None:
        return None
    return [
        {"date": _json_safe(index), "value": _json_safe(value)}
        for index, value in series.items()
    ]


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (pd.Timestamp, date)):
        return value.isoformat()
    if isinstance(value, np.generic):
        return _json_safe(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is pd.NaT or value is pd.NA:
        return None
    return value
