"""Portfolio weight validation and basic allocation helpers."""

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from quantedge.portfolio._validation import validate_weights


def equal_weight_portfolio(assets: Sequence[str]) -> pd.Series:
    """Create a fully invested equal-weight portfolio for unique assets."""
    if isinstance(assets, (str, bytes)):
        raise TypeError("assets must be a sequence of asset identifiers, not a string.")
    symbols = list(assets)
    if not symbols:
        raise ValueError("At least one asset is required.")
    if any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols):
        raise ValueError("Asset identifiers must be non-empty strings.")
    if len(set(symbols)) != len(symbols):
        raise ValueError("Asset identifiers must be unique.")
    return pd.Series(1.0 / len(symbols), index=symbols, name="weight")


def user_defined_portfolio(
    weights: pd.Series | Mapping[str, float],
    *,
    max_weight: float | Mapping[str, float] | None = None,
    min_weight: float | Mapping[str, float] | None = None,
    fully_invested: bool = True,
    allow_short: bool = False,
) -> pd.Series:
    """Validate user weights and optional per-asset minimum/maximum bounds."""
    result = validate_weights(
        weights,
        fully_invested=fully_invested,
        allow_short=allow_short,
    )
    for label, bound in (("min_weight", min_weight), ("max_weight", max_weight)):
        if isinstance(bound, Mapping):
            unknown = set(bound).difference(result.index)
            if unknown:
                raise ValueError(
                    f"{label} contains unknown assets: {sorted(map(str, unknown))}"
                )
    for symbol, weight in result.items():
        lower = _bound_for(min_weight, symbol, 0.0 if not allow_short else -np.inf)
        upper = _bound_for(max_weight, symbol, 1.0 if not allow_short else np.inf)
        if lower > upper:
            raise ValueError(f"Minimum weight exceeds maximum weight for {symbol!r}.")
        if not allow_short and (lower < 0 or upper > 1):
            raise ValueError("Long-only weight bounds must be within [0, 1].")
        if weight < lower - 1e-8 or weight > upper + 1e-8:
            raise ValueError(f"Weight for {symbol!r} violates configured bounds.")
    return result


def allocate_capital(
    weights: pd.Series | Mapping[str, float],
    investment_capital: float,
    *,
    allow_short: bool = False,
) -> pd.Series:
    """Convert weights into currency allocation amounts without renormalizing."""
    capital = _finite_capital(investment_capital)
    validated = validate_weights(weights, fully_invested=True, allow_short=allow_short)
    allocation = validated * capital
    allocation.name = "allocation"
    return allocation


def _bound_for(
    bound: float | Mapping[str, float] | None, symbol: str, default: float
) -> float:
    if bound is None:
        return default
    if isinstance(bound, Mapping):
        value = bound.get(symbol, default)
    else:
        value = bound
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float, np.number))
        or not np.isfinite(value)
    ):
        raise ValueError("Weight bounds must be finite real numbers.")
    return float(value)


def _finite_capital(value: float) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float, np.number))
        or not np.isfinite(value)
        or value <= 0
    ):
        raise ValueError("investment_capital must be a finite positive number.")
    return float(value)
