"""Historical and rolling return volatility."""

import numpy as np
import pandas as pd

from quantedge.research._validation import (
    ResearchData,
    validate_data,
    validate_periods_per_year,
    validate_window,
)


def historical_volatility(returns: ResearchData) -> float | pd.Series:
    """Return sample standard deviation of periodic simple returns."""
    validate_data(returns, "returns", returns=True)
    return returns.std(ddof=1)


def annualized_volatility(
    returns: ResearchData, periods_per_year: int = 252
) -> float | pd.Series:
    """Annualize sample standard deviation by ``sqrt(periods_per_year)``."""
    validate_periods_per_year(periods_per_year)
    return historical_volatility(returns) * np.sqrt(periods_per_year)


def rolling_volatility(
    returns: ResearchData, window: int = 21, periods_per_year: int | None = 252
) -> ResearchData:
    """Compute trailing sample volatility, annualized when requested.

    Results require ``window`` valid observations; windows are trailing and
    therefore never include future values.
    """
    validate_data(returns, "returns", returns=True)
    validate_window(window)
    rolling = returns.rolling(window=window, min_periods=window).std(ddof=1)
    if periods_per_year is not None:
        validate_periods_per_year(periods_per_year)
        rolling = rolling * np.sqrt(periods_per_year)
    return rolling


def compare_volatility(
    returns: pd.DataFrame, periods_per_year: int = 252
) -> pd.DataFrame:
    """Compare per-symbol historical and annualized sample volatility."""
    validate_data(returns, "returns", returns=True)
    validate_periods_per_year(periods_per_year)
    return pd.DataFrame(
        {
            "historical_volatility": returns.std(ddof=1),
            "annualized_volatility": returns.std(ddof=1) * np.sqrt(periods_per_year),
        }
    )
