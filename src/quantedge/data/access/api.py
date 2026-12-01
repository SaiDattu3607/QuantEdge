"""Reusable local data-access functions."""

from datetime import date
from typing import Iterable

import pandas as pd

from quantedge.data.exceptions import DataNotAvailableError
from quantedge.data.storage.base import DataStorage
from quantedge.data.storage.local import FileDataStorage
from quantedge.data.symbols import SUPPORTED_SYMBOLS, normalize_symbol


def get_stock_data(
    symbol: str,
    start_date: date,
    end_date: date,
    *,
    storage: DataStorage | None = None,
) -> pd.DataFrame:
    """Read processed stock data for an inclusive date range."""
    _validate_date_range(start_date, end_date)
    canonical = normalize_symbol(symbol)
    selected_storage = storage or FileDataStorage()
    data = selected_storage.read_processed(canonical)
    if data is None:
        raise DataNotAvailableError(
            f"No processed historical data is available for {canonical}."
        )
    dates = pd.to_datetime(data["date"])
    mask = (dates.dt.date >= start_date) & (dates.dt.date <= end_date)
    return data.loc[mask].sort_values("date", kind="stable").reset_index(drop=True)


def get_multiple_stocks(
    symbols: Iterable[str],
    start_date: date,
    end_date: date,
    *,
    storage: DataStorage | None = None,
) -> pd.DataFrame:
    """Read and concatenate processed data for multiple NSE symbols."""
    requested = [normalize_symbol(symbol) for symbol in symbols]
    if not requested:
        raise ValueError("At least one stock symbol must be provided.")
    frames = [
        get_stock_data(
            symbol,
            start_date,
            end_date,
            storage=storage,
        )
        for symbol in dict.fromkeys(requested)
    ]
    return pd.concat(frames, ignore_index=True).sort_values(
        ["date", "symbol"], kind="stable"
    ).reset_index(drop=True)


def get_available_stocks(*, storage: DataStorage | None = None) -> list[str]:
    """Return supported tickers with processed data in the configured store."""
    selected_storage = storage or FileDataStorage()
    available = set(selected_storage.list_processed_symbols())
    return [symbol for symbol in SUPPORTED_SYMBOLS if symbol in available]


def get_latest_available_date(
    symbol: str, *, storage: DataStorage | None = None
) -> date | None:
    """Return the latest stored trading date, or None when no rows are stored."""
    canonical = normalize_symbol(symbol)
    data = (storage or FileDataStorage()).read_processed(canonical)
    if data is None or data.empty:
        return None
    dates = pd.to_datetime(data["date"], errors="coerce").dropna()
    if dates.empty:
        return None
    return dates.max().date()


def _validate_date_range(start_date: date, end_date: date) -> None:
    if not isinstance(start_date, date) or not isinstance(end_date, date):
        raise TypeError("start_date and end_date must be datetime.date values.")
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date.")
