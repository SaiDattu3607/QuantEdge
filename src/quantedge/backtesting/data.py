"""Daily historical bars with as-of-only observation access."""

from collections.abc import Iterator, Mapping
from datetime import date
from types import MappingProxyType
from typing import Any

import numpy as np
import pandas as pd

from quantedge.backtesting.events import MarketDataEvent
from quantedge.backtesting.models import MarketBar


REQUIRED_BAR_COLUMNS = ("date", "symbol", "open", "high", "low", "close", "volume")
HISTORY_FIELDS = (
    "open",
    "high",
    "low",
    "close",
    "adjusted_close",
    "volume",
)


class HistoricalDataHandler:
    """Validate daily data and expose only bars at or before the current time."""

    def __init__(
        self,
        data: pd.DataFrame,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> None:
        if type(data) is not pd.DataFrame:
            raise TypeError("data must be a pandas DataFrame.")
        missing = [column for column in REQUIRED_BAR_COLUMNS if column not in data]
        if missing:
            raise ValueError(f"Data is missing columns: {', '.join(missing)}")
        frame = data.copy()
        dates = pd.to_datetime(frame["date"], errors="coerce")
        if dates.isna().any():
            raise ValueError("Data contains invalid or missing session dates.")
        if dates.dt.tz is not None:
            dates = dates.dt.tz_localize(None)
        frame["date"] = dates.dt.normalize()
        if frame["symbol"].isna().any():
            raise ValueError("Data contains missing symbols.")
        frame["symbol"] = frame["symbol"].astype(str)
        if (frame["symbol"].str.len() == 0).any():
            raise ValueError("Data contains empty symbols.")

        if "adjusted_close" not in frame:
            if "adj_close" in frame:
                frame["adjusted_close"] = frame["adj_close"]
            else:
                frame["adjusted_close"] = frame["close"]
        numeric = (*REQUIRED_BAR_COLUMNS[2:], "adjusted_close")
        for column in numeric:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
            values = frame[column].to_numpy(dtype=float)
            if not np.isfinite(values).all():
                raise ValueError(f"Data column {column!r} must contain finite values.")
        if (frame[["open", "high", "low", "close", "adjusted_close"]] <= 0).any().any():
            raise ValueError("All OHLC and adjusted-close prices must be positive.")
        if (frame["volume"] < 0).any() or (frame["volume"] % 1 != 0).any():
            raise ValueError("Volume must be non-negative whole-number shares.")
        if (
            (frame["high"] < frame[["open", "close", "low"]].max(axis=1))
            | (frame["low"] > frame[["open", "close", "high"]].min(axis=1))
        ).any():
            raise ValueError("Data contains invalid OHLC bar relationships.")
        if frame.duplicated(["date", "symbol"]).any():
            raise ValueError("Data contains duplicate symbol/session bars.")

        frame = frame.sort_values(["date", "symbol"], kind="stable").reset_index(
            drop=True
        )
        available_start = frame["date"].min()
        available_end = frame["date"].max()
        self.start_date = (
            pd.Timestamp(start_date).normalize()
            if start_date is not None
            else available_start
        )
        self.end_date = (
            pd.Timestamp(end_date).normalize()
            if end_date is not None
            else available_end
        )
        if self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date.")
        self._data = frame
        self._simulation_data = frame.loc[
            frame["date"].between(self.start_date, self.end_date)
        ].copy()
        if self._simulation_data.empty:
            raise ValueError("No market bars fall inside the requested date range.")
        self.sessions = tuple(self._simulation_data["date"].drop_duplicates())
        self.symbols = tuple(sorted(self._data["symbol"].unique()))
        self._as_of = self.sessions[0] - pd.Timedelta(1, unit="ns")
        self._current_bars: dict[str, MarketBar] = {}

    @property
    def current_time(self) -> pd.Timestamp:
        """Current market-data cutoff; initialized just before first session."""
        return self._as_of

    @property
    def current_bars(self) -> dict[str, MarketBar]:
        """Bars for the current session, or an empty mapping before simulation."""
        return dict(self._current_bars)

    def set_as_of(self, timestamp: Any) -> None:
        """Advance the visible-information cutoff monotonically."""
        timestamp = pd.Timestamp(timestamp)
        if timestamp < self._as_of:
            raise ValueError("Historical data cutoff cannot move backwards.")
        self._as_of = timestamp

    def history(
        self, symbol: str, field: str, lookback: int | None = None
    ) -> pd.Series:
        """Return a copy of one symbol's history ending at the current cutoff."""
        if field not in HISTORY_FIELDS:
            raise KeyError(f"Unsupported historical field: {field!r}")
        if lookback is not None and (
            isinstance(lookback, bool) or not isinstance(lookback, int) or lookback < 1
        ):
            raise ValueError("lookback must be a positive integer or None.")
        data = self._data.loc[
            (self._data["symbol"] == symbol) & (self._data["date"] <= self._as_of),
            ["date", field],
        ]
        result = data.set_index("date")[field].copy()
        if lookback is not None:
            result = result.tail(lookback)
        result.name = symbol
        return result

    def history_snapshot(self) -> Mapping[str, pd.DataFrame]:
        """Return detached per-symbol history containing no future rows."""
        available = self._data.loc[self._data["date"] <= self._as_of]
        snapshots = {
            symbol: group.set_index("date")[list(HISTORY_FIELDS)].copy()
            for symbol, group in available.groupby("symbol", sort=False)
        }
        return MappingProxyType(snapshots)

    def events(self) -> Iterator[MarketDataEvent]:
        """Yield one daily market event for each represented trading session."""
        for timestamp, group in self._simulation_data.groupby("date", sort=True):
            bars = {
                row.symbol: MarketBar(
                    timestamp=timestamp,
                    symbol=row.symbol,
                    open=float(row.open),
                    high=float(row.high),
                    low=float(row.low),
                    close=float(row.close),
                    volume=int(row.volume),
                    adjusted_close=float(row.adjusted_close),
                )
                for row in group.itertuples(index=False)
            }
            yield MarketDataEvent(timestamp=timestamp, bars=bars)

    def advance(self, event: MarketDataEvent) -> None:
        """Expose current-session bars only after the event time is reached."""
        self.set_as_of(event.timestamp)
        self._current_bars = dict(event.bars)
