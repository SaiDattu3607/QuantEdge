"""Historical market-data ingestion, validation, processing, and access."""

from quantedge.data.access.api import (
    get_available_stocks,
    get_latest_available_date,
    get_multiple_stocks,
    get_stock_data,
)
from quantedge.data.symbols import SUPPORTED_SYMBOLS

__all__ = [
    "SUPPORTED_SYMBOLS",
    "get_available_stocks",
    "get_latest_available_date",
    "get_multiple_stocks",
    "get_stock_data",
]
