"""Core backtest configuration, market-bar, order, and result models."""

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
import json
import math
from typing import Any


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(str, Enum):
    PENDING = "pending"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELED = "canceled"
    EXPIRED = "expired"


@dataclass(frozen=True)
class MarketBar:
    timestamp: Any
    symbol: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    adjusted_close: float


@dataclass(frozen=True)
class BacktestConfig:
    """Simulation and cost assumptions; rates are decimals, not percentages."""

    initial_capital: float = 100_000.0
    start_date: date | None = None
    end_date: date | None = None
    brokerage_rate: float = 0.0
    transaction_cost_rate: float = 0.0
    slippage_rate: float = 0.0
    max_participation_rate: float = 1.0
    max_position_fraction: float = 0.25
    max_gross_leverage: float = 1.0
    allow_short: bool = True
    periods_per_year: int = 252
    risk_free_rate: float = 0.0
    worker_timeout_seconds: float = 120.0

    def __post_init__(self) -> None:
        numeric = {
            "initial_capital": self.initial_capital,
            "brokerage_rate": self.brokerage_rate,
            "transaction_cost_rate": self.transaction_cost_rate,
            "slippage_rate": self.slippage_rate,
            "max_participation_rate": self.max_participation_rate,
            "max_position_fraction": self.max_position_fraction,
            "max_gross_leverage": self.max_gross_leverage,
            "risk_free_rate": self.risk_free_rate,
            "worker_timeout_seconds": self.worker_timeout_seconds,
        }
        for name, value in numeric.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a real number.")
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite.")
        if self.initial_capital <= 0:
            raise ValueError("initial_capital must be positive.")
        if self.risk_free_rate <= -1:
            raise ValueError("risk_free_rate must be greater than -1.")
        for name in ("brokerage_rate", "transaction_cost_rate", "slippage_rate"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} cannot be negative.")
        if self.slippage_rate >= 1:
            raise ValueError("slippage_rate must be below 1.")
        if not 0 < self.max_participation_rate <= 1:
            raise ValueError("max_participation_rate must be in (0, 1].")
        if self.max_position_fraction <= 0:
            raise ValueError("max_position_fraction must be positive.")
        if self.max_gross_leverage <= 0:
            raise ValueError("max_gross_leverage must be positive.")
        if (
            isinstance(self.periods_per_year, bool)
            or not isinstance(self.periods_per_year, int)
            or self.periods_per_year < 1
        ):
            raise ValueError("periods_per_year must be a positive integer.")
        if self.worker_timeout_seconds <= 0:
            raise ValueError("worker_timeout_seconds must be positive.")
        if not isinstance(self.allow_short, bool):
            raise TypeError("allow_short must be bool.")
        for name in ("start_date", "end_date"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, date):
                raise TypeError(f"{name} must be a datetime.date or None.")
        if self.start_date is not None and self.end_date is not None:
            if self.start_date > self.end_date:
                raise ValueError("start_date must be on or before end_date.")


@dataclass(frozen=True)
class StrategySpec:
    """Importable strategy identity passed as primitive data to a worker."""

    identifier: str
    version: str
    module: str
    class_name: str
    parameters: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("identifier", "version", "module", "class_name"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string.")
        if not isinstance(self.parameters, dict):
            raise TypeError("Strategy parameters must be a JSON object.")
        try:
            json.dumps(self.parameters, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("Strategy parameters must be finite JSON data.") from exc


@dataclass(frozen=True)
class BacktestResult:
    """Serializable outputs and provenance for one deterministic simulation."""

    orders: Any
    fills: Any
    trades: Any
    portfolio_history: Any
    equity_curve: Any
    benchmark_equity_curve: Any
    metrics: dict[str, Any]
    benchmark_metrics: dict[str, Any] | None
    metadata: dict[str, Any]
    event_log: Any
