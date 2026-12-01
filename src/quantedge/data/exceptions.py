"""Errors raised by the historical data pipeline."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from quantedge.data.validation.validator import ValidationReport


class InvalidSymbolError(ValueError):
    """Raised when a ticker is not in the supported NSE symbol registry."""


class ProviderError(RuntimeError):
    """Raised when a market-data provider cannot return usable data."""


class DataNotAvailableError(FileNotFoundError):
    """Raised when requested data has not been ingested into local storage."""


class DataValidationError(ValueError):
    """Raised when downloaded observations fail validation."""

    def __init__(self, report: "ValidationReport") -> None:
        self.report = report
        super().__init__(str(report))
