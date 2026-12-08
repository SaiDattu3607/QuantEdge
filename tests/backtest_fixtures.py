"""Importable fixture strategies used to test worker-process isolation."""

import os

from quantedge.backtesting.models import MarketBar
from quantedge.backtesting.strategy import OrderIntent, StrategyContext


class ProcessCheckingStrategy:
    def initialize(self, context: StrategyContext) -> None:
        if os.getpid() == context.parameters["parent_pid"]:
            raise RuntimeError("Strategy callback ran in the main process.")
        self.sent_order = False

    def on_data(self, _: StrategyContext, data: dict[str, MarketBar]) -> list[OrderIntent]:
        if self.sent_order:
            return []
        self.sent_order = True
        symbol = next(iter(data))
        return [OrderIntent(symbol, 0.5, "deterministic test order")]


class FailingStrategy:
    def initialize(self, _: StrategyContext) -> None:
        raise RuntimeError("deliberate test strategy failure")
