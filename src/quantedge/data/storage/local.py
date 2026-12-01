"""CSV and Parquet file storage for daily NSE market data."""

import os
from datetime import date
from pathlib import Path

import pandas as pd

from quantedge.data.symbols import normalize_symbol


class FileDataStorage:
    """Store immutable raw request snapshots and canonical Parquet datasets."""

    def __init__(self, root: str | Path | None = None) -> None:
        configured_root = root or os.environ.get("QUANTEDGE_DATA_DIR")
        self.root = (
            Path(configured_root)
            if configured_root is not None
            else Path(__file__).resolve().parents[4] / "data"
        )

    def find_raw_covering(
        self, symbol: str, start_date: date, end_date: date
    ) -> pd.DataFrame | None:
        symbol = normalize_symbol(symbol)
        directory = self.root / "raw" / "NSE" / symbol / "1d"
        if not directory.exists():
            return None
        for path in sorted(directory.glob("*.csv")):
            try:
                cached_start, cached_end = _parse_range(path.stem)
            except ValueError:
                continue
            if cached_start <= start_date and cached_end >= end_date:
                data = pd.read_csv(path, parse_dates=["date"])
                return _filter_dates(data, start_date, end_date)
        return None

    def write_raw(
        self, symbol: str, start_date: date, end_date: date, data: pd.DataFrame
    ) -> None:
        symbol = normalize_symbol(symbol)
        directory = self.root / "raw" / "NSE" / symbol / "1d"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{start_date.isoformat()}_{end_date.isoformat()}.csv"
        data.to_csv(path, index=False, date_format="%Y-%m-%dT%H:%M:%S")

    def read_processed(self, symbol: str) -> pd.DataFrame | None:
        path = self._processed_path(symbol)
        if not path.exists():
            return None
        return pd.read_parquet(path)

    def write_processed(self, symbol: str, data: pd.DataFrame) -> None:
        symbol = normalize_symbol(symbol)
        path = self._processed_path(symbol)
        path.parent.mkdir(parents=True, exist_ok=True)
        previous = self.read_processed(symbol)
        if previous is not None:
            combined = pd.concat([previous, data], ignore_index=True)
            # Raw request snapshots remain immutable. The processed table has
            # one canonical row per symbol/date, so refreshing an overlapping
            # date replaces the older processed version with the latest fetch.
            combined = combined.drop_duplicates(
                subset=["date", "symbol"], keep="last"
            )
            data = combined.sort_values("date", kind="stable").reset_index(drop=True)
        data.to_parquet(path, index=False)

    def list_processed_symbols(self) -> list[str]:
        directory = self.root / "processed" / "NSE"
        if not directory.exists():
            return []
        return sorted(
            path.parent.name
            for path in directory.glob("*/1d.parquet")
        )

    def _processed_path(self, symbol: str) -> Path:
        canonical = normalize_symbol(symbol)
        return self.root / "processed" / "NSE" / canonical / "1d.parquet"


def _parse_range(stem: str) -> tuple[date, date]:
    try:
        start, end = stem.split("_", maxsplit=1)
        return date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as exc:
        raise ValueError(f"Invalid raw snapshot filename: {stem}") from exc


def _filter_dates(data: pd.DataFrame, start_date: date, end_date: date) -> pd.DataFrame:
    dates = pd.to_datetime(data["date"])
    mask = (dates.dt.date >= start_date) & (dates.dt.date <= end_date)
    return data.loc[mask].reset_index(drop=True)
