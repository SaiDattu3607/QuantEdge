"""Provider-independent data normalization and price adjustment."""

from collections.abc import Mapping

import pandas as pd

from quantedge.data.symbols import normalize_symbol


_COLUMN_ALIASES: Mapping[str, str] = {
    "date": "date",
    "datetime": "date",
    "open": "open",
    "high": "high",
    "low": "low",
    "close": "close",
    "adj close": "adj_close",
    "adj_close": "adj_close",
    "adjusted close": "adj_close",
    "volume": "volume",
}
_RAW_COLUMNS = ("date", "symbol", "exchange", "timeframe", "open", "high", "low",
                "close", "adj_close", "volume")
_PRICE_COLUMNS = ("open", "high", "low", "close", "adj_close")


def normalize_raw_data(
    data: pd.DataFrame,
    symbol: str,
    *,
    exchange: str = "NSE",
    timeframe: str = "1d",
) -> pd.DataFrame:
    """Standardize provider column names and identifiers, retaining all rows."""
    canonical_symbol = normalize_symbol(symbol)
    result = data.copy()
    if isinstance(result.columns, pd.MultiIndex):
        result.columns = [
            next(
                (
                    str(part)
                    for part in column
                    if str(part).strip().lower() in _COLUMN_ALIASES
                ),
                str(column[-1]),
            )
            for column in result.columns
        ]
    else:
        result.columns = [str(column) for column in result.columns]

    rename = {
        column: _COLUMN_ALIASES[column.strip().lower()]
        for column in result.columns
        if column.strip().lower() in _COLUMN_ALIASES
    }
    result = result.rename(columns=rename)
    if "date" not in result.columns:
        result.index.name = "date"
        result = result.reset_index()
        if result.columns[0] != "date":
            result = result.rename(columns={result.columns[0]: "date"})
    if "date" not in result:
        raise ValueError("Provider data must include a date index or date column.")
    missing = [
        column
        for column in ("open", "high", "low", "close", "adj_close", "volume")
        if column not in result
    ]
    if missing:
        raise ValueError(
            f"Provider data is missing required market columns: {', '.join(missing)}"
        )

    dates = pd.to_datetime(result["date"], errors="coerce")
    if isinstance(dates.dtype, pd.DatetimeTZDtype):
        dates = dates.dt.tz_localize(None)
    result["date"] = dates.dt.normalize()
    result["symbol"] = canonical_symbol
    result["exchange"] = exchange.upper()
    result["timeframe"] = timeframe
    return result.loc[:, list(_RAW_COLUMNS)].reset_index(drop=True)


def process_market_data(raw_data: pd.DataFrame) -> pd.DataFrame:
    """Add split/dividend adjusted OHLC prices without changing raw prices."""
    result = raw_data.copy()
    for column in (*_PRICE_COLUMNS, "volume"):
        result[column] = pd.to_numeric(result[column], errors="coerce")

    result["adjustment_factor"] = result["adj_close"] / result["close"]
    result["adjusted_open"] = result["open"] * result["adjustment_factor"]
    result["adjusted_high"] = result["high"] * result["adjustment_factor"]
    result["adjusted_low"] = result["low"] * result["adjustment_factor"]
    result["adjusted_close"] = result["adj_close"]
    result = result.sort_values(["date", "symbol"], kind="stable").reset_index(drop=True)
    ordered = [
        "date",
        "symbol",
        "exchange",
        "timeframe",
        "open",
        "high",
        "low",
        "close",
        "adj_close",
        "adjustment_factor",
        "adjusted_open",
        "adjusted_high",
        "adjusted_low",
        "adjusted_close",
        "volume",
    ]
    return result.loc[:, ordered]
