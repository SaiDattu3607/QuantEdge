"""Worker-isolated backtest orchestration and reproducibility metadata."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
import hashlib
import importlib
import json
import math
import multiprocessing
from multiprocessing.connection import Connection
from typing import Any

import numpy as np
import pandas as pd

from quantedge.backtesting.data import HistoricalDataHandler
from quantedge.backtesting.events import (
    EventEngine,
    FillEvent,
    MarketDataEvent,
    SignalEvent,
)
from quantedge.backtesting.execution import ExecutionSimulator
from quantedge.backtesting.models import (
    BacktestConfig,
    BacktestResult,
    StrategySpec,
)
from quantedge.backtesting.orders import OrderManager
from quantedge.backtesting.performance import PerformanceAnalyzer
from quantedge.backtesting.portfolio import PortfolioManager
from quantedge.backtesting.runner import StrategyRunner


class BacktestExecutionError(RuntimeError):
    """Raised when an isolated strategy worker fails or times out."""


class BacktestEngine:
    """Run a daily-bar simulation in a spawned subprocess.

    The main process accepts only an import path and JSON parameters; it never
    imports, instantiates, pickles, or calls the strategy implementation.
    """

    def run(
        self,
        data: pd.DataFrame,
        strategy: StrategySpec,
        config: BacktestConfig | None = None,
        *,
        dataset_id: str = "in-memory-dataset",
        dataset_version: str | None = None,
        benchmark_prices: pd.Series | None = None,
    ) -> BacktestResult:
        """Execute a strategy in a separate worker and return complete results."""
        if type(strategy) is not StrategySpec:
            raise TypeError(
                "strategy must be a StrategySpec import reference, not a strategy object."
            )
        if config is None:
            config = BacktestConfig()
        if type(config) is not BacktestConfig:
            raise TypeError("config must be a BacktestConfig.")
        if type(data) is not pd.DataFrame:
            raise TypeError("data must be a pandas DataFrame.")
        if not isinstance(dataset_id, str) or not dataset_id:
            raise ValueError("dataset_id must be a non-empty string.")

        records = _serialize_market_data(data)
        fingerprint = _fingerprint(records)
        version = dataset_version or fingerprint
        benchmark_records = _serialize_benchmark(benchmark_prices)
        request = {
            "data": records,
            "benchmark": benchmark_records,
            "strategy": {
                "identifier": strategy.identifier,
                "version": strategy.version,
                "module": strategy.module,
                "class_name": strategy.class_name,
                "parameters": json.loads(
                    json.dumps(strategy.parameters, allow_nan=False)
                ),
            },
            "config": _config_payload(config),
            "dataset_id": dataset_id,
            "dataset_version": version,
            "dataset_fingerprint": fingerprint,
        }
        payload = json.dumps(request, allow_nan=False, separators=(",", ":")).encode(
            "utf-8"
        )

        context = multiprocessing.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_worker_entry, args=(sender, payload))
        process.start()
        sender.close()
        response_received = False
        try:
            if not receiver.poll(config.worker_timeout_seconds):
                process.terminate()
                process.join()
                raise BacktestExecutionError(
                    "Strategy worker exceeded worker_timeout_seconds."
                )
            response = json.loads(receiver.recv_bytes().decode("utf-8"))
            response_received = True
        finally:
            receiver.close()
            if process.is_alive():
                process.join(timeout=1)
                if process.is_alive():
                    process.terminate()
                    process.join()
        # A complete result is sent before shutdown; cleanup cannot invalidate it.
        if process.exitcode not in (0, None) and not response_received:
            raise BacktestExecutionError(
                f"Strategy worker exited with code {process.exitcode}."
            )
        if response["status"] != "ok":
            raise BacktestExecutionError(
                f"{response['error_type']}: {response['message']}\n"
                f"{response['traceback']}"
            )
        return _result_from_payload(response["result"])


def _worker_entry(connection: Connection, request_bytes: bytes) -> None:
    """Worker entry point: only the child imports and invokes strategy code."""
    try:
        request = json.loads(request_bytes.decode("utf-8"))
        response = {"status": "ok", "result": _execute_request(request)}
    except Exception as exc:
        import traceback

        response = {
            "status": "error",
            "error_type": type(exc).__name__,
            "message": str(exc),
            "traceback": traceback.format_exc(),
        }
    try:
        connection.send_bytes(
            json.dumps(_json_safe(response), allow_nan=False).encode("utf-8")
        )
    finally:
        connection.close()


def _execute_request(request: dict[str, Any]) -> dict[str, Any]:
    records = request["data"]
    columns = [
        "date",
        "symbol",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "adjusted_close",
    ]
    frame = pd.DataFrame(
        [
            [
                pd.Timestamp(record[0]),
                record[1],
                *record[2:],
            ]
            for record in records
        ],
        columns=columns,
    )
    benchmark_records = request["benchmark"]
    benchmark = (
        pd.Series(
            [record[1] for record in benchmark_records],
            index=pd.to_datetime([record[0] for record in benchmark_records]),
            name="benchmark",
            dtype=float,
        )
        if benchmark_records is not None
        else None
    )
    spec = request["strategy"]
    strategy_module = importlib.import_module(spec["module"])
    strategy_class = getattr(strategy_module, spec["class_name"])
    strategy = strategy_class()
    config = _config_from_payload(request["config"])
    result = _run_in_worker(
        frame,
        strategy,
        spec["parameters"],
        config,
        request,
        benchmark,
    )
    return _result_to_payload(result)


def _run_in_worker(
    frame: pd.DataFrame,
    strategy: Any,
    parameters: dict[str, Any],
    config: BacktestConfig,
    request: dict[str, Any],
    benchmark_prices: pd.Series | None,
) -> BacktestResult:
    handler = HistoricalDataHandler(
        frame, start_date=config.start_date, end_date=config.end_date
    )
    event_engine = EventEngine()
    portfolio = PortfolioManager(config.initial_capital, event_engine)
    execution = ExecutionSimulator(config)
    orders = OrderManager(config, portfolio, execution, event_engine)
    strategy_runner = StrategyRunner(
        strategy, parameters, handler, portfolio, config
    )

    def on_fill(fill: FillEvent) -> None:
        portfolio.on_fill(fill, event_engine)

    def on_signal(signal: SignalEvent) -> None:
        orders.on_signal(signal, handler.current_bars)

    def on_market(event: MarketDataEvent) -> None:
        handler.advance(event)
        portfolio.mark(
            event.timestamp,
            event.bars,
            event_engine,
            phase="open",
            price_field="open",
        )
        orders.execute_open_orders(event.timestamp, event.bars)
        portfolio.mark(
            event.timestamp,
            event.bars,
            event_engine,
            phase="close",
            price_field="close",
        )
        for signal in strategy_runner.on_data(event):
            event_engine.dispatch(signal)

    event_engine.register(FillEvent, on_fill)
    event_engine.register(SignalEvent, on_signal)
    event_engine.register(MarketDataEvent, on_market)

    strategy_runner.initialize(handler.sessions[0])
    for event in handler.events():
        event_engine.dispatch(event)
    orders.expire_open_orders(handler.sessions[-1])

    portfolio_history = pd.DataFrame(portfolio.history)
    if portfolio_history.empty:
        raise ValueError("Simulation produced no portfolio valuations.")
    portfolio_history = portfolio_history.set_index("date").sort_index()
    equity_curve = portfolio_history["total_value"].rename("equity")
    trades = pd.DataFrame(portfolio.positions.closed_trades)
    analyzer = PerformanceAnalyzer(
        initial_capital=config.initial_capital,
        periods_per_year=config.periods_per_year,
        risk_free_rate=config.risk_free_rate,
    )
    metrics = analyzer.analyze(equity_curve, trades)
    benchmark_curve = None
    benchmark_metrics = None
    if benchmark_prices is not None:
        benchmark_curve = analyzer.benchmark_curve(
            benchmark_prices, equity_curve.index
        )
        benchmark_metrics = analyzer.analyze(
            benchmark_curve,
            pd.DataFrame(columns=["realized_pnl"]),
        )

    metadata = {
        "strategy": {
            "identifier": request["strategy"]["identifier"],
            "version": request["strategy"]["version"],
            "parameters": request["strategy"]["parameters"],
        },
        "dataset": {
            "identifier": request["dataset_id"],
            "version": request["dataset_version"],
            "fingerprint": request["dataset_fingerprint"],
        },
        "date_range": {
            "start": handler.sessions[0].date().isoformat(),
            "end": handler.sessions[-1].date().isoformat(),
        },
        "initial_capital": config.initial_capital,
        "performance_assumptions": {
            "periods_per_year": config.periods_per_year,
            "risk_free_rate_annual": config.risk_free_rate,
        },
        "transaction_cost_assumptions": {
            "brokerage_rate": config.brokerage_rate,
            "transaction_cost_rate": config.transaction_cost_rate,
            "slippage_rate": config.slippage_rate,
        },
        "execution_assumptions": {
            "frequency": "daily",
            "signal_timing": "after session close",
            "market_fill": "next represented session open plus adverse slippage",
            "limit_fill": "next represented session only when its range touches limit",
            "max_participation_rate": config.max_participation_rate,
            "trading_calendar": "dates represented in the supplied dataset",
            "short_selling": config.allow_short,
            "max_position_fraction": config.max_position_fraction,
            "max_gross_leverage": config.max_gross_leverage,
            "unfilled_orders": "expire at end of simulation",
        },
        "results": metrics,
        "benchmark_results": benchmark_metrics,
    }
    event_log = [_event_record(event) for event in event_engine.events]
    return BacktestResult(
        orders=pd.DataFrame(
            [_event_record(event) for event in orders.order_history]
        ),
        fills=pd.DataFrame(
            [_event_record(event) for event in event_engine.events if isinstance(event, FillEvent)]
        ),
        trades=trades,
        portfolio_history=portfolio_history,
        equity_curve=equity_curve,
        benchmark_equity_curve=benchmark_curve,
        metrics=metrics,
        benchmark_metrics=benchmark_metrics,
        metadata=metadata,
        event_log=event_log,
    )


def _serialize_market_data(data: pd.DataFrame) -> list[list[Any]]:
    required = ("date", "symbol", "open", "high", "low", "close", "volume")
    missing = [column for column in required if column not in data]
    if missing:
        raise ValueError(f"Data is missing columns: {', '.join(missing)}")
    adjusted_field = (
        "adjusted_close"
        if "adjusted_close" in data
        else "adj_close"
        if "adj_close" in data
        else "close"
    )
    dates = pd.to_datetime(data["date"], errors="coerce")
    if dates.isna().any():
        raise ValueError("Data contains invalid dates.")
    if dates.dt.tz is not None:
        dates = dates.dt.tz_localize(None)
    dates = dates.dt.normalize()
    if data["symbol"].isna().any():
        raise ValueError("Data contains missing symbols.")
    symbols = data["symbol"].astype(str)
    numeric_columns = ("open", "high", "low", "close", "volume", adjusted_field)
    numeric = {
        column: pd.to_numeric(data[column], errors="coerce").to_numpy(dtype=float)
        for column in numeric_columns
    }
    if any(not np.isfinite(values).all() for values in numeric.values()):
        raise ValueError("OHLCV data must contain only finite numeric values.")
    if (numeric["volume"] < 0).any() or (numeric["volume"] % 1 != 0).any():
        raise ValueError("Volume must be non-negative whole-number shares.")
    if symbols.str.len().eq(0).any():
        raise ValueError("Data contains empty symbols.")
    records: list[list[Any]] = []
    for index in range(len(data)):
        records.append(
            [
                dates.iloc[index].isoformat(),
                symbols.iloc[index],
                float(numeric["open"][index]),
                float(numeric["high"][index]),
                float(numeric["low"][index]),
                float(numeric["close"][index]),
                int(numeric["volume"][index]),
                float(numeric[adjusted_field][index]),
            ]
        )
    records.sort(key=lambda row: (row[0], row[1]))
    return records


def _serialize_benchmark(
    benchmark: pd.Series | None,
) -> list[list[Any]] | None:
    if benchmark is None:
        return None
    if type(benchmark) is not pd.Series:
        raise TypeError("benchmark_prices must be a pandas Series.")
    dates = pd.to_datetime(benchmark.index, errors="coerce")
    values = pd.to_numeric(benchmark, errors="coerce").to_numpy(dtype=float)
    if dates.isna().any() or not np.isfinite(values).all() or (values <= 0).any():
        raise ValueError("Benchmark data must have valid dates and positive finite prices.")
    if not dates.is_unique or not dates.is_monotonic_increasing:
        raise ValueError("Benchmark index must be sorted and unique.")
    if dates.tz is not None:
        dates = dates.tz_localize(None)
    return [
        [pd.Timestamp(timestamp).normalize().isoformat(), float(value)]
        for timestamp, value in zip(dates, values, strict=True)
    ]


def _fingerprint(records: list[list[Any]]) -> str:
    serialized = json.dumps(records, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _config_payload(config: BacktestConfig) -> dict[str, Any]:
    result = asdict(config)
    for name in ("start_date", "end_date"):
        if result[name] is not None:
            result[name] = result[name].isoformat()
    return result


def _config_from_payload(payload: dict[str, Any]) -> BacktestConfig:
    values = dict(payload)
    for name in ("start_date", "end_date"):
        if values[name] is not None:
            values[name] = date.fromisoformat(values[name])
    return BacktestConfig(**values)


def _event_record(event: Any) -> dict[str, Any]:
    if isinstance(event, MarketDataEvent):
        return {
            "event_type": "market_data",
            "timestamp": event.timestamp,
            "symbols": sorted(event.bars),
        }
    record = asdict(event)
    record["event_type"] = type(event).__name__
    return record


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (pd.Timestamp, date)):
        return value.isoformat()
    if hasattr(value, "value") and isinstance(value.value, str):
        return value.value
    if isinstance(value, np.generic):
        return _json_safe(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _frame_payload(frame: pd.DataFrame) -> dict[str, Any]:
    return {
        "columns": list(frame.columns),
        "records": [_json_safe(record) for record in frame.to_dict(orient="records")],
    }


def _series_payload(series: pd.Series | None) -> dict[str, Any] | None:
    if series is None:
        return None
    return {
        "name": series.name,
        "records": [
            [pd.Timestamp(index).isoformat(), _json_safe(value)]
            for index, value in series.items()
        ],
    }


def _result_to_payload(result: BacktestResult) -> dict[str, Any]:
    return {
        "orders": _frame_payload(result.orders),
        "fills": _frame_payload(result.fills),
        "trades": _frame_payload(result.trades),
        "portfolio_history": _frame_payload(result.portfolio_history.reset_index()),
        "equity_curve": _series_payload(result.equity_curve),
        "benchmark_equity_curve": _series_payload(
            result.benchmark_equity_curve
        ),
        "metrics": _json_safe(result.metrics),
        "benchmark_metrics": _json_safe(result.benchmark_metrics),
        "metadata": _json_safe(result.metadata),
        "event_log": _json_safe(result.event_log),
    }


def _result_from_payload(payload: dict[str, Any]) -> BacktestResult:
    def dataframe(name: str, *, date_columns: tuple[str, ...] = ()) -> pd.DataFrame:
        item = payload[name]
        frame = pd.DataFrame(item["records"], columns=item["columns"])
        for column in date_columns:
            if column in frame:
                frame[column] = pd.to_datetime(frame[column])
        return frame

    def series(name: str) -> pd.Series | None:
        item = payload[name]
        if item is None:
            return None
        values = [record[1] for record in item["records"]]
        index = pd.to_datetime([record[0] for record in item["records"]])
        return pd.Series(values, index=index, name=item["name"], dtype=float)

    portfolio = dataframe("portfolio_history", date_columns=("date",)).set_index(
        "date"
    )
    return BacktestResult(
        orders=dataframe("orders", date_columns=("timestamp",)),
        fills=dataframe("fills", date_columns=("timestamp",)),
        trades=dataframe(
            "trades", date_columns=("opened_at", "closed_at")
        ),
        portfolio_history=portfolio,
        equity_curve=series("equity_curve"),
        benchmark_equity_curve=series("benchmark_equity_curve"),
        metrics=payload["metrics"],
        benchmark_metrics=payload["benchmark_metrics"],
        metadata=payload["metadata"],
        event_log=payload["event_log"],
    )
