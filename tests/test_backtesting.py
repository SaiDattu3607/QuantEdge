from __future__ import annotations

from datetime import date
import os

import numpy as np
import pandas as pd
import pytest

from quantedge.backtesting import (
    BacktestConfig,
    BacktestEngine,
    BacktestExecutionError,
    EventEngine,
    ExecutionSimulator,
    FillEvent,
    HistoricalDataHandler,
    MarketBar,
    MarketDataEvent,
    MeanReversionStrategy,
    MomentumStrategy,
    OrderManager,
    OrderStatus,
    OrderType,
    PerformanceAnalyzer,
    PortfolioManager,
    Side,
    SMACrossoverStrategy,
    SignalEvent,
    StrategyContext,
    StrategySpec,
    cointegration_pair_analysis,
)
from quantedge.backtesting.execution import PendingOrder


def make_data(
    dates: list[str] | None = None,
    *,
    opens: list[float] | None = None,
    closes: list[float] | None = None,
    volumes: list[int] | None = None,
    symbol: str = "TEST",
) -> pd.DataFrame:
    dates = dates or ["2024-01-02", "2024-01-03", "2024-01-04"]
    closes = closes or [10.0] * len(dates)
    opens = opens or closes.copy()
    volumes = volumes or [1000] * len(dates)
    return pd.DataFrame(
        {
            "date": dates,
            "symbol": symbol,
            "open": opens,
            "high": [max(o, c) + 1 for o, c in zip(opens, closes)],
            "low": [max(min(o, c) - 1, 0.01) for o, c in zip(opens, closes)],
            "close": closes,
            "volume": volumes,
        }
    )


def make_config(**kwargs) -> BacktestConfig:
    values = {"start_date": date(2024, 1, 2), "end_date": date(2024, 1, 4)}
    values.update(kwargs)
    return BacktestConfig(**values)


def test_history_is_limited_to_as_of_date_and_start_has_training_data() -> None:
    handler = HistoricalDataHandler(
        make_data(
            ["2024-01-01", "2024-01-02", "2024-01-03"],
            closes=[1, 2, 3],
        ),
        start_date=date(2024, 1, 2),
    )

    before_start = handler.history("TEST", "close")
    assert before_start.tolist() == [1]
    assert pd.Timestamp("2024-01-03") not in before_start.index

    bar = handler.advance(next(handler.events()))
    assert bar is None
    assert handler.current_bars["TEST"].close == 2
    assert handler.history("TEST", "close").tolist() == [1, 2]


def test_handler_rejects_fractional_volume_and_invalid_ohlc() -> None:
    fractional = make_data(volumes=[2.5, 3, 4])
    with pytest.raises(ValueError, match="Volume"):
        HistoricalDataHandler(fractional)

    invalid = make_data()
    invalid.loc[0, "high"] = 9
    with pytest.raises(ValueError, match="OHLC"):
        HistoricalDataHandler(invalid)


def test_handler_rejects_duplicate_symbol_sessions() -> None:
    data = pd.concat([make_data().iloc[[0]], make_data().iloc[[0]]])
    with pytest.raises(ValueError, match="duplicate"):
        HistoricalDataHandler(data)


def test_strategy_context_snapshot_cannot_reach_future_rows() -> None:
    handler = HistoricalDataHandler(
        make_data(
            ["2024-01-01", "2024-01-02", "2024-01-03"],
            closes=[1, 2, 3],
        ),
        start_date=date(2024, 1, 2),
    )
    context = StrategyContext(
        current_time=pd.Timestamp("2024-01-02"),
        cash=100,
        portfolio_value=100,
        holdings={},
        previous_signals={},
        parameters={},
        backtest_config=make_config(),
        _history_snapshot=handler.history_snapshot(),
    )

    assert context.history("TEST", "close").tolist() == [1]
    assert not hasattr(context, "_history_handler")
    assert context._history_snapshot["TEST"].index.max() == pd.Timestamp("2024-01-01")


def test_fill_accounting_includes_fees_and_realized_pnl() -> None:
    event_engine = EventEngine()
    portfolio = PortfolioManager(1000, event_engine)
    portfolio.on_fill(
        FillEvent(
            pd.Timestamp("2024-01-02"), "b", "TEST", Side.BUY, 10, 10, 1, 0, 0
        ),
        event_engine,
    )
    portfolio.on_fill(
        FillEvent(
            pd.Timestamp("2024-01-03"), "s", "TEST", Side.SELL, 10, 12, 1, 0, 0
        ),
        event_engine,
    )

    assert portfolio.cash == pytest.approx(1018)
    assert portfolio.positions.holdings() == {}
    assert portfolio.realized_pnl == pytest.approx(18)
    assert portfolio.total_value == pytest.approx(1018)


def test_short_position_realizes_net_pnl_after_cover() -> None:
    event_engine = EventEngine()
    portfolio = PortfolioManager(1000, event_engine)
    portfolio.on_fill(
        FillEvent(
            pd.Timestamp("2024-01-02"), "s", "TEST", Side.SELL, 5, 20, 1, 0, 0
        ),
        event_engine,
    )
    portfolio.mark(
        pd.Timestamp("2024-01-02"),
        {"TEST": MarketBar(pd.Timestamp("2024-01-02"), "TEST", 18, 19, 17, 18, 100, 18)},
        event_engine,
        phase="close",
        price_field="close",
    )

    assert portfolio.total_value == pytest.approx(1009)
    assert portfolio.unrealized_pnl == pytest.approx(9)

    portfolio.on_fill(
        FillEvent(
            pd.Timestamp("2024-01-03"), "c", "TEST", Side.BUY, 5, 18, 1, 0, 0
        ),
        event_engine,
    )
    assert portfolio.cash == pytest.approx(1008)
    assert portfolio.realized_pnl == pytest.approx(8)
    assert portfolio.positions.holdings() == {}


def test_market_order_fills_next_session_with_costs_and_participation_cap() -> None:
    event_engine = EventEngine()
    portfolio = PortfolioManager(1000, event_engine)
    simulator = ExecutionSimulator(
        make_config(
            slippage_rate=0.01,
            transaction_cost_rate=0.002,
            brokerage_rate=0.001,
            max_participation_rate=0.5,
        )
    )
    order = PendingOrder(
        "order",
        "TEST",
        Side.BUY,
        100,
        100,
        OrderType.MARKET,
        pd.Timestamp("2024-01-02"),
    )
    bar = MarketBar(pd.Timestamp("2024-01-03"), "TEST", 10, 11, 9, 10, 20, 10)

    assert not simulator.execute(order, bar, portfolio, pd.Timestamp("2024-01-02")).fill
    decision = simulator.execute(order, bar, portfolio, pd.Timestamp("2024-01-03"))

    assert decision.fill is not None
    assert decision.fill.quantity == 10
    assert decision.fill.price == pytest.approx(10.1)
    assert decision.fill.fee == pytest.approx(0.303)
    assert order.remaining_quantity == 100


def test_limit_order_requires_touch_and_gets_limit_price() -> None:
    event_engine = EventEngine()
    portfolio = PortfolioManager(1000, event_engine)
    simulator = ExecutionSimulator(make_config())
    order = PendingOrder(
        "order",
        "TEST",
        Side.BUY,
        5,
        5,
        OrderType.LIMIT,
        pd.Timestamp("2024-01-02"),
        9.5,
    )

    no_fill = simulator.execute(
        order,
        MarketBar(pd.Timestamp("2024-01-03"), "TEST", 10, 11, 9.6, 10, 100, 10),
        portfolio,
        pd.Timestamp("2024-01-03"),
    )
    fill = simulator.execute(
        order,
        MarketBar(pd.Timestamp("2024-01-04"), "TEST", 10, 11, 9.4, 10, 100, 10),
        portfolio,
        pd.Timestamp("2024-01-04"),
    )
    assert no_fill.fill is None
    assert fill.fill is not None
    assert fill.fill.price == 9.5


def test_execution_clips_to_position_and_gross_exposure_limits() -> None:
    event_engine = EventEngine()
    portfolio = PortfolioManager(1000, event_engine)
    simulator = ExecutionSimulator(
        make_config(max_position_fraction=0.2, max_gross_leverage=0.3)
    )
    order = PendingOrder(
        "order",
        "TEST",
        Side.BUY,
        100,
        100,
        OrderType.MARKET,
        pd.Timestamp("2024-01-02"),
    )

    decision = simulator.execute(
        order,
        MarketBar(pd.Timestamp("2024-01-03"), "TEST", 10, 10, 10, 10, 1000, 10),
        portfolio,
        pd.Timestamp("2024-01-03"),
    )
    assert decision.fill is not None
    assert decision.fill.quantity == 20


def test_order_manager_tracks_partial_fill_then_completion() -> None:
    event_engine = EventEngine()
    portfolio = PortfolioManager(1000, event_engine)
    execution = ExecutionSimulator(
        make_config(max_participation_rate=0.5, max_position_fraction=0.5)
    )
    manager = OrderManager(
        make_config(max_participation_rate=0.5, max_position_fraction=0.5),
        portfolio,
        execution,
        event_engine,
    )

    def apply_fill(fill: FillEvent) -> None:
        portfolio.on_fill(fill, event_engine)

    event_engine.register(FillEvent, apply_fill)
    jan2 = pd.Timestamp("2024-01-02")
    jan3 = pd.Timestamp("2024-01-03")
    jan4 = pd.Timestamp("2024-01-04")
    manager.on_signal(
        SignalEvent(jan2, "TEST", 0.5),
        {"TEST": MarketBar(jan2, "TEST", 10, 11, 9, 10, 100, 10)},
    )
    manager.execute_open_orders(
        jan3, {"TEST": MarketBar(jan3, "TEST", 10, 11, 9, 10, 20, 10)}
    )
    manager.execute_open_orders(
        jan4, {"TEST": MarketBar(jan4, "TEST", 10, 11, 9, 10, 100, 10)}
    )

    statuses = [event.status for event in manager.order_history]
    assert statuses == [
        OrderStatus.PENDING,
        OrderStatus.PARTIALLY_FILLED,
        OrderStatus.FILLED,
    ]
    assert portfolio.quantity("TEST") == 50


def test_execution_rejects_buy_when_cash_is_committed() -> None:
    event_engine = EventEngine()
    portfolio = PortfolioManager(1000, event_engine)
    portfolio.on_fill(
        FillEvent(
            pd.Timestamp("2024-01-02"), "holding", "HELD", Side.BUY, 100, 10, 0, 0, 0
        ),
        event_engine,
    )
    simulator = ExecutionSimulator(make_config())
    order = PendingOrder(
        "order",
        "TEST",
        Side.BUY,
        1,
        1,
        OrderType.MARKET,
        pd.Timestamp("2024-01-02"),
    )
    decision = simulator.execute(
        order,
        MarketBar(pd.Timestamp("2024-01-03"), "TEST", 10, 11, 9, 10, 100, 10),
        portfolio,
        pd.Timestamp("2024-01-03"),
    )

    assert decision.fill is None
    assert decision.rejection == "insufficient available cash"


def test_performance_metrics_include_initial_capital_as_peak() -> None:
    analyzer = PerformanceAnalyzer(initial_capital=100)
    equity = pd.Series(
        [90.0, 100.0, 80.0],
        index=pd.date_range("2024-01-02", periods=3, freq="D"),
    )
    trades = pd.DataFrame({"realized_pnl": [5.0, -2.0, 3.0]})

    metrics = analyzer.analyze(equity, trades)
    assert metrics["total_return"] == pytest.approx(-0.2)
    assert metrics["maximum_drawdown"] == pytest.approx(-0.2)
    assert metrics["win_rate"] == pytest.approx(2 / 3)
    assert metrics["profit_factor"] == pytest.approx(4)
    assert metrics["number_of_trades"] == 3


def test_event_engine_rejects_out_of_order_events() -> None:
    events = EventEngine()
    events.dispatch(
        MarketDataEvent(pd.Timestamp("2024-01-03"), {})
    )
    with pytest.raises(ValueError, match="precedes"):
        events.dispatch(MarketDataEvent(pd.Timestamp("2024-01-02"), {}))


def make_context(parameters: dict | None = None) -> StrategyContext:
    handler = HistoricalDataHandler(
        make_data(
            ["2024-01-01", "2024-01-02", "2024-01-03"],
        ),
        start_date=date(2024, 1, 3),
    )
    handler.set_as_of(pd.Timestamp("2024-01-03"))
    return StrategyContext(
        current_time=pd.Timestamp("2024-01-03"),
        cash=1000,
        portfolio_value=1000,
        holdings={},
        previous_signals={},
        parameters=parameters or {},
        backtest_config=make_config(),
        _history_snapshot=handler.history_snapshot(),
    )


def test_builtin_strategies_handle_trailing_data_only() -> None:
    bars = {
        "TEST": MarketBar(
            pd.Timestamp("2024-01-03"), "TEST", 10, 11, 9, 10, 100, 10
        )
    }
    for strategy in (
        SMACrossoverStrategy(),
        MomentumStrategy(),
        MeanReversionStrategy(),
    ):
        context = make_context()
        strategy.initialize(context)
        assert isinstance(strategy.on_data(context, bars), list)


def test_cointegration_analysis_recovers_stationary_spread() -> None:
    rng = np.random.default_rng(42)
    market = np.cumsum(rng.normal(0, 0.02, 250)) + 4
    noise = np.zeros(250)
    for index in range(1, len(noise)):
        noise[index] = 0.4 * noise[index - 1] + rng.normal(0, 0.01)
    prices = pd.DataFrame(
        {
            "A": np.exp(0.5 + 1.2 * market + noise),
            "B": np.exp(market),
        }
    )
    result = cointegration_pair_analysis(prices, "A", "B")

    assert result.p_value < 0.05
    assert result.hedge_ratio == pytest.approx(1.2, abs=0.03)


def test_cointegration_rejects_perfectly_fitted_pair() -> None:
    prices = pd.DataFrame(
        {
            "A": np.exp(np.linspace(1, 2, 40) * 2),
            "B": np.exp(np.linspace(1, 2, 40)),
        }
    )
    with pytest.raises(ValueError, match="perfectly fitted"):
        cointegration_pair_analysis(prices, "A", "B")


def test_worker_runs_importable_strategy_outside_parent_process() -> None:
    data = make_data(
        ["2024-01-02", "2024-01-03", "2024-01-04"],
        opens=[10, 12, 13],
        closes=[10, 12, 14],
    )
    config = make_config(
        initial_capital=1000,
        max_position_fraction=0.75,
        worker_timeout_seconds=20,
    )
    result = BacktestEngine().run(
        data,
        StrategySpec(
            identifier="process-check",
            version="1",
            module="tests.backtest_fixtures",
            class_name="ProcessCheckingStrategy",
            parameters={"parent_pid": os.getpid()},
        ),
        config,
        benchmark_prices=pd.Series(
            [100, 101, 110],
            index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
        ),
        dataset_version="test-dataset-v1",
    )

    assert len(result.fills) == 1
    assert result.fills.iloc[0]["timestamp"] == pd.Timestamp("2024-01-03")
    assert result.portfolio_history.iloc[-1]["total_value"] == pytest.approx(1100)
    assert result.metrics["total_return"] == pytest.approx(0.1)
    assert result.metadata["dataset"]["fingerprint"]
    assert result.metadata["dataset"]["version"] == "test-dataset-v1"
    assert result.metadata["strategy"]["version"] == "1"
    assert result.benchmark_equity_curve.iloc[-1] == pytest.approx(1100)
    assert result.benchmark_metrics["total_return"] == pytest.approx(0.1)


def test_worker_reports_strategy_exception_to_caller() -> None:
    with pytest.raises(BacktestExecutionError, match="deliberate test strategy failure"):
        BacktestEngine().run(
            make_data(),
            StrategySpec(
                identifier="failure-check",
                version="1",
                module="tests.backtest_fixtures",
                class_name="FailingStrategy",
            ),
            make_config(worker_timeout_seconds=20),
        )


def test_complete_worker_response_survives_nonzero_shutdown(monkeypatch) -> None:
    import quantedge.backtesting.engine as engine_module

    class Receiver:
        payload: bytes | None = None

        def poll(self, _timeout: float) -> bool:
            return self.payload is not None

        def recv_bytes(self) -> bytes:
            assert self.payload is not None
            return self.payload

        def close(self) -> None:
            pass

    class Sender:
        def __init__(self, receiver: Receiver) -> None:
            self.receiver = receiver

        def send_bytes(self, payload: bytes) -> None:
            self.receiver.payload = payload

        def close(self) -> None:
            pass

    class Process:
        exitcode: int | None = None

        def __init__(self, target, args) -> None:
            self.target = target
            self.args = args
            self.alive = True

        def start(self) -> None:
            self.target(*self.args)

        def is_alive(self) -> bool:
            return self.alive

        def join(self, timeout: float | None = None) -> None:
            if timeout is None:
                self.alive = False
                self.exitcode = 0

        def terminate(self) -> None:
            self.alive = False
            self.exitcode = -15

    class Context:
        def Pipe(self, *, duplex: bool) -> tuple[Receiver, Sender]:
            assert duplex is False
            receiver = Receiver()
            return receiver, Sender(receiver)

        def Process(self, *, target, args) -> Process:
            return Process(target, args)

    def completed_worker(connection: Sender, _request: bytes) -> None:
        connection.send_bytes(b'{"status":"ok","result":{}}')

    expected_result = object()
    monkeypatch.setattr(engine_module.multiprocessing, "get_context", lambda _: Context())
    monkeypatch.setattr(engine_module, "_worker_entry", completed_worker)
    monkeypatch.setattr(engine_module, "_result_from_payload", lambda _: expected_result)

    result = BacktestEngine().run(
        make_data(),
        StrategySpec(
            identifier="shutdown-check",
            version="1",
            module="tests.backtest_fixtures",
            class_name="ProcessCheckingStrategy",
        ),
        make_config(),
    )

    assert result is expected_result
