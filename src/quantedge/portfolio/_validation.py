"""Input checks and shared numerical helpers for portfolio calculations."""

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from quantedge.research._validation import validate_data, validate_periods_per_year


def validate_asset_returns(returns: pd.DataFrame, *, minimum_rows: int = 2) -> pd.DataFrame:
    """Return a copy of listwise-complete returns suitable for estimation."""
    validate_data(returns, "returns", returns=True)
    if not isinstance(returns, pd.DataFrame):
        raise TypeError("returns must be a pandas DataFrame.")
    if len(returns.columns) < 1:
        raise ValueError("returns must contain at least one asset.")
    if any(not isinstance(symbol, str) or not symbol.strip() for symbol in returns.columns):
        raise ValueError("Return columns must be non-empty string asset identifiers.")
    complete = returns.dropna(how="any").astype(float)
    if len(complete) < minimum_rows:
        raise ValueError(
            f"At least {minimum_rows} complete return observations are required."
        )
    return complete


def validate_weights(
    weights: pd.Series | Mapping[str, float],
    *,
    fully_invested: bool = True,
    allow_short: bool = False,
    tolerance: float = 1e-8,
) -> pd.Series:
    """Validate a named weight vector without silently renormalizing it."""
    if isinstance(weights, pd.Series):
        result = weights.copy()
    elif isinstance(weights, Mapping):
        result = pd.Series(dict(weights), dtype=float)
    else:
        raise TypeError("weights must be a pandas Series or mapping.")
    if result.empty:
        raise ValueError("weights cannot be empty.")
    if not result.index.is_unique:
        raise ValueError("Weight asset identifiers must be unique.")
    if any(not isinstance(symbol, str) or not symbol.strip() for symbol in result.index):
        raise ValueError("Weight indexes must be non-empty string asset identifiers.")
    if not pd.api.types.is_numeric_dtype(result.dtype):
        raise TypeError("Portfolio weights must be numeric.")
    values = result.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Portfolio weights must be finite.")
    if not allow_short and (values < -tolerance).any():
        raise ValueError("Negative portfolio weights require allow_short=True.")
    if fully_invested and not np.isclose(values.sum(), 1.0, atol=tolerance, rtol=0):
        raise ValueError("Fully invested portfolio weights must sum to one.")
    result = result.astype(float)
    result.name = "weight"
    return result


def expand_bound(
    value: float | Mapping[str, float] | None,
    assets: Sequence[str],
    default: float,
    name: str,
) -> list[float]:
    """Expand scalar or per-asset bounds into asset order."""
    if value is None:
        return [default] * len(assets)
    if isinstance(value, Mapping):
        unknown = set(value).difference(assets)
        if unknown:
            raise ValueError(
                f"{name} contains unknown assets: {sorted(map(str, unknown))}"
            )
        result = [
            _bound_value(value.get(asset, default), name)
            for asset in assets
        ]
    else:
        result = [_bound_value(value, name)] * len(assets)
    if not np.isfinite(result).all():
        raise ValueError(f"{name} values must be finite.")
    return result


def _bound_value(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
        raise TypeError(f"{name} values must be real numbers.")
    return float(value)


def validate_confidence(confidence: float) -> None:
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float, np.number))
        or not np.isfinite(confidence)
        or not 0 < confidence < 1
    ):
        raise ValueError("confidence must be a finite number in (0, 1).")


def validate_periods(periods_per_year: int) -> None:
    validate_periods_per_year(periods_per_year)


def validate_finite_scalar(value: float, name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float, np.number))
        or not np.isfinite(value)
    ):
        raise ValueError(f"{name} must be a finite real number.")
    return float(value)
