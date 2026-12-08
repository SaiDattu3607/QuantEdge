"""Portfolio risk measures based on periodic simple returns."""

import numpy as np
import pandas as pd
from scipy.stats import norm

from quantedge.portfolio._validation import (
    validate_confidence,
    validate_finite_scalar,
    validate_periods,
)
from quantedge.research._validation import align_pair, validate_data
from quantedge.research.capm import stock_beta


def historical_var(returns: pd.Series, confidence: float = 0.95) -> float:
    """Historical loss VaR as the negative lower-tail return quantile."""
    series = _portfolio_returns(returns)
    validate_confidence(confidence)
    return float(-series.quantile(1 - confidence, interpolation="linear"))


def expected_shortfall(returns: pd.Series, confidence: float = 0.95) -> float:
    """Historical expected shortfall (tail loss), including the VaR boundary."""
    series = _portfolio_returns(returns)
    validate_confidence(confidence)
    cutoff = series.quantile(1 - confidence, interpolation="linear")
    tail = series[series <= cutoff]
    return float(-tail.mean())


def parametric_var(returns: pd.Series, confidence: float = 0.95) -> float:
    """Normal-model loss VaR using sample mean and sample standard deviation."""
    series = _portfolio_returns(returns, minimum_observations=2)
    validate_confidence(confidence)
    return float(-(series.mean() + series.std(ddof=1) * norm.ppf(1 - confidence)))


def parametric_expected_shortfall(
    returns: pd.Series, confidence: float = 0.95
) -> float:
    """Normal-model expected shortfall, with a zero-volatility-safe result."""
    series = _portfolio_returns(returns, minimum_observations=2)
    validate_confidence(confidence)
    mean = float(series.mean())
    deviation = float(series.std(ddof=1))
    if deviation == 0:
        return -mean
    tail_probability = 1 - confidence
    z_score = norm.ppf(tail_probability)
    return float(-mean + deviation * norm.pdf(z_score) / tail_probability)


def monte_carlo_var(
    returns: pd.Series,
    confidence: float = 0.95,
    *,
    simulations: int = 100_000,
    random_seed: int | None = None,
) -> float:
    """Bootstrap one-period loss VaR by resampling observed portfolio returns."""
    series = _portfolio_returns(returns)
    validate_confidence(confidence)
    if isinstance(simulations, bool) or not isinstance(simulations, int) or simulations < 1:
        raise ValueError("simulations must be a positive integer.")
    if random_seed is not None and (
        isinstance(random_seed, bool) or not isinstance(random_seed, int)
    ):
        raise TypeError("random_seed must be an integer or None.")
    generator = np.random.default_rng(random_seed)
    samples = generator.choice(series.to_numpy(dtype=float), size=simulations, replace=True)
    return float(-np.quantile(samples, 1 - confidence, method="linear"))


def maximum_drawdown(returns: pd.Series) -> float:
    """Return the worst peak-to-trough drawdown, including initial capital."""
    series = _portfolio_returns(returns)
    wealth = (1 + series).cumprod()
    peaks = np.maximum.accumulate(np.concatenate(([1.0], wealth.to_numpy())))[1:]
    drawdown = wealth.to_numpy() / peaks - 1
    return float(drawdown.min(initial=0.0))


def portfolio_volatility(
    returns: pd.Series, periods_per_year: int = 252
) -> float:
    """Annualize sample standard deviation of periodic portfolio returns."""
    series = _portfolio_returns(returns, minimum_observations=2)
    validate_periods(periods_per_year)
    return float(series.std(ddof=1) * np.sqrt(periods_per_year))


def downside_deviation(
    returns: pd.Series,
    *,
    target_return: float = 0.0,
    periods_per_year: int = 252,
) -> float:
    """Annualize root-mean-square periodic returns below a target."""
    series = _portfolio_returns(returns)
    target = validate_finite_scalar(target_return, "target_return")
    validate_periods(periods_per_year)
    downside = np.minimum(series.to_numpy(dtype=float) - target, 0.0)
    return float(np.sqrt(np.mean(np.square(downside))) * np.sqrt(periods_per_year))


def tracking_error(
    portfolio_returns: pd.Series,
    benchmark_returns: pd.Series,
    periods_per_year: int = 252,
) -> float:
    """Annualized sample standard deviation of aligned active returns."""
    validate_periods(periods_per_year)
    paired = align_pair(
        portfolio_returns, benchmark_returns, "portfolio", "benchmark"
    )
    if len(paired) < 2:
        raise ValueError("At least two aligned returns are required for tracking error.")
    active = paired["portfolio"] - paired["benchmark"]
    return float(active.std(ddof=1) * np.sqrt(periods_per_year))


def portfolio_beta(
    asset_returns: pd.DataFrame,
    weights: pd.Series,
    benchmark_returns: pd.Series,
) -> float:
    """Estimate portfolio beta from weighted returns and supplied benchmark data."""
    from quantedge.portfolio._validation import validate_weights

    named_weights = validate_weights(weights, fully_invested=False, allow_short=True)
    portfolio = _weighted_returns(asset_returns, named_weights)
    return stock_beta(portfolio, benchmark_returns)


def asset_betas(
    asset_returns: pd.DataFrame, benchmark_returns: pd.Series
) -> pd.Series:
    """Estimate each asset's historical beta against supplied benchmark returns."""
    validate_data(asset_returns, "asset_returns", returns=True)
    if not isinstance(asset_returns, pd.DataFrame):
        raise TypeError("asset_returns must be a DataFrame.")
    result: dict[str, float] = {}
    for symbol in asset_returns:
        result[symbol] = stock_beta(asset_returns[symbol], benchmark_returns)
    return pd.Series(result, name="beta", dtype=float)


def capm_expected_returns(
    betas: pd.Series,
    *,
    risk_free_rate: float,
    expected_market_return: float,
) -> pd.Series:
    """Apply CAPM assumptions to caller-supplied asset betas."""
    from quantedge.research.capm import expected_return

    validate_data(betas, "betas")
    market_return = validate_finite_scalar(expected_market_return, "expected_market_return")
    rate = validate_finite_scalar(risk_free_rate, "risk_free_rate")
    output = betas.map(lambda beta: expected_return(rate, float(beta), market_return))
    output.name = "capm_expected_return"
    return output


def portfolio_expected_return(
    weights: pd.Series, expected_returns: pd.Series
) -> float:
    """Calculate the weighted expected return from explicit asset estimates."""
    from quantedge.portfolio._validation import validate_weights

    named_weights = validate_weights(weights, fully_invested=False, allow_short=True)
    validate_data(expected_returns, "expected_returns")
    missing = named_weights.index.difference(expected_returns.index)
    if len(missing):
        raise ValueError(f"Expected returns are missing assets: {list(missing)}")
    estimates = expected_returns.reindex(named_weights.index).to_numpy(dtype=float)
    if not np.isfinite(estimates).all():
        raise ValueError("Expected returns must be finite for weighted assets.")
    return float(named_weights.to_numpy() @ estimates)


def _weighted_returns(asset_returns: pd.DataFrame, weights: pd.Series) -> pd.Series:
    validate_data(asset_returns, "asset_returns", returns=True)
    if not isinstance(asset_returns, pd.DataFrame):
        raise TypeError("asset_returns must be a DataFrame.")
    missing = weights.index.difference(asset_returns.columns)
    if len(missing):
        raise ValueError(f"Returns are missing weighted assets: {list(missing)}")
    selected = asset_returns.loc[:, list(weights.index)]
    return selected.dot(weights).dropna().rename("portfolio")


def _portfolio_returns(
    returns: pd.Series, *, minimum_observations: int = 1
) -> pd.Series:
    validate_data(returns, "returns", returns=True)
    if not isinstance(returns, pd.Series):
        raise TypeError("returns must be a pandas Series.")
    observed = returns.dropna().astype(float)
    if len(observed) < minimum_observations:
        raise ValueError(
            f"At least {minimum_observations} observed returns are required."
        )
    return observed
