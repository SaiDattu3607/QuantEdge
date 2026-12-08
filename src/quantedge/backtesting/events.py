"""Typed simulation events and deterministic synchronous event dispatch."""

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

from quantedge.backtesting.models import MarketBar, OrderStatus, OrderType, Side


@dataclass(frozen=True)
class MarketDataEvent:
    timestamp: Any
    bars: dict[str, MarketBar]


@dataclass(frozen=True)
class SignalEvent:
    timestamp: Any
    symbol: str
    target_weight: float
    reason: str = ""
    order_type: OrderType = OrderType.MARKET
    limit_price: float | None = None


@dataclass(frozen=True)
class OrderEvent:
    timestamp: Any
    order_id: str
    symbol: str
    side: Side
    quantity: int
    order_type: OrderType
    status: OrderStatus
    filled_quantity: int = 0
    limit_price: float | None = None
    message: str | None = None


@dataclass(frozen=True)
class FillEvent:
    timestamp: Any
    order_id: str
    symbol: str
    side: Side
    quantity: int
    price: float
    brokerage: float
    transaction_cost: float
    slippage_cost: float

    @property
    def fee(self) -> float:
        return self.brokerage + self.transaction_cost


@dataclass(frozen=True)
class PortfolioEvent:
    timestamp: Any
    phase: str
    cash: float
    total_value: float
    realized_pnl: float
    unrealized_pnl: float
    gross_exposure: float
    holdings: dict[str, int]


Event = TypeVar("Event")
EventHandler = Callable[[Any], None]


class EventEngine:
    """Dispatch events synchronously in non-decreasing timestamp order."""

    def __init__(self) -> None:
        self._handlers: dict[type[Any], list[EventHandler]] = defaultdict(list)
        self._last_timestamp: Any | None = None
        self.events: list[Any] = []

    def register(
        self, event_type: type[Event], handler: EventHandler
    ) -> None:
        """Register a handler; child events dispatch immediately in order."""
        self._handlers[event_type].append(handler)

    def dispatch(self, event: Any) -> None:
        """Record and dispatch one event, rejecting time-traveling events."""
        timestamp = event.timestamp
        if self._last_timestamp is not None and timestamp < self._last_timestamp:
            raise ValueError(
                f"Event timestamp {timestamp} precedes "
                f"the last processed timestamp {self._last_timestamp}."
            )
        self._last_timestamp = timestamp
        self.events.append(event)
        for event_type, handlers in self._handlers.items():
            if isinstance(event, event_type):
                for handler in handlers:
                    handler(event)
