"""Provider contract used by the provider-independent pipeline."""

from datetime import date
from typing import Protocol

import pandas as pd


class MarketDataProvider(Protocol):
    """Fetch unadjusted daily bars and a separate adjusted close series."""

    def fetch_daily(
        self, symbol: str, start_date: date, end_date: date
    ) -> pd.DataFrame:
        """Return source OHLCV data for the inclusive requested date range."""
