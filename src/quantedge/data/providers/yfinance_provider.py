"""Yahoo Finance adapter for initial historical-data prototyping."""

from datetime import date, timedelta

import pandas as pd
import yfinance as yf

from quantedge.data.exceptions import ProviderError


class YFinanceProvider:
    """Download unadjusted daily bars and adjusted close from Yahoo Finance."""

    def fetch_daily(
        self, symbol: str, start_date: date, end_date: date
    ) -> pd.DataFrame:
        # yfinance treats its end parameter as exclusive; the public pipeline
        # accepts inclusive dates.
        try:
            data = yf.download(
                symbol,
                start=start_date.isoformat(),
                end=(end_date + timedelta(days=1)).isoformat(),
                interval="1d",
                auto_adjust=False,
                actions=False,
                progress=False,
                threads=False,
                multi_level_index=False,
            )
        except Exception as exc:
            raise ProviderError(f"Yahoo Finance request failed for {symbol}") from exc

        if data is None or data.empty:
            raise ProviderError(
                f"Yahoo Finance returned no daily data for {symbol} "
                f"from {start_date} through {end_date}"
            )
        if isinstance(data.columns, pd.MultiIndex):
            data = _flatten_yfinance_columns(data, symbol)
        return data


def _flatten_yfinance_columns(data: pd.DataFrame, symbol: str) -> pd.DataFrame:
    fields = {
        "open",
        "high",
        "low",
        "close",
        "adj close",
        "adj_close",
        "volume",
    }
    flattened: list[str] = []
    for column in data.columns:
        parts = [str(part) for part in column if str(part).strip()]
        matching = [part for part in parts if part.strip().lower() in fields]
        if len(matching) != 1:
            raise ProviderError(
                f"Unexpected Yahoo Finance column {column!r} for {symbol}"
            )
        flattened.append(matching[0])
    result = data.copy()
    result.columns = flattened
    return result
