"""Signal-to-order conversion and order lifecycle management."""

from dataclasses import dataclass
from math import isfinite, trunc
from typing import Any

from quantedge.backtesting.events import (
    EventEngine,
    OrderEvent,
    SignalEvent,
)
from quantedge.backtesting.execution import ExecutionSimulator, PendingOrder
from quantedge.backtesting.models import (
    BacktestConfig,
    MarketBar,
    OrderStatus,
    OrderType,
    Side,
)
from quantedge.backtesting.portfolio import PortfolioManager


@dataclass
class ManagedOrder:
    order_id: str
    symbol: str
    side: Side
    quantity: int
    remaining_quantity: int
    order_type: OrderType
    submitted_at: Any
    limit_price: float | None
    filled_quantity: int = 0
    status: OrderStatus = OrderStatus.PENDING

    def pending_order(self) -> PendingOrder:
        return PendingOrder(
            order_id=self.order_id,
            symbol=self.symbol,
            side=self.side,
            quantity=self.quantity,
            remaining_quantity=self.remaining_quantity,
            order_type=self.order_type,
            submitted_at=self.submitted_at,
            limit_price=self.limit_price,
        )


class OrderManager:
    """Convert target weights to orders and update statuses from execution."""

    def __init__(
        self,
        config: BacktestConfig,
        portfolio: PortfolioManager,
        execution: ExecutionSimulator,
        event_engine: EventEngine,
    ) -> None:
        self.config = config
        self.portfolio = portfolio
        self.execution = execution
        self.event_engine = event_engine
        self.orders: dict[str, ManagedOrder] = {}
        self.order_history: list[OrderEvent] = []
        self._next_id = 1

    def on_signal(
        self, signal: SignalEvent, current_bars: dict[str, MarketBar]
    ) -> None:
        """Size a target-weight signal using the current close; fill next session."""
        bar = current_bars.get(signal.symbol)
        if bar is None:
            self._reject(signal, "no current market bar for symbol")
            return
        if not isfinite(signal.target_weight):
            self._reject(signal, "target weight must be finite")
            return
        if abs(signal.target_weight) > self.config.max_position_fraction:
            self._reject(signal, "target weight exceeds per-position limit")
            return
        if signal.target_weight < 0 and not self.config.allow_short:
            self._reject(signal, "short selling is disabled")
            return
        if signal.order_type == OrderType.LIMIT and (
            signal.limit_price is None
            or not isfinite(signal.limit_price)
            or signal.limit_price <= 0
        ):
            self._reject(signal, "limit orders require a positive limit price")
            return

        target_quantity = trunc(
            signal.target_weight * self.portfolio.total_value / bar.close
        )
        current_quantity = self.portfolio.quantity(signal.symbol)
        delta = target_quantity - current_quantity
        for order in list(self.orders.values()):
            if (
                order.symbol == signal.symbol
                and order.status
                in (OrderStatus.PENDING, OrderStatus.PARTIALLY_FILLED)
            ):
                order.status = OrderStatus.CANCELED
                self._emit(order, signal.timestamp, "replaced by newer target")
        if delta == 0:
            return

        order = ManagedOrder(
            order_id=f"order-{self._next_id:08d}",
            symbol=signal.symbol,
            side=Side.BUY if delta > 0 else Side.SELL,
            quantity=abs(delta),
            remaining_quantity=abs(delta),
            order_type=signal.order_type,
            submitted_at=signal.timestamp,
            limit_price=signal.limit_price,
        )
        self._next_id += 1
        self.orders[order.order_id] = order
        self._emit(order, signal.timestamp)

    def execute_open_orders(
        self, timestamp: Any, bars: dict[str, MarketBar]
    ) -> None:
        """Attempt one volume-limited fill for every eligible open order."""
        for order in sorted(self.orders.values(), key=lambda item: item.order_id):
            if order.status not in (
                OrderStatus.PENDING,
                OrderStatus.PARTIALLY_FILLED,
            ):
                continue
            bar = bars.get(order.symbol)
            if bar is None:
                continue
            decision = self.execution.execute(
                order.pending_order(), bar, self.portfolio, timestamp
            )
            if decision.rejection:
                order.status = OrderStatus.REJECTED
                self._emit(order, timestamp, decision.rejection)
                continue
            if decision.fill is None:
                continue
            fill = decision.fill
            order.remaining_quantity -= fill.quantity
            order.filled_quantity += fill.quantity
            order.status = (
                OrderStatus.FILLED
                if order.remaining_quantity == 0
                else OrderStatus.PARTIALLY_FILLED
            )
            self.event_engine.dispatch(fill)
            self._emit(order, timestamp)

    def expire_open_orders(self, timestamp: Any) -> None:
        for order in self.orders.values():
            if order.status in (
                OrderStatus.PENDING,
                OrderStatus.PARTIALLY_FILLED,
            ):
                order.status = OrderStatus.EXPIRED
                self._emit(order, timestamp, "end of simulation")

    def _reject(self, signal: SignalEvent, reason: str) -> None:
        order = ManagedOrder(
            order_id=f"order-{self._next_id:08d}",
            symbol=signal.symbol,
            side=Side.BUY if signal.target_weight >= 0 else Side.SELL,
            quantity=0,
            remaining_quantity=0,
            order_type=signal.order_type,
            submitted_at=signal.timestamp,
            limit_price=signal.limit_price,
            status=OrderStatus.REJECTED,
        )
        self._next_id += 1
        self.orders[order.order_id] = order
        self._emit(order, signal.timestamp, reason)

    def _emit(
        self, order: ManagedOrder, timestamp: Any, message: str | None = None
    ) -> None:
        event = OrderEvent(
            timestamp=timestamp,
            order_id=order.order_id,
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            order_type=order.order_type,
            status=order.status,
            filled_quantity=order.filled_quantity,
            limit_price=order.limit_price,
            message=message,
        )
        self.order_history.append(event)
        self.event_engine.dispatch(event)
