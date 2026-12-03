"""Return calculations for price series and simple-return series."""

import numpy as np
import pandas as pd

from quantedge.research._validation import (
    ResearchData,
    validate_data,
    validate_periods_per_year,
    validate_window,
)


def simple_returns(prices: ResearchData, periods: int = 1) -> ResearchData:
    """Calculate simple returns ``P[t] / P[t-periods] - 1``.

    Missing prices remain missing; pandas does not forward-fill observations.
    """
    validate_data(prices, "prices", positive=True)
    validate_window(periods, "periods")
    return prices.pct_change(periods=periods, fill_method=None)


def logarithmic_returns(prices: ResearchData, periods: int = 1) -> ResearchData:
    """Calculate log returns ``log(P[t]) - log(P[t-periods])``."""
    validate_data(prices, "prices", positive=True)
    validate_window(periods, "periods")
    return np.log(prices).diff(periods=periods)


def cumulative_returns(returns: ResearchData) -> ResearchData:
    """Compound simple returns as ``cumprod(1 + r) - 1``.

    Missing return observations are skipped by the cumulative product and stay
    missing at their own timestamps; no return is imputed.
    """
    validate_data(returns, "returns", returns=True)
    return (1 + returns).cumprod(skipna=True) - 1


def annualized_returns(
    returns: ResearchData, periods_per_year: int = 252
) -> float | pd.Series:
    """Geometrically annualize simple returns over observed periods.

    Formula: ``prod(1 + r) ** (periods_per_year / n) - 1``. Missing
    observations are omitted independently for each DataFrame column.
    """
    validate_data(returns, "returns", returns=True)
    validate_periods_per_year(periods_per_year)

    def annualize(series: pd.Series) -> float:
        observed = series.dropna()
        if observed.empty:
            return float("nan")
        growth = float((1 + observed).prod())
        if growth == 0:
            return -1.0
        return float(np.expm1(np.log(growth) * periods_per_year / len(observed)))

    if isinstance(returns, pd.Series):
        return annualize(returns)
    return returns.apply(annualize)


def rolling_returns(prices: ResearchData, window: int = 21) -> ResearchData:
    """Calculate trailing price return over ``window`` observations."""
    validate_data(prices, "prices", positive=True)
    validate_window(window)
    return prices.pct_change(periods=window, fill_method=None)
