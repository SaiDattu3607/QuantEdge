"""Shared validation for research time-series inputs."""

from typing import TypeAlias

import numpy as np
import pandas as pd

ResearchData: TypeAlias = pd.Series | pd.DataFrame


def validate_data(
    data: ResearchData,
    name: str,
    *,
    positive: bool = False,
    returns: bool = False,
) -> None:
    """Check numeric, ordered input while allowing missing observations."""
    if not isinstance(data, (pd.Series, pd.DataFrame)):
        raise TypeError(f"{name} must be a pandas Series or DataFrame.")
    if data.empty:
        raise ValueError(f"{name} cannot be empty.")
    if not data.index.is_monotonic_increasing:
        raise ValueError(f"{name} index must be sorted in ascending order.")
    if not data.index.is_unique:
        raise ValueError(f"{name} index must not contain duplicates.")
    if isinstance(data, pd.DataFrame) and (
        not data.columns.is_unique or len(data.columns) == 0
    ):
        raise ValueError(f"{name} columns must be non-empty and unique.")

    columns = data.items() if isinstance(data, pd.DataFrame) else [(data.name, data)]
    for column, values in columns:
        if (
            not pd.api.types.is_numeric_dtype(values.dtype)
            or pd.api.types.is_complex_dtype(values.dtype)
        ):
            raise TypeError(f"{name} column {column!r} must be real numeric data.")
        observed = values.dropna()
        if not np.isfinite(observed.to_numpy(dtype=float)).all():
            raise ValueError(f"{name} column {column!r} contains non-finite values.")
        if positive and (observed <= 0).any():
            raise ValueError(f"{name} column {column!r} must be strictly positive.")
        if returns and (observed < -1).any():
            raise ValueError(
                f"{name} column {column!r} contains a return below -100%."
            )


def validate_window(window: int, name: str = "window") -> None:
    """Require a positive integer window (excluding booleans)."""
    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise ValueError(f"{name} must be a positive integer.")


def validate_periods_per_year(periods_per_year: int) -> None:
    """Require a positive annualization factor."""
    validate_window(periods_per_year, "periods_per_year")


def align_pair(
    first: pd.Series,
    second: pd.Series,
    first_name: str,
    second_name: str,
) -> pd.DataFrame:
    """Align two time series by index and remove incomplete paired observations."""
    validate_data(first, first_name)
    validate_data(second, second_name)
    if not first.index.is_unique or not second.index.is_unique:
        raise ValueError("Input indexes must be unique to align observations.")
    paired = pd.concat(
        [first.rename(first_name), second.rename(second_name)], axis=1, join="inner"
    ).dropna()
    if paired.empty:
        raise ValueError("Inputs have no overlapping non-missing observations.")
    return paired


def validate_risk_free_rate(
    risk_free_rate: float | pd.Series,
    index: pd.Index,
    *,
    name: str = "risk_free_rate",
) -> pd.Series:
    """Return a periodic risk-free-rate series aligned to an observation index."""
    if isinstance(risk_free_rate, pd.Series):
        validate_data(risk_free_rate, name)
        rate = risk_free_rate.reindex(index)
    else:
        if (
            isinstance(risk_free_rate, bool)
            or not isinstance(risk_free_rate, (int, float, np.number))
            or not np.isfinite(risk_free_rate)
        ):
            raise ValueError(f"{name} must be a finite decimal rate.")
        rate = pd.Series(float(risk_free_rate), index=index, name=name)
    if not np.isfinite(rate.dropna().to_numpy(dtype=float)).all():
        raise ValueError(f"{name} must contain finite values.")
    return rate
