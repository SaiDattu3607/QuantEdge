"""Basic return factors; all signals use only information available by date t."""

import numpy as np
import pandas as pd

from quantedge.research._validation import (
    ResearchData,
    validate_data,
    validate_window,
    validate_risk_free_rate,
)
from quantedge.research.capm import market_returns


def momentum_factor(
    prices: ResearchData,
    lookback: int = 252,
    skip_recent: int = 21,
) -> ResearchData:
    """Calculate trailing momentum, excluding the most recent ``skip_recent`` bars.

    At date ``t`` this compares the close at ``t - skip_recent`` with the close
    ``lookback`` observations before it. This is a signal only, not a future
    return. Apply a one-period execution lag before using it in a backtest.
    """
    validate_data(prices, "prices", positive=True)
    validate_window(lookback, "lookback")
    if isinstance(skip_recent, bool) or not isinstance(skip_recent, int) or skip_recent < 0:
        raise ValueError("skip_recent must be a non-negative integer.")
    return prices.shift(skip_recent).pct_change(
        periods=lookback, fill_method=None
    )


def market_factor(
    benchmark_prices: pd.Series,
    risk_free_rate: float | pd.Series = 0.0,
) -> pd.Series:
    """Return benchmark excess returns (market return minus periodic risk-free).

    The benchmark and risk-free series must be supplied by the caller at a
    matching frequency. A scalar risk-free rate is interpreted as per-period.
    """
    returns = market_returns(benchmark_prices)
    risk_free = validate_risk_free_rate(risk_free_rate, returns.index)
    result = returns - risk_free
    result.name = "market_excess_return"
    return result


def size_factor(
    returns: pd.DataFrame,
    market_capitalizations: pd.DataFrame,
) -> pd.Series:
    """Compute equal-weight small-minus-big returns using lagged market caps.

    Market capitalizations must be point-in-time data with matching asset
    columns. Capitalizations are shifted one observation before portfolio
    assignment to avoid same-close look-ahead. For each date, assets at or
    below the median lagged capitalization form the small group; larger assets
    form the big group. Dates lacking either group return NaN.
    """
    validate_data(returns, "returns", returns=True)
    validate_data(market_capitalizations, "market_capitalizations", positive=True)
    if len(returns.columns.intersection(market_capitalizations.columns)) < 2:
        raise ValueError("At least two matching assets are required for a size factor.")

    caps = market_capitalizations.reindex(
        index=returns.index, columns=returns.columns
    ).shift(1)
    small_minus_big = pd.Series(np.nan, index=returns.index, name="size_factor")
    for timestamp in returns.index:
        cap_row = caps.loc[timestamp].dropna()
        eligible = returns.loc[timestamp].reindex(cap_row.index).dropna()
        cap_row = cap_row.reindex(eligible.index)
        if len(eligible) < 2:
            continue
        median_cap = cap_row.median()
        small = eligible[cap_row <= median_cap]
        big = eligible[cap_row > median_cap]
        if not small.empty and not big.empty:
            small_minus_big.loc[timestamp] = small.mean() - big.mean()
    return small_minus_big
