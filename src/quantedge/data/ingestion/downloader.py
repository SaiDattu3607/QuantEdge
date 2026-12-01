"""Retrying ingestion orchestration with validation and local range caching."""

import logging
import time
from datetime import date
from typing import Iterable

import pandas as pd

from quantedge.data.exceptions import (
    DataValidationError,
    ProviderError,
)
from quantedge.data.processing.normalizer import normalize_raw_data, process_market_data
from quantedge.data.providers.base import MarketDataProvider
from quantedge.data.providers.yfinance_provider import YFinanceProvider
from quantedge.data.storage.base import DataStorage
from quantedge.data.storage.local import FileDataStorage
from quantedge.data.symbols import normalize_symbol
from quantedge.data.validation.validator import validate_market_data

logger = logging.getLogger(__name__)


class DataDownloader:
    """Download, validate, process, and persist inclusive daily date ranges."""

    def __init__(
        self,
        provider: MarketDataProvider | None = None,
        storage: DataStorage | None = None,
        *,
        max_retries: int = 3,
        retry_delay: float = 1.0,
    ) -> None:
        if max_retries < 1:
            raise ValueError("max_retries must be at least 1.")
        if retry_delay < 0:
            raise ValueError("retry_delay cannot be negative.")
        self.provider = provider or YFinanceProvider()
        self.storage = storage or FileDataStorage()
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def download(
        self, symbols: Iterable[str], start_date: date, end_date: date
    ) -> dict[str, pd.DataFrame]:
        """Ingest symbols and return their processed rows for the requested range."""
        _validate_date_range(start_date, end_date)
        requested = [normalize_symbol(symbol) for symbol in symbols]
        if not requested:
            raise ValueError("At least one stock symbol must be provided.")
        results: dict[str, pd.DataFrame] = {}
        for symbol in dict.fromkeys(requested):
            cached = self.storage.find_raw_covering(symbol, start_date, end_date)
            if cached is None:
                logger.info(
                    "Downloading %s daily data from %s through %s",
                    symbol,
                    start_date,
                    end_date,
                )
                source_data = self._fetch_with_retries(symbol, start_date, end_date)
                raw_data = normalize_raw_data(source_data, symbol)
                self.storage.write_raw(symbol, start_date, end_date, raw_data)
            else:
                logger.info(
                    "Using cached raw data for %s from %s through %s",
                    symbol,
                    start_date,
                    end_date,
                )
                raw_data = normalize_raw_data(cached, symbol)

            report = validate_market_data(raw_data)
            for issue in report.issues:
                log = logger.warning if issue.severity == "warning" else logger.error
                log("%s: %s", symbol, issue)
            if not report.is_valid:
                raise DataValidationError(report)

            processed = process_market_data(raw_data)
            self.storage.write_processed(symbol, processed)
            results[symbol] = processed
            logger.info("Ingested %s rows for %s", len(processed), symbol)
        return results

    def _fetch_with_retries(
        self, symbol: str, start_date: date, end_date: date
    ) -> pd.DataFrame:
        for attempt in range(1, self.max_retries + 1):
            try:
                return self.provider.fetch_daily(symbol, start_date, end_date)
            except ProviderError as exc:
                if attempt == self.max_retries:
                    logger.error(
                        "Provider failed for %s after %d attempt(s)",
                        symbol,
                        attempt,
                    )
                    raise
                logger.warning(
                    "Provider attempt %d/%d failed for %s: %s",
                    attempt,
                    self.max_retries,
                    symbol,
                    exc,
                )
                time.sleep(self.retry_delay * (2 ** (attempt - 1)))
        raise RuntimeError("Unreachable retry state.")


def _validate_date_range(start_date: date, end_date: date) -> None:
    if not isinstance(start_date, date) or not isinstance(end_date, date):
        raise TypeError("start_date and end_date must be datetime.date values.")
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date.")
