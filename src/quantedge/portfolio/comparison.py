"""In-sample comparison of simple, optimized, and caller-supplied benchmark portfolios."""

from dataclasses import dataclass

import pandas as pd

from quantedge.portfolio.construction import equal_weight_portfolio
from quantedge.portfolio.optimization import (
    PortfolioConstraints,
    maximum_sharpe_portfolio,
    minimum_variance_portfolio,
)
from quantedge.portfolio.risk import (
    expected_shortfall,
    historical_var,
    maximum_drawdown,
    portfolio_volatility,
    tracking_error,
    asset_betas,
)
from quantedge.portfolio._validation import validate_asset_returns, validate_confidence
from quantedge.research._validation import align_pair, validate_data


@dataclass(frozen=True)
class PortfolioComparison:
    """Weights and comparable estimates for strategies and a supplied benchmark."""

    weights: pd.DataFrame
    metrics: pd.DataFrame


def compare_portfolios(
    asset_returns: pd.DataFrame,
    benchmark_returns: pd.Series,
    *,
    constraints: PortfolioConstraints | None = None,
    risk_free_rate: float = 0.0,
    confidence: float = 0.95,
    periods_per_year: int = 252,
) -> PortfolioComparison:
    """Compare equal-weight, minimum-variance, max-Sharpe, and benchmark returns.

    Optimizer estimates and comparison metrics are calculated on the supplied
    historical sample (in-sample). The benchmark series is caller-supplied;
    no index data is downloaded or assumed.
    """
    validate_confidence(confidence)
    if not isinstance(benchmark_returns, pd.Series):
        raise TypeError("benchmark_returns must be a pandas Series.")
    validate_data(benchmark_returns, "benchmark_returns", returns=True)
    complete = validate_asset_returns(asset_returns)
    selected_constraints = constraints or PortfolioConstraints()
    minimum = minimum_variance_portfolio(
        complete,
        constraints=selected_constraints,
        periods_per_year=periods_per_year,
    )
    maximum = maximum_sharpe_portfolio(
        complete,
        constraints=selected_constraints,
        periods_per_year=periods_per_year,
        risk_free_rate=risk_free_rate,
    )
    allocations = {
        "equal_weight": equal_weight_portfolio(list(complete.columns)),
        "minimum_variance": minimum.weights,
        "maximum_sharpe": maximum.weights,
    }

    paired_index = complete.index.intersection(benchmark_returns.dropna().index)
    if len(paired_index) < 2:
        raise ValueError("At least two common asset and benchmark returns are required.")
    sample = complete.loc[paired_index]
    benchmark = benchmark_returns.loc[paired_index].astype(float)
    metrics: dict[str, dict[str, float]] = {}
    for label, weights in allocations.items():
        portfolio = sample.dot(weights).rename(label)
        paired = align_pair(portfolio, benchmark, label, "benchmark")
        series = paired[label]
        volatility = portfolio_volatility(series, periods_per_year)
        annual_return = float(series.mean() * periods_per_year)
        metrics[label] = _metric_row(
            series,
            benchmark,
            annual_return,
            volatility,
            risk_free_rate,
            confidence,
            periods_per_year,
        )

    benchmark_metric = _metric_row(
        benchmark,
        benchmark,
        float(benchmark.mean() * periods_per_year),
        portfolio_volatility(benchmark, periods_per_year),
        risk_free_rate,
        confidence,
        periods_per_year,
    )
    metrics["nifty_50_benchmark"] = benchmark_metric
    all_weights = pd.DataFrame.from_dict(allocations, orient="index")
    all_weights.loc["nifty_50_benchmark"] = float("nan")
    all_weights.index.name = "portfolio"
    metric_frame = pd.DataFrame.from_dict(metrics, orient="index")
    metric_frame.index.name = "portfolio"
    return PortfolioComparison(all_weights, metric_frame)


def _metric_row(
    portfolio: pd.Series,
    benchmark: pd.Series,
    annual_return: float,
    volatility: float,
    risk_free_rate: float,
    confidence: float,
    periods_per_year: int,
) -> dict[str, float]:
    excess = annual_return - risk_free_rate
    return {
        "annualized_arithmetic_return": annual_return,
        "annualized_volatility": volatility,
        "sharpe_ratio": (
            excess / volatility if volatility > 1e-12 else float("nan")
        ),
        "historical_var": historical_var(portfolio, confidence),
        "historical_expected_shortfall": expected_shortfall(
            portfolio, confidence
        ),
        "maximum_drawdown": maximum_drawdown(portfolio),
        "tracking_error": tracking_error(portfolio, benchmark, periods_per_year),
        "beta": float(asset_betas(portfolio.to_frame(), benchmark).iloc[0]),
    }
