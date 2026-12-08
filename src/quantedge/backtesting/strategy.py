"""Strategy callback contract and constrained per-event context."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

import pandas as pd

from quantedge.backtesting.data import HISTORY_FIELDS
from quantedge.backtesting.models import (
    BacktestConfig,
    MarketBar,
    OrderType,
)


@dataclass(frozen=True)
class OrderIntent:
    """Requested target portfolio weight, converted to shares by OrderManager."""

    symbol: str
    target_weight: float
    reason: str = ""
    order_type: OrderType = OrderType.MARKET
    limit_price: float | None = None


class Strategy(Protocol):
    """User strategy interface, executed only in the isolated worker."""

    def initialize(self, context: "StrategyContext") -> None:
        """Initialize strategy state using pre-simulation history only."""

    def on_data(
        self, context: "StrategyContext", data: Mapping[str, MarketBar]
    ) -> Sequence[OrderIntent] | None:
        """Return target-weight intents after the current bar is complete."""


@dataclass(frozen=True)
class StrategyContext:
    """Point-in-time portfolio/configuration view made for each callback."""

    current_time: pd.Timestamp
    cash: float
    portfolio_value: float
    holdings: Mapping[str, int]
    previous_signals: Mapping[str, float]
    parameters: Mapping[str, Any]
    backtest_config: BacktestConfig
    _history_snapshot: Mapping[str, pd.DataFrame]

    def history(
        self, symbol: str, field: str = "adjusted_close", lookback: int | None = None
    ) -> pd.Series:
        """Return detached observations from the current point-in-time snapshot."""
        if field not in HISTORY_FIELDS:
            raise KeyError(f"Unsupported historical field: {field!r}")
        if lookback is not None and (
            isinstance(lookback, bool) or not isinstance(lookback, int) or lookback < 1
        ):
            raise ValueError("lookback must be a positive integer or None.")
        if symbol not in self._history_snapshot:
            return pd.Series(dtype=float, name=symbol)
        result = self._history_snapshot[symbol][field].copy()
        if lookback is not None:
            result = result.tail(lookback)
        result.name = symbol
        return result
