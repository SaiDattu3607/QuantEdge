"""Correlation, covariance, and heatmap-ready data."""

import pandas as pd
import numpy as np

from quantedge.research._validation import validate_data, validate_window


def pearson_correlation(returns: pd.DataFrame, min_periods: int = 2) -> pd.DataFrame:
    """Return pairwise-complete Pearson correlations between asset returns."""
    validate_data(returns, "returns", returns=True)
    validate_window(min_periods, "min_periods")
    return returns.corr(method="pearson", min_periods=min_periods)


def spearman_correlation(returns: pd.DataFrame, min_periods: int = 2) -> pd.DataFrame:
    """Return pairwise-complete Spearman rank correlations."""
    validate_data(returns, "returns", returns=True)
    validate_window(min_periods, "min_periods")
    return returns.corr(method="spearman", min_periods=min_periods)


def covariance_matrix(returns: pd.DataFrame, min_periods: int = 2) -> pd.DataFrame:
    """Return pairwise sample covariance matrix of periodic returns."""
    validate_data(returns, "returns", returns=True)
    validate_window(min_periods, "min_periods")
    return returns.cov(min_periods=min_periods, ddof=1)


def rolling_correlation(
    returns: pd.DataFrame,
    first_symbol: str,
    second_symbol: str,
    window: int = 60,
) -> pd.Series:
    """Return trailing Pearson correlation for two columns."""
    validate_data(returns, "returns", returns=True)
    validate_window(window)
    for symbol in (first_symbol, second_symbol):
        if symbol not in returns.columns:
            raise KeyError(f"Unknown return column: {symbol!r}")
    result = returns[first_symbol].rolling(window, min_periods=window).corr(
        returns[second_symbol]
    )
    result.name = f"{first_symbol}_{second_symbol}_correlation"
    return result


def correlation_heatmap_data(correlation: pd.DataFrame) -> pd.DataFrame:
    """Convert a square correlation matrix to symbol-pair/value rows."""
    if not isinstance(correlation, pd.DataFrame) or correlation.empty:
        raise ValueError("correlation must be a non-empty DataFrame.")
    if correlation.shape[0] != correlation.shape[1]:
        raise ValueError("correlation must be square.")
    if not correlation.index.equals(correlation.columns):
        raise ValueError("correlation row and column labels must match.")
    symbols = correlation.index.to_numpy()
    return pd.DataFrame(
        {
            "symbol_1": np.repeat(symbols, len(symbols)),
            "symbol_2": np.tile(symbols, len(symbols)),
            "correlation": correlation.to_numpy().reshape(-1),
        }
    )
