"""Adapters from the REST API to the Phase 1 instrument and file-data APIs."""

import logging
from datetime import date

import pandas as pd
from sqlalchemy.orm import Session

from quantedge.backend.errors import BackendError
from quantedge.backend.repositories import InstrumentRepository
from quantedge.data import get_available_stocks, get_stock_data
from quantedge.data.exceptions import DataNotAvailableError
from quantedge.data.symbols import normalize_symbol

logger = logging.getLogger(__name__)


class MarketDataService:
    def __init__(self, session: Session) -> None:
        self.instruments = InstrumentRepository(session)

    def stocks(self) -> list[dict[str, object]]:
        available = set(get_available_stocks())
        return [
            {
                "symbol": instrument.symbol,
                "name": instrument.name,
                "exchange": instrument.exchange,
                "available_data": instrument.symbol in available,
            }
            for instrument in self.instruments.list_active()
        ]

    def history(
        self, symbol: str, start_date: date, end_date: date
    ) -> pd.DataFrame:
        if start_date > end_date:
            raise BackendError(422, "invalid_date_range", "start_date must be on or before end_date.")
        try:
            canonical = normalize_symbol(symbol)
        except ValueError as exc:
            raise BackendError(422, "invalid_symbol", "The requested symbol is not supported.") from exc
        try:
            return get_stock_data(canonical, start_date, end_date)
        except DataNotAvailableError as exc:
            raise BackendError(
                404, "market_data_not_found", f"No stored market data is available for {canonical}."
            ) from exc
        except Exception:
            logger.exception("Historical market-data retrieval failed for %s.", canonical)
            raise
