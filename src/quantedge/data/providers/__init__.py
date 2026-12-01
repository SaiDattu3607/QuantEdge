"""External market-data provider adapters."""

from quantedge.data.providers.base import MarketDataProvider
from quantedge.data.providers.yfinance_provider import YFinanceProvider

__all__ = ["MarketDataProvider", "YFinanceProvider"]
