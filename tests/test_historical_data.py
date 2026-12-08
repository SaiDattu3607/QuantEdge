from datetime import date

import numpy as np
import pandas as pd
import pytest

from quantedge.data.access import (
    get_available_stocks,
    get_latest_available_date,
    get_multiple_stocks,
    get_stock_data,
)
from quantedge.data.exceptions import (
    DataNotAvailableError,
    InvalidSymbolError,
    ProviderError,
)
from quantedge.data.ingestion import DataDownloader
from quantedge.data.processing import normalize_raw_data, process_market_data
from quantedge.data import providers as provider_module
from quantedge.data.providers import YFinanceProvider
from quantedge.data.storage import FileDataStorage
from quantedge.data.symbols import SUPPORTED_SYMBOLS
from quantedge.data.validation import validate_market_data


def provider_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Open": [100.0, 102.0],
            "High": [103.0, 105.0],
            "Low": [99.0, 101.0],
            "Close": [102.0, 104.0],
            "Adj Close": [101.0, 103.0],
            "Volume": [1000, 1200],
        },
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )


def normalized_frame(symbol: str = "RELIANCE.NS") -> pd.DataFrame:
    return normalize_raw_data(provider_frame(), symbol)


def test_validation_reports_missing_values_without_removing_rows() -> None:
    data = normalized_frame()
    data.loc[0, "close"] = np.nan

    report = validate_market_data(data)

    assert not report.is_valid
    assert "missing_values" in {issue.code for issue in report.errors}
    assert len(data) == 2


def test_validation_rejects_empty_data() -> None:
    report = validate_market_data(normalized_frame().iloc[0:0])

    assert not report.is_valid
    assert report.errors[0].code == "empty_data"


def test_validation_detects_duplicate_timestamps_and_bad_prices_and_volume() -> None:
    data = normalized_frame()
    data.loc[1, "date"] = data.loc[0, "date"]
    data.loc[1, "open"] = -1.0
    data.loc[1, "volume"] = -5

    report = validate_market_data(data)
    codes = {issue.code for issue in report.errors}

    assert {"duplicate_timestamps", "invalid_prices", "invalid_volume"} <= codes


def test_validation_rejects_incorrect_column_types() -> None:
    data = normalized_frame()
    data["close"] = data["close"].astype(str)

    report = validate_market_data(data)

    assert not report.is_valid
    assert any(
        issue.code == "invalid_dtype" and "'close'" in issue.message
        for issue in report.errors
    )


def test_validation_rejects_non_finite_market_values() -> None:
    data = normalized_frame()
    data.loc[1, "close"] = np.inf
    data["volume"] = data["volume"].astype(float)
    data.loc[1, "volume"] = np.inf

    report = validate_market_data(data)

    assert not report.is_valid
    non_finite = [issue for issue in report.errors if issue.code == "non_finite_values"]
    assert any("'close'" in issue.message and issue.rows == (1,) for issue in non_finite)
    assert any("'volume'" in issue.message and issue.rows == (1,) for issue in non_finite)


def test_validation_reports_row_positions_for_non_integer_indexes() -> None:
    data = normalized_frame()
    data.index = ["first-row", "second-row"]
    data.loc["second-row", "open"] = -1.0
    data.loc["second-row", "date"] = data.loc["first-row", "date"]

    report = validate_market_data(data)

    assert any(
        issue.code == "duplicate_timestamps" and issue.rows == (0, 1)
        for issue in report.errors
    )
    assert any(
        issue.code == "invalid_prices" and issue.rows == (1,)
        for issue in report.errors
    )


def test_validation_warns_on_unexpected_adjusted_price_movement() -> None:
    data = normalized_frame()
    data.loc[1, "adj_close"] = data.loc[0, "adj_close"] * 2

    report = validate_market_data(data)

    assert report.is_valid
    assert "unexpected_price_movement" in {
        issue.code for issue in report.warnings
    }


def test_processing_keeps_raw_prices_and_calculates_adjusted_prices() -> None:
    raw = normalized_frame()

    processed = process_market_data(raw)

    assert processed.loc[0, "close"] == 102.0
    assert processed.loc[0, "adj_close"] == 101.0
    assert processed.loc[0, "adjusted_close"] == 101.0
    assert processed.loc[0, "adjusted_open"] == pytest.approx(100.0 * 101 / 102)


def test_normalization_preserves_exchange_local_session_dates() -> None:
    source = provider_frame()
    source.index = source.index.tz_localize("Asia/Kolkata")

    normalized = normalize_raw_data(source, "RELIANCE.NS")

    assert normalized["date"].dt.date.tolist() == [
        date(2024, 1, 2),
        date(2024, 1, 3),
    ]


def test_storage_access_filters_dates_and_round_trips_parquet(tmp_path) -> None:
    storage = FileDataStorage(tmp_path)
    raw = normalized_frame()
    storage.write_processed("RELIANCE.NS", process_market_data(raw))

    filtered = get_stock_data(
        "RELIANCE.NS",
        date(2024, 1, 3),
        date(2024, 1, 3),
        storage=storage,
    )

    assert len(filtered) == 1
    assert filtered.iloc[0]["date"].date() == date(2024, 1, 3)
    assert get_available_stocks(storage=storage) == ["RELIANCE.NS"]
    assert get_latest_available_date("RELIANCE.NS", storage=storage) == date(
        2024, 1, 3
    )


def test_multiple_stock_access_returns_canonical_symbols(tmp_path) -> None:
    storage = FileDataStorage(tmp_path)
    storage.write_processed(
        "RELIANCE.NS", process_market_data(normalized_frame("RELIANCE.NS"))
    )
    storage.write_processed("TCS.NS", process_market_data(normalized_frame("TCS.NS")))

    data = get_multiple_stocks(
        ["reliance", "TCS.NS"],
        date(2024, 1, 2),
        date(2024, 1, 3),
        storage=storage,
    )

    assert set(data["symbol"]) == {"RELIANCE.NS", "TCS.NS"}
    assert len(data) == 4


def test_invalid_and_unavailable_symbols_raise_explicit_errors(tmp_path) -> None:
    storage = FileDataStorage(tmp_path)

    with pytest.raises(InvalidSymbolError):
        get_stock_data("UNKNOWN.NS", date(2024, 1, 1), date(2024, 1, 2), storage=storage)
    with pytest.raises(DataNotAvailableError):
        get_stock_data(
            "TCS.NS", date(2024, 1, 1), date(2024, 1, 2), storage=storage
        )
    assert len(SUPPORTED_SYMBOLS) == 5
    assert "TATAMOTORS.NS" in SUPPORTED_SYMBOLS


class FlakyProvider:
    def __init__(self) -> None:
        self.calls = 0
        self.requests: list[tuple[str, date, date]] = []

    def fetch_daily(
        self, symbol: str, start_date: date, end_date: date
    ) -> pd.DataFrame:
        self.calls += 1
        self.requests.append((symbol, start_date, end_date))
        if self.calls < 3:
            raise ProviderError("temporary network failure")
        return provider_frame()


def test_downloader_retries_failures_and_reuses_cached_raw_range(tmp_path) -> None:
    provider = FlakyProvider()
    storage = FileDataStorage(tmp_path)
    downloader = DataDownloader(
        provider, storage, max_retries=3, retry_delay=0
    )

    result = downloader.download(
        ["RELIANCE.NS"], date(2024, 1, 2), date(2024, 1, 3)
    )
    second_result = downloader.download(
        ["RELIANCE.NS"], date(2024, 1, 2), date(2024, 1, 3)
    )

    assert provider.calls == 3
    assert provider.requests == [
        ("RELIANCE.NS", date(2024, 1, 2), date(2024, 1, 3))
    ] * 3
    assert len(result["RELIANCE.NS"]) == 2
    pd.testing.assert_frame_equal(
        result["RELIANCE.NS"], second_result["RELIANCE.NS"]
    )
    assert len(list((tmp_path / "raw" / "NSE" / "RELIANCE.NS" / "1d").glob("*.csv"))) == 1
    assert (tmp_path / "processed" / "NSE" / "RELIANCE.NS" / "1d.parquet").exists()


class FailedProvider:
    def __init__(self) -> None:
        self.calls = 0
        self.requests: list[tuple[str, date, date]] = []

    def fetch_daily(
        self, symbol: str, start_date: date, end_date: date
    ) -> pd.DataFrame:
        self.calls += 1
        self.requests.append((symbol, start_date, end_date))
        raise ProviderError("provider unavailable")


def test_provider_failure_is_retried_then_propagated(tmp_path) -> None:
    provider = FailedProvider()
    downloader = DataDownloader(
        provider, FileDataStorage(tmp_path), max_retries=2, retry_delay=0
    )

    with pytest.raises(ProviderError, match="provider unavailable"):
        downloader.download(["TCS.NS"], date(2024, 1, 2), date(2024, 1, 3))

    assert provider.calls == 2
    assert provider.requests == [
        ("TCS.NS", date(2024, 1, 2), date(2024, 1, 3))
    ] * 2


def test_yfinance_provider_requests_unadjusted_bars_with_inclusive_dates(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}
    source = provider_frame()
    source.columns = pd.MultiIndex.from_product(
        [source.columns, ["RELIANCE.NS"]]
    )

    def fake_download(symbol: str, **kwargs: object) -> pd.DataFrame:
        captured["symbol"] = symbol
        captured.update(kwargs)
        return source

    monkeypatch.setattr(provider_module.yfinance_provider.yf, "download", fake_download)

    data = YFinanceProvider().fetch_daily(
        "RELIANCE.NS", date(2024, 1, 2), date(2024, 1, 3)
    )

    assert captured["auto_adjust"] is False
    assert captured["start"] == "2024-01-02"
    assert captured["end"] == "2024-01-04"
    assert list(data.columns) == [
        "Open",
        "High",
        "Low",
        "Close",
        "Adj Close",
        "Volume",
    ]
