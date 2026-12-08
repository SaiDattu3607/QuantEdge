"""Non-destructive validation of daily market observations."""

from dataclasses import dataclass
from math import isfinite
from typing import Literal

import pandas as pd
from pandas.api.types import is_datetime64_any_dtype, is_numeric_dtype
import numpy as np


REQUIRED_COLUMNS = (
    "date",
    "symbol",
    "exchange",
    "timeframe",
    "open",
    "high",
    "low",
    "close",
    "adj_close",
    "volume",
)
PRICE_COLUMNS = ("open", "high", "low", "close", "adj_close")


@dataclass(frozen=True)
class ValidationIssue:
    """One detected data-quality issue; no observation is removed."""

    code: str
    message: str
    severity: Literal["error", "warning"] = "error"
    rows: tuple[int, ...] = ()


@dataclass(frozen=True)
class ValidationReport:
    """Collection of validation findings for a DataFrame."""

    issues: tuple[ValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "error")

    @property
    def warnings(self) -> tuple[ValidationIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "warning")

    def __str__(self) -> str:
        if not self.issues:
            return "Market data passed validation."
        return "; ".join(
            f"{issue.severity}: {issue.code}: {issue.message}"
            for issue in self.issues
        )


def validate_market_data(
    data: pd.DataFrame, *, max_price_change: float = 0.50
) -> ValidationReport:
    """Validate standardized daily data without dropping or filling rows."""
    if not isfinite(max_price_change) or max_price_change < 0:
        raise ValueError("max_price_change must be a finite non-negative value.")
    issues: list[ValidationIssue] = []
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in data]
    if missing_columns:
        issues.append(
            ValidationIssue(
                "missing_columns",
                f"Required columns are missing: {', '.join(missing_columns)}",
            )
        )
        return ValidationReport(tuple(issues))
    if data.empty:
        return ValidationReport(
            (ValidationIssue("empty_data", "No market observations were returned."),)
        )

    if not is_datetime64_any_dtype(data["date"]):
        issues.append(
            ValidationIssue(
                "invalid_dtype",
                f"Column 'date' must have a datetime dtype, not {data['date'].dtype}.",
            )
        )

    missing_rows = tuple(
        int(position)
        for position, present in enumerate(
            data.loc[:, REQUIRED_COLUMNS].notna().all(axis=1).to_numpy()
        )
        if not present
    )
    if missing_rows:
        issues.append(
            ValidationIssue(
                "missing_values",
                f"{len(missing_rows)} row(s) contain null required values.",
                rows=missing_rows,
            )
        )

    invalid_dates = tuple(
        int(position)
        for position, present in enumerate(pd.to_datetime(data["date"], errors="coerce").notna())
        if not present
    )
    if invalid_dates:
        issues.append(
            ValidationIssue(
                "invalid_dates",
                f"{len(invalid_dates)} row(s) have invalid timestamps.",
                rows=invalid_dates,
            )
        )

    duplicated = data["date"].duplicated(keep=False)
    if duplicated.any():
        issues.append(
            ValidationIssue(
                "duplicate_timestamps",
                f"{int(duplicated.sum())} row(s) have duplicate daily timestamps.",
                rows=_row_positions(duplicated),
            )
        )

    numeric_columns = (*PRICE_COLUMNS, "volume")
    for column in numeric_columns:
        if (
            not is_numeric_dtype(data[column])
            or pd.api.types.is_bool_dtype(data[column])
            or pd.api.types.is_complex_dtype(data[column])
        ):
            issues.append(
                ValidationIssue(
                    "invalid_dtype",
                    f"Column {column!r} must have a numeric dtype, "
                    f"not {data[column].dtype}.",
                )
            )
            continue
        values = data[column].to_numpy(dtype=float, na_value=np.nan)
        non_finite = ~np.isfinite(values) & data[column].notna().to_numpy()
        if non_finite.any():
            issues.append(
                ValidationIssue(
                    "non_finite_values",
                    f"Column {column!r} contains non-finite numeric values.",
                    rows=tuple(
                        position
                        for position, invalid in enumerate(non_finite)
                        if invalid
                    ),
                )
            )
        if column in PRICE_COLUMNS:
            invalid_prices = data[column].notna() & (data[column] <= 0)
            if invalid_prices.any():
                issues.append(
                    ValidationIssue(
                        "invalid_prices",
                        f"Column {column!r} contains non-positive prices.",
                        rows=_row_positions(invalid_prices),
                    )
                )
        else:
            invalid_volume = data[column].notna() & (
                (data[column] < 0) | (data[column] % 1 != 0)
            )
            if invalid_volume.any():
                issues.append(
                    ValidationIssue(
                        "invalid_volume",
                        "Volume must contain non-negative whole-number share counts.",
                        rows=_row_positions(invalid_volume),
                    )
                )

    if all(is_numeric_dtype(data[column]) for column in PRICE_COLUMNS):
        logical_bars = (
            (data["high"] < data[["open", "close", "low"]].max(axis=1))
            | (data["low"] > data[["open", "close", "high"]].min(axis=1))
        )
        if logical_bars.any():
            issues.append(
                ValidationIssue(
                    "invalid_ohlc_relationship",
                    "One or more bars violate high >= open/close/low >= low.",
                    rows=_row_positions(logical_bars),
                )
            )

    if is_numeric_dtype(data["adj_close"]) and is_numeric_dtype(data["close"]):
        movement_series = data["adj_close"].where(
            data["adj_close"].notna(), data["close"]
        )
        movements = movement_series.pct_change(fill_method=None).abs()
        unusual = movements > max_price_change
        if unusual.any():
            issues.append(
                ValidationIssue(
                    "unexpected_price_movement",
                    f"{int(unusual.sum())} adjusted daily close movement(s) exceed "
                    f"{max_price_change:.0%}; review rather than auto-correct.",
                    severity="warning",
                    rows=tuple(int(index) for index in data.index[unusual]),
                )
            )
    return ValidationReport(tuple(issues))


def _row_positions(mask: pd.Series) -> tuple[int, ...]:
    return tuple(
        position
        for position, selected in enumerate(mask.to_numpy())
        if selected
    )
