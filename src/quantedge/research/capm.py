"""CAPM calculations based on caller-supplied benchmark and asset returns."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.api as sm

from quantedge.research._validation import (
    align_pair,
    validate_data,
    validate_risk_free_rate,
)
from quantedge.research.returns import simple_returns


@dataclass(frozen=True)
class CAPMRegression:
    """OLS diagnostics for periodic excess asset returns."""

    alpha: float
    beta: float
    r_squared: float
    adjusted_r_squared: float
    alpha_p_value: float
    beta_p_value: float
    alpha_std_error: float
    beta_std_error: float
    observations: int


def market_returns(benchmark_prices: pd.Series, periods: int = 1) -> pd.Series:
    """Calculate simple returns from a supplied benchmark price series.

    Supply an appropriate benchmark series (for example, point-in-time NIFTY
    50 index closes). Benchmark data is not downloaded or hardcoded here.
    """
    if not isinstance(benchmark_prices, pd.Series):
        raise TypeError("benchmark_prices must be a pandas Series.")
    return simple_returns(benchmark_prices, periods=periods).rename("market_return")


def stock_beta(stock_returns: pd.Series, benchmark_returns: pd.Series) -> float:
    """Estimate beta as sample covariance / benchmark sample variance."""
    validate_data(stock_returns, "stock_returns", returns=True)
    validate_data(benchmark_returns, "benchmark_returns", returns=True)
    paired = align_pair(
        stock_returns, benchmark_returns, "stock_return", "market_return"
    )
    if len(paired) < 2:
        raise ValueError("At least two paired returns are required to estimate beta.")
    market_variance = float(paired["market_return"].var(ddof=1))
    if not np.isfinite(market_variance) or market_variance == 0:
        raise ValueError("Benchmark returns must have non-zero variance.")
    return float(
        paired["stock_return"].cov(paired["market_return"]) / market_variance
    )


def capm_regression(
    stock_returns: pd.Series,
    benchmark_returns: pd.Series,
    risk_free_rate: float | pd.Series = 0.0,
) -> CAPMRegression:
    """Fit ``R_stock - Rf = alpha + beta * (R_market - Rf) + error``.

    All rates are periodic decimal returns at the same frequency. Rows are
    inner-aligned by index and observations missing either return or risk-free
    rate are omitted.
    """
    validate_data(stock_returns, "stock_returns", returns=True)
    validate_data(benchmark_returns, "benchmark_returns", returns=True)
    paired = align_pair(
        stock_returns, benchmark_returns, "stock_return", "market_return"
    )
    risk_free = validate_risk_free_rate(risk_free_rate, paired.index)
    paired["risk_free"] = risk_free
    paired = paired.dropna()
    if len(paired) < 3:
        raise ValueError("At least three complete paired observations are required.")

    market_excess = (paired["market_return"] - paired["risk_free"]).rename(
        "market_excess"
    )
    stock_excess = (paired["stock_return"] - paired["risk_free"]).rename(
        "stock_excess"
    )
    if market_excess.var(ddof=1) == 0:
        raise ValueError("Excess benchmark returns must have non-zero variance.")
    fitted = sm.OLS(stock_excess, sm.add_constant(market_excess)).fit()
    return CAPMRegression(
        alpha=float(fitted.params["const"]),
        beta=float(fitted.params[market_excess.name]),
        r_squared=float(fitted.rsquared),
        adjusted_r_squared=float(fitted.rsquared_adj),
        alpha_p_value=float(fitted.pvalues["const"]),
        beta_p_value=float(fitted.pvalues[market_excess.name]),
        alpha_std_error=float(fitted.bse["const"]),
        beta_std_error=float(fitted.bse[market_excess.name]),
        observations=int(fitted.nobs),
    )


def capm_alpha(
    stock_returns: pd.Series,
    benchmark_returns: pd.Series,
    risk_free_rate: float | pd.Series = 0.0,
) -> float:
    """Return regression intercept alpha at the input return frequency."""
    return capm_regression(
        stock_returns, benchmark_returns, risk_free_rate
    ).alpha


def expected_return(
    risk_free_rate: float,
    beta: float,
    expected_market_return: float,
) -> float:
    """Calculate CAPM expected return ``Rf + beta * (E[Rm] - Rf)``."""
    values = (risk_free_rate, beta, expected_market_return)
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float, np.number))
        or not np.isfinite(value)
        for value in values
    ):
        raise ValueError("CAPM inputs must be finite decimal numbers.")
    return float(risk_free_rate + beta * (expected_market_return - risk_free_rate))
