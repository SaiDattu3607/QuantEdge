"""Strategy callback invocation; instantiated and used inside worker only."""

from collections.abc import Sequence
from types import MappingProxyType
from typing import Any

from quantedge.backtesting.data import HistoricalDataHandler
from quantedge.backtesting.events import MarketDataEvent, SignalEvent
from quantedge.backtesting.models import BacktestConfig, OrderType
from quantedge.backtesting.portfolio import PortfolioManager
from quantedge.backtesting.strategy import OrderIntent, Strategy, StrategyContext


class StrategyRunner:
    """Call strategy lifecycle methods and validate returned target intents."""

    def __init__(
        self,
        strategy: Strategy,
        parameters: dict[str, Any],
        handler: HistoricalDataHandler,
        portfolio: PortfolioManager,
        config: BacktestConfig,
    ) -> None:
        self.strategy = strategy
        self.parameters = MappingProxyType(dict(parameters))
        self.handler = handler
        self.portfolio = portfolio
        self.config = config
        self.previous_signals: dict[str, float] = {}

    def initialize(self, timestamp: Any) -> None:
        """Initialize before first bar; history cutoff remains pre-simulation."""
        self.strategy.initialize(self._context(timestamp))

    def on_data(self, event: MarketDataEvent) -> list[SignalEvent]:
        """Invoke after the current bar close and translate target intents."""
        result = self.strategy.on_data(
            self._context(event.timestamp), MappingProxyType(dict(event.bars))
        )
        if result is None:
            return []
        if isinstance(result, OrderIntent):
            intents: Sequence[OrderIntent] = [result]
        elif isinstance(result, Sequence) and not isinstance(result, (str, bytes)):
            intents = result
        else:
            raise TypeError("on_data must return OrderIntent, a sequence, or None.")

        signals: list[SignalEvent] = []
        for intent in intents:
            if not isinstance(intent, OrderIntent):
                raise TypeError("on_data sequences may contain only OrderIntent values.")
            if not isinstance(intent.symbol, str) or not intent.symbol:
                raise ValueError("OrderIntent symbol must be a non-empty string.")
            try:
                order_type = OrderType(intent.order_type)
            except ValueError as exc:
                raise ValueError(
                    f"Unsupported order type: {intent.order_type!r}"
                ) from exc
            signal = SignalEvent(
                timestamp=event.timestamp,
                symbol=intent.symbol,
                target_weight=float(intent.target_weight),
                reason=str(intent.reason),
                order_type=order_type,
                limit_price=intent.limit_price,
            )
            self.previous_signals[intent.symbol] = signal.target_weight
            signals.append(signal)
        return signals

    def _context(self, timestamp: Any) -> StrategyContext:
        return StrategyContext(
            current_time=timestamp,
            cash=self.portfolio.available_cash,
            portfolio_value=self.portfolio.total_value,
            holdings=MappingProxyType(self.portfolio.positions.holdings()),
            previous_signals=MappingProxyType(dict(self.previous_signals)),
            parameters=self.parameters,
            backtest_config=self.config,
            _history_snapshot=self.handler.history_snapshot(),
        )
