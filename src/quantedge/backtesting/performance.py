"""Performance metrics with explicit periodic-return annualization."""

from typing import Any

import numpy as np
import pandas as pd


class PerformanceAnalyzer:
    """Compute equity, risk, trade, and benchmark performance summaries."""

    def __init__(
        self,
        *,
        initial_capital: float,
        periods_per_year: int = 252,
        risk_free_rate: float = 0.0,
    ) -> None:
        self.initial_capital = initial_capital
        self.periods_per_year = periods_per_year
        self.risk_free_rate = risk_free_rate

    def analyze(
        self, equity_curve: pd.Series, trades: pd.DataFrame
    ) -> dict[str, Any]:
        """Return metrics for the account and its closed realized trades."""
        if equity_curve.empty:
            raise ValueError("Cannot analyze an empty equity curve.")
        equity = equity_curve.astype(float).sort_index()
        daily_returns = equity.pct_change(fill_method=None)
        daily_returns.iloc[0] = equity.iloc[0] / self.initial_capital - 1
        observed = daily_returns.dropna()
        total_return = float(equity.iloc[-1] / self.initial_capital - 1)
        if equity.iloc[-1] < 0:
            cagr = float("nan")
        elif equity.iloc[-1] == 0:
            cagr = -1.0
        else:
            cagr = float(
                (equity.iloc[-1] / self.initial_capital)
                ** (self.periods_per_year / len(equity))
                - 1
            )
        volatility = (
            float(observed.std(ddof=1) * np.sqrt(self.periods_per_year))
            if len(observed) > 1
            else float("nan")
        )
        periodic_risk_free_rate = (
            (1 + self.risk_free_rate) ** (1 / self.periods_per_year) - 1
        )
        excess = observed - periodic_risk_free_rate
        excess_std = float(excess.std(ddof=1)) if len(excess) > 1 else float("nan")
        sharpe = (
            float(excess.mean() / excess_std * np.sqrt(self.periods_per_year))
            if np.isfinite(excess_std) and excess_std > 0
            else float("nan")
        )
        downside_deviation = float(
            np.sqrt(np.square(np.minimum(excess.to_numpy(), 0.0)).mean())
        )
        sortino = (
            float(excess.mean() / downside_deviation * np.sqrt(self.periods_per_year))
            if downside_deviation > 0
            else float("nan")
        )
        peaks = equity.cummax().clip(lower=self.initial_capital)
        drawdown = equity / peaks - 1
        realized = (
            trades["realized_pnl"].astype(float)
            if not trades.empty and "realized_pnl" in trades
            else pd.Series(dtype=float)
        )
        wins = realized[realized > 0]
        losses = realized[realized < 0]
        profit_factor = (
            float(wins.sum() / abs(losses.sum()))
            if not losses.empty
            else (float("inf") if not wins.empty else float("nan"))
        )
        return {
            "total_return": total_return,
            "cagr": cagr,
            "annualized_volatility": volatility,
            "sharpe_ratio": sharpe,
            "sortino_ratio": sortino,
            "maximum_drawdown": float(drawdown.min()),
            "win_rate": (
                float((realized > 0).mean()) if not realized.empty else float("nan")
            ),
            "profit_factor": profit_factor,
            "number_of_trades": int(len(realized)),
        }

    def benchmark_curve(self, benchmark_prices: pd.Series, index: pd.Index) -> pd.Series:
        """Normalize an external benchmark price series to initial capital."""
        if not isinstance(benchmark_prices, pd.Series):
            raise TypeError("benchmark_prices must be a pandas Series.")
        benchmark = benchmark_prices.reindex(index).dropna()
        if benchmark.empty:
            raise ValueError("Benchmark has no observations within the backtest range.")
        if (benchmark <= 0).any() or not np.isfinite(benchmark.to_numpy()).all():
            raise ValueError("Benchmark prices must be finite and positive.")
        result = self.initial_capital * benchmark / benchmark.iloc[0]
        result.name = "benchmark_equity"
        return result
