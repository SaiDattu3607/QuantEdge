"""Deterministic daily-bar execution assumptions and fill simulation."""

from dataclasses import dataclass
from math import floor
from typing import Any

from quantedge.backtesting.events import FillEvent
from quantedge.backtesting.models import (
    BacktestConfig,
    MarketBar,
    OrderType,
    Side,
)
from quantedge.backtesting.portfolio import PortfolioManager


@dataclass(frozen=True)
class PendingOrder:
    order_id: str
    symbol: str
    side: Side
    quantity: int
    remaining_quantity: int
    order_type: OrderType
    submitted_at: Any
    limit_price: float | None = None


@dataclass(frozen=True)
class ExecutionDecision:
    fill: FillEvent | None = None
    rejection: str | None = None


class ExecutionSimulator:
    """Execute eligible orders at next-session open/range under configured limits."""

    def __init__(self, config: BacktestConfig) -> None:
        self.config = config

    def execute(
        self,
        order: PendingOrder,
        bar: MarketBar,
        portfolio: PortfolioManager,
        timestamp: Any,
    ) -> ExecutionDecision:
        if timestamp <= order.submitted_at:
            return ExecutionDecision()
        if order.order_type == OrderType.LIMIT:
            fill_price = self._limit_fill_price(order, bar)
            if fill_price is None:
                return ExecutionDecision()
        else:
            direction = 1 if order.side == Side.BUY else -1
            fill_price = bar.open * (1 + direction * self.config.slippage_rate)

        volume_capacity = floor(
            bar.volume * self.config.max_participation_rate
        )
        quantity = min(order.remaining_quantity, volume_capacity)
        if quantity <= 0:
            return ExecutionDecision()

        fee_rate = self.config.brokerage_rate + self.config.transaction_cost_rate
        old_quantity = portfolio.quantity(order.symbol)
        cash = portfolio.available_cash
        if order.side == Side.BUY:
            affordable = floor(cash / (fill_price * (1 + fee_rate)))
            quantity = min(quantity, affordable)
            if quantity <= 0:
                return ExecutionDecision(rejection="insufficient available cash")

        quantity = self._limit_position_quantity(
            order.side, quantity, old_quantity, fill_price, portfolio.total_value
        )
        quantity = self._limit_gross_quantity(
            order.side, quantity, old_quantity, fill_price, portfolio
        )
        if quantity <= 0:
            return ExecutionDecision(rejection="position or gross-exposure limit")

        if not self.config.allow_short and order.side == Side.SELL:
            quantity = min(quantity, max(old_quantity, 0))
            if quantity <= 0:
                return ExecutionDecision(rejection="short selling is disabled")

        notional = fill_price * quantity
        brokerage = notional * self.config.brokerage_rate
        transaction_cost = notional * self.config.transaction_cost_rate
        if order.side == Side.BUY and notional + brokerage + transaction_cost > cash:
            return ExecutionDecision(rejection="insufficient available cash")
        raw_open = bar.open
        slippage_cost = (
            (fill_price - raw_open) * quantity
            if order.side == Side.BUY
            else (raw_open - fill_price) * quantity
        )
        return ExecutionDecision(
            fill=FillEvent(
                timestamp=timestamp,
                order_id=order.order_id,
                symbol=order.symbol,
                side=order.side,
                quantity=quantity,
                price=fill_price,
                brokerage=brokerage,
                transaction_cost=transaction_cost,
                slippage_cost=slippage_cost,
            )
        )

    def _limit_fill_price(self, order: PendingOrder, bar: MarketBar) -> float | None:
        limit = order.limit_price
        if limit is None:
            return None
        if order.side == Side.BUY:
            if bar.open <= limit:
                return bar.open
            if bar.low <= limit:
                return limit
        else:
            if bar.open >= limit:
                return bar.open
            if bar.high >= limit:
                return limit
        return None

    def _limit_position_quantity(
        self,
        side: Side,
        quantity: int,
        old_quantity: int,
        price: float,
        equity: float,
    ) -> int:
        signed = quantity if side == Side.BUY else -quantity
        new_quantity = old_quantity + signed
        if abs(new_quantity) * price <= equity * self.config.max_position_fraction:
            return quantity
        if abs(new_quantity) <= abs(old_quantity):
            return quantity
        if equity <= 0:
            return 0
        allowed_shares = floor(
            equity * self.config.max_position_fraction / price
        )
        if old_quantity == 0 or old_quantity * signed > 0:
            max_order_quantity = max(allowed_shares - abs(old_quantity), 0)
        else:
            max_order_quantity = abs(old_quantity) + allowed_shares
        return min(quantity, max_order_quantity)

    def _limit_gross_quantity(
        self,
        side: Side,
        quantity: int,
        old_quantity: int,
        price: float,
        portfolio: PortfolioManager,
    ) -> int:
        signed = quantity if side == Side.BUY else -quantity
        if abs(old_quantity + signed) <= abs(old_quantity):
            return quantity
        equity = portfolio.total_value
        if equity <= 0:
            return 0
        available_notional = (
            equity * self.config.max_gross_leverage - portfolio.gross_exposure
        )
        available_shares = max(floor(available_notional / price), 0)
        if old_quantity == 0 or old_quantity * signed > 0:
            max_order_quantity = available_shares
        else:
            max_order_quantity = abs(old_quantity) + available_shares
        return min(quantity, max_order_quantity)
