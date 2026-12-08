"""Built-in daily-bar strategies and a training-only cointegration helper."""

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import coint

from quantedge.backtesting.models import MarketBar, StrategySpec
from quantedge.backtesting.strategy import OrderIntent, StrategyContext


class SMACrossoverStrategy:
    """Long-only simple moving-average cross strategy."""

    def initialize(self, context: StrategyContext) -> None:
        self.fast = int(context.parameters.get("fast_window", 20))
        self.slow = int(context.parameters.get("slow_window", 50))
        self.weight = float(context.parameters.get("position_weight", 0.2))
        if self.fast < 1 or self.slow <= self.fast:
            raise ValueError("SMA windows must satisfy 1 <= fast_window < slow_window.")

    def on_data(
        self, context: StrategyContext, data: Mapping[str, MarketBar]
    ) -> Sequence[OrderIntent]:
        signals: list[OrderIntent] = []
        for symbol in data:
            prices = context.history(
                symbol, "adjusted_close", lookback=self.slow + 1
            )
            if len(prices) < self.slow + 1:
                continue
            fast = prices.rolling(self.fast, min_periods=self.fast).mean()
            slow = prices.rolling(self.slow, min_periods=self.slow).mean()
            crossed_up = fast.iloc[-2] <= slow.iloc[-2] and fast.iloc[-1] > slow.iloc[-1]
            crossed_down = fast.iloc[-2] >= slow.iloc[-2] and fast.iloc[-1] < slow.iloc[-1]
            if crossed_up:
                signals.append(
                    OrderIntent(symbol, self.weight, "fast SMA crossed above slow SMA")
                )
            elif crossed_down:
                signals.append(
                    OrderIntent(symbol, 0.0, "fast SMA crossed below slow SMA")
                )
        return signals


class MomentumStrategy:
    """Buy the highest trailing-return assets with equal target weights."""

    def initialize(self, context: StrategyContext) -> None:
        self.lookback = int(context.parameters.get("lookback", 126))
        self.top_n = int(context.parameters.get("top_n", 2))
        self.weight_per_asset = float(
            context.parameters.get("weight_per_asset", 0.2)
        )
        if self.lookback < 1 or self.top_n < 1 or self.weight_per_asset <= 0:
            raise ValueError("Momentum parameters must be positive.")

    def on_data(
        self, context: StrategyContext, data: Mapping[str, MarketBar]
    ) -> Sequence[OrderIntent]:
        scores: dict[str, float] = {}
        for symbol in data:
            prices = context.history(
                symbol, "adjusted_close", lookback=self.lookback + 1
            )
            if len(prices) == self.lookback + 1 and prices.iloc[0] > 0:
                scores[symbol] = float(prices.iloc[-1] / prices.iloc[0] - 1)
        ranked = sorted(scores, key=lambda symbol: (-scores[symbol], symbol))
        selected = set(ranked[: self.top_n])
        return [
            OrderIntent(
                symbol,
                self.weight_per_asset if symbol in selected else 0.0,
                "top-ranked trailing momentum",
            )
            for symbol in scores
        ]


class MeanReversionStrategy:
    """Trade price z-score excursions around a trailing mean."""

    def initialize(self, context: StrategyContext) -> None:
        self.window = int(context.parameters.get("window", 20))
        self.entry_z = float(context.parameters.get("entry_z", 2.0))
        self.exit_z = float(context.parameters.get("exit_z", 0.5))
        self.position_weight = float(
            context.parameters.get("position_weight", 0.1)
        )
        if self.window < 2 or self.entry_z <= self.exit_z or self.exit_z < 0:
            raise ValueError("Require window >= 2 and entry_z > exit_z >= 0.")
        if self.position_weight <= 0:
            raise ValueError("position_weight must be positive.")

    def on_data(
        self, context: StrategyContext, data: Mapping[str, MarketBar]
    ) -> Sequence[OrderIntent]:
        signals: list[OrderIntent] = []
        for symbol in data:
            prices = context.history(
                symbol, "adjusted_close", lookback=self.window
            )
            if len(prices) < self.window:
                continue
            deviation = float(prices.std(ddof=1))
            if deviation == 0:
                continue
            z_score = float((prices.iloc[-1] - prices.mean()) / deviation)
            if z_score <= -self.entry_z:
                weight = self.position_weight
            elif z_score >= self.entry_z and context.backtest_config.allow_short:
                weight = -self.position_weight
            elif abs(z_score) <= self.exit_z:
                weight = 0.0
            else:
                continue
            signals.append(
                OrderIntent(symbol, weight, f"mean-reversion z-score {z_score:.4f}")
            )
        return signals


@dataclass(frozen=True)
class CointegrationAnalysis:
    symbol_a: str
    symbol_b: str
    intercept: float
    hedge_ratio: float
    p_value: float
    observations: int


def cointegration_pair_analysis(
    training_prices: pd.DataFrame,
    symbol_a: str,
    symbol_b: str,
) -> CointegrationAnalysis:
    """Estimate a log-price hedge ratio and Engle-Granger cointegration p-value."""
    for symbol in (symbol_a, symbol_b):
        if symbol not in training_prices:
            raise KeyError(f"Training prices do not contain {symbol!r}.")
    paired = training_prices[[symbol_a, symbol_b]].dropna()
    if len(paired) < 20 or (paired <= 0).any().any():
        raise ValueError("Cointegration training needs >=20 positive paired prices.")
    log_a = np.log(paired[symbol_a].to_numpy(dtype=float))
    log_b = np.log(paired[symbol_b].to_numpy(dtype=float))
    design = np.column_stack([np.ones(len(log_b)), log_b])
    intercept, hedge_ratio = np.linalg.lstsq(design, log_a, rcond=None)[0]
    if not np.isfinite(hedge_ratio) or abs(hedge_ratio) < 1e-12:
        raise ValueError("Estimated hedge ratio is zero or non-finite.")
    residual = log_a - (intercept + hedge_ratio * log_b)
    if np.std(residual, ddof=1) <= np.finfo(float).eps * max(
        1.0, float(np.std(log_a, ddof=1))
    ):
        raise ValueError("Cointegration test is undefined for a perfectly fitted pair.")
    _, p_value, _ = coint(log_a, log_b)
    if not np.isfinite(p_value) or not 0 <= p_value <= 1:
        raise ValueError("Cointegration test produced a non-finite p-value.")
    return CointegrationAnalysis(
        symbol_a=symbol_a,
        symbol_b=symbol_b,
        intercept=float(intercept),
        hedge_ratio=float(hedge_ratio),
        p_value=float(p_value),
        observations=len(paired),
    )


class PairsTradingStrategy:
    """Trade a fixed log-price pair; fit hedge ratio on pre-start training data."""

    def initialize(self, context: StrategyContext) -> None:
        self.symbol_a = str(context.parameters["symbol_a"])
        self.symbol_b = str(context.parameters["symbol_b"])
        self.spread_window = int(context.parameters.get("spread_window", 60))
        self.training_lookback = int(
            context.parameters.get("training_lookback", 252)
        )
        self.entry_z = float(context.parameters.get("entry_z", 2.0))
        self.exit_z = float(context.parameters.get("exit_z", 0.5))
        self.gross_weight = float(context.parameters.get("gross_weight", 0.2))
        self.p_value_threshold = float(
            context.parameters.get("p_value_threshold", 0.05)
        )
        if self.symbol_a == self.symbol_b:
            raise ValueError("Pairs strategy requires two distinct symbols.")
        if self.spread_window < 2 or self.training_lookback < 20:
            raise ValueError("Pair windows are too short.")
        if self.entry_z <= self.exit_z or self.exit_z < 0:
            raise ValueError("Require entry_z > exit_z >= 0.")
        training = pd.concat(
            [
                context.history(
                    self.symbol_a,
                    "adjusted_close",
                    lookback=self.training_lookback,
                ).rename(self.symbol_a),
                context.history(
                    self.symbol_b,
                    "adjusted_close",
                    lookback=self.training_lookback,
                ).rename(self.symbol_b),
            ],
            axis=1,
        ).dropna()
        analysis = cointegration_pair_analysis(
            training, self.symbol_a, self.symbol_b
        )
        if (
            context.parameters.get("require_cointegration", True)
            and analysis.p_value > self.p_value_threshold
        ):
            raise ValueError(
                f"Pair is not cointegrated in pre-start training data "
                f"(p={analysis.p_value:.4g})."
            )
        self.analysis = analysis

    def on_data(
        self, context: StrategyContext, data: Mapping[str, MarketBar]
    ) -> Sequence[OrderIntent]:
        if self.symbol_a not in data or self.symbol_b not in data:
            return []
        prices = pd.concat(
            [
                context.history(
                    self.symbol_a,
                    "adjusted_close",
                    lookback=self.spread_window,
                ).rename(self.symbol_a),
                context.history(
                    self.symbol_b,
                    "adjusted_close",
                    lookback=self.spread_window,
                ).rename(self.symbol_b),
            ],
            axis=1,
        ).dropna()
        if len(prices) < self.spread_window:
            return []
        spread = (
            np.log(prices[self.symbol_a])
            - self.analysis.intercept
            - self.analysis.hedge_ratio * np.log(prices[self.symbol_b])
        )
        standard_deviation = float(spread.std(ddof=1))
        if standard_deviation == 0:
            return []
        z_score = float((spread.iloc[-1] - spread.mean()) / standard_deviation)
        leg_a_weight = self.gross_weight / (1 + abs(self.analysis.hedge_ratio))
        leg_b_weight = -self.analysis.hedge_ratio * leg_a_weight
        if z_score <= -self.entry_z:
            weights = (leg_a_weight, leg_b_weight)
        elif z_score >= self.entry_z:
            weights = (-leg_a_weight, -leg_b_weight)
        elif abs(z_score) <= self.exit_z:
            weights = (0.0, 0.0)
        else:
            return []
        return [
            OrderIntent(self.symbol_a, weights[0], f"pair spread z-score {z_score:.4f}"),
            OrderIntent(self.symbol_b, weights[1], f"pair spread z-score {z_score:.4f}"),
        ]


BUILTIN_STRATEGIES = {
    "sma_crossover": ("SMACrossoverStrategy", "1.0"),
    "momentum": ("MomentumStrategy", "1.0"),
    "mean_reversion": ("MeanReversionStrategy", "1.0"),
    "pairs_trading": ("PairsTradingStrategy", "1.0"),
}


def builtin_strategy(
    identifier: str, parameters: dict[str, Any] | None = None
) -> StrategySpec:
    """Build a worker-loadable spec for a bundled example strategy."""
    if identifier not in BUILTIN_STRATEGIES:
        raise ValueError(
            f"Unknown built-in strategy {identifier!r}; "
            f"choose from {', '.join(sorted(BUILTIN_STRATEGIES))}."
        )
    class_name, version = BUILTIN_STRATEGIES[identifier]
    return StrategySpec(
        identifier=identifier,
        version=version,
        module="quantedge.backtesting.strategies",
        class_name=class_name,
        parameters=dict(parameters or {}),
    )
