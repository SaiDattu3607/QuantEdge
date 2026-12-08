"""Position-level and account-level cash/P&L accounting."""

from dataclasses import dataclass
from typing import Any

from quantedge.backtesting.events import EventEngine, FillEvent, PortfolioEvent
from quantedge.backtesting.models import MarketBar, Side


@dataclass
class Position:
    symbol: str
    quantity: int = 0
    average_price: float = 0.0
    realized_pnl: float = 0.0
    open_fees: float = 0.0
    opened_at: Any | None = None


class PositionManager:
    """Track signed quantities, average entry prices, and realized trade P&L."""

    def __init__(self) -> None:
        self.positions: dict[str, Position] = {}
        self.closed_trades: list[dict[str, Any]] = []

    def quantity(self, symbol: str) -> int:
        return self.positions.get(symbol, Position(symbol)).quantity

    def apply_fill(self, fill: FillEvent) -> None:
        position = self.positions.setdefault(fill.symbol, Position(fill.symbol))
        signed_fill = fill.quantity if fill.side == Side.BUY else -fill.quantity
        old_quantity = position.quantity

        if old_quantity == 0 or old_quantity * signed_fill > 0:
            new_quantity = old_quantity + signed_fill
            old_abs = abs(old_quantity)
            new_abs = abs(new_quantity)
            position.average_price = (
                position.average_price * old_abs + fill.price * fill.quantity
            ) / new_abs
            position.quantity = new_quantity
            position.open_fees += fill.fee
            if old_quantity == 0:
                position.opened_at = fill.timestamp
            return

        closed_quantity = min(abs(old_quantity), fill.quantity)
        old_abs = abs(old_quantity)
        allocated_entry_fee = position.open_fees * closed_quantity / old_abs
        allocated_exit_fee = fill.fee * closed_quantity / fill.quantity
        direction = 1 if old_quantity > 0 else -1
        gross_pnl = (fill.price - position.average_price) * closed_quantity * direction
        realized = gross_pnl - allocated_entry_fee - allocated_exit_fee
        position.realized_pnl += realized
        self.closed_trades.append(
            {
                "symbol": fill.symbol,
                "opened_at": position.opened_at,
                "closed_at": fill.timestamp,
                "direction": "long" if direction > 0 else "short",
                "quantity": closed_quantity,
                "entry_price": position.average_price,
                "exit_price": fill.price,
                "entry_fees": allocated_entry_fee,
                "exit_fees": allocated_exit_fee,
                "gross_pnl": gross_pnl,
                "realized_pnl": realized,
                "order_id": fill.order_id,
            }
        )

        remaining_old = old_abs - closed_quantity
        position.open_fees -= allocated_entry_fee
        if remaining_old:
            position.quantity = direction * remaining_old
        elif fill.quantity > closed_quantity:
            opening_quantity = fill.quantity - closed_quantity
            position.quantity = 1 if signed_fill > 0 else -1
            position.quantity *= opening_quantity
            position.average_price = fill.price
            position.open_fees = fill.fee - allocated_exit_fee
            position.opened_at = fill.timestamp
        else:
            position.quantity = 0
            position.average_price = 0.0
            position.open_fees = 0.0
            position.opened_at = None

    def unrealized_pnl(self, prices: dict[str, float]) -> float:
        """Mark open positions to market, net of their entry fees."""
        return float(
            sum(
                (prices[symbol] - position.average_price) * position.quantity
                - position.open_fees
                for symbol, position in self.positions.items()
                if position.quantity and symbol in prices
            )
        )

    def realized_pnl(self) -> float:
        return float(sum(position.realized_pnl for position in self.positions.values()))

    def holdings(self) -> dict[str, int]:
        return {
            symbol: position.quantity
            for symbol, position in self.positions.items()
            if position.quantity
        }


class PortfolioManager:
    """Maintain cash, positions, fees, valuation, and daily history."""

    def __init__(
        self,
        initial_capital: float,
        event_engine: EventEngine,
        position_manager: PositionManager | None = None,
    ) -> None:
        self.initial_capital = float(initial_capital)
        self.cash = float(initial_capital)
        self.positions = position_manager or PositionManager()
        self.total_fees = 0.0
        self._prices: dict[str, float] = {}
        self.history: list[dict[str, Any]] = []
        event_engine.register(PortfolioEvent, self._record_portfolio_event)

    @property
    def available_cash(self) -> float:
        """Unreserved cash; short-sale proceeds remain subject to leverage caps."""
        return self.cash

    @property
    def total_value(self) -> float:
        """Equity = cash + signed marked position value."""
        return float(
            self.cash
            + sum(
                self.positions.quantity(symbol) * price
                for symbol, price in self._prices.items()
            )
        )

    @property
    def gross_exposure(self) -> float:
        return float(
            sum(
                abs(self.positions.quantity(symbol)) * price
                for symbol, price in self._prices.items()
            )
        )

    @property
    def realized_pnl(self) -> float:
        return self.positions.realized_pnl()

    @property
    def unrealized_pnl(self) -> float:
        return self.positions.unrealized_pnl(self._prices)

    def quantity(self, symbol: str) -> int:
        return self.positions.quantity(symbol)

    def on_fill(self, fill: FillEvent, event_engine: EventEngine) -> None:
        signed_quantity = fill.quantity if fill.side == Side.BUY else -fill.quantity
        self.cash -= signed_quantity * fill.price + fill.fee
        self.total_fees += fill.fee
        self._prices[fill.symbol] = fill.price
        self.positions.apply_fill(fill)
        event_engine.dispatch(self._event(fill.timestamp, "fill"))

    def mark(
        self,
        timestamp: Any,
        bars: dict[str, MarketBar],
        event_engine: EventEngine,
        *,
        phase: str,
        price_field: str,
    ) -> None:
        for symbol, bar in bars.items():
            self._prices[symbol] = float(getattr(bar, price_field))
        event_engine.dispatch(self._event(timestamp, phase))

    def _event(self, timestamp: Any, phase: str) -> PortfolioEvent:
        return PortfolioEvent(
            timestamp=timestamp,
            phase=phase,
            cash=self.cash,
            total_value=self.total_value,
            realized_pnl=self.realized_pnl,
            unrealized_pnl=self.unrealized_pnl,
            gross_exposure=self.gross_exposure,
            holdings=self.positions.holdings(),
        )

    def _record_portfolio_event(self, event: PortfolioEvent) -> None:
        if event.phase != "close":
            return
        self.history.append(
            {
                "date": event.timestamp,
                "cash": event.cash,
                "total_value": event.total_value,
                "realized_pnl": event.realized_pnl,
                "unrealized_pnl": event.unrealized_pnl,
                "gross_exposure": event.gross_exposure,
                "holdings": dict(event.holdings),
            }
        )
