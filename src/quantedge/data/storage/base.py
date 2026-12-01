"""Storage protocol for replaceable historical-data backends."""

from datetime import date
from typing import Protocol

import pandas as pd


class DataStorage(Protocol):
    """Operations required by ingestion and the local access layer."""

    def find_raw_covering(
        self, symbol: str, start_date: date, end_date: date
    ) -> pd.DataFrame | None: ...

    def write_raw(
        self, symbol: str, start_date: date, end_date: date, data: pd.DataFrame
    ) -> None: ...

    def read_processed(self, symbol: str) -> pd.DataFrame | None: ...

    def write_processed(self, symbol: str, data: pd.DataFrame) -> None: ...

    def list_processed_symbols(self) -> list[str]: ...
