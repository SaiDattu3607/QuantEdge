# Historical Market Data Pipeline

## Architecture

The pipeline keeps provider-specific requests out of the normalization and
storage layers:

1. `providers/MarketDataProvider` defines the daily-bar contract.
   `YFinanceProvider` retrieves Yahoo Finance bars with `auto_adjust=False`.
2. `ingestion/DataDownloader` validates symbols and inclusive date ranges,
   retries provider failures with exponential backoff, reuses cached request
   ranges, logs progress, and coordinates persistence.
3. `processing/normalize_raw_data` canonicalizes dates, field names, exchange,
   timeframe, and ticker IDs. `validation/validate_market_data` returns
   structured findings without deleting or filling observations.
4. `processing/process_market_data` adds adjusted prices while preserving the
   raw prices.
5. `storage/DataStorage` is the replaceable persistence contract.
   `FileDataStorage` writes immutable raw CSV request snapshots and processed
   Parquet datasets. Another implementation can use PostgreSQL without
   changing provider, processing, or access APIs.
6. `access` exposes local read helpers for processed data.

The initial supported-symbol registry is `RELIANCE.NS`, `TCS.NS`,
`HDFCBANK.NS`, `ASIANPAINT.NS`, and `TATAMOTORS.NS`. This is a fixed initial
universe, not a claim about historical index constituents.

## Storage layout

```text
data/
  raw/
    NSE/<SYMBOL>/1d/<START>_<END>.csv
  processed/
    NSE/<SYMBOL>/1d.parquet
```

`QUANTEDGE_DATA_DIR` can point to another root directory. Repeated requests
whose range is covered by an existing raw snapshot use that local snapshot.
Overlapping requests create separate raw snapshots so source observations
remain available. The processed dataset is keyed by `(symbol, date)`; when a
later valid request overlaps, it replaces the previous processed row for that
key with the newest provider observation. This canonical processed-table
upsert is the only intentional duplicate consolidation.

## Schema

Raw CSV and processed Parquet both use a `date` column representing the
timezone-naive NSE session date, `symbol` (canonical Yahoo-style ticker),
`exchange` (`NSE`), and `timeframe` (`1d`).

| Column | Meaning |
| --- | --- |
| `open`, `high`, `low`, `close` | Provider OHLC prices, kept unadjusted |
| `adj_close` | Provider adjusted close, including corporate-action adjustments |
| `volume` | Provider-reported share volume |
| `adjustment_factor` | `adj_close / close` |
| `adjusted_open`, `adjusted_high`, `adjusted_low` | Raw OHLC multiplied by `adjustment_factor` |
| `adjusted_close` | Same series as `adj_close` |

The last five fields beginning with `adjustment_factor`/`adjusted_` are only in
processed Parquet. Raw OHLCV prices are not overwritten by adjusted prices.
Adjusted OHLC is derived from the provider's adjusted-close factor; volume is
not adjusted. No synthetic price/volume values are generated.

## Validation policy

Validation reports required-field nulls, invalid timestamps, duplicate
timestamps, non-numeric price/volume fields, non-positive prices, negative or
fractional share volume, and inconsistent OHLC relationships as errors.
Absolute adjusted-close daily movements over 50% are warnings that require
review and are not changed automatically. All observations remain in the raw
CSV, including a batch that fails validation; invalid batches are not written
to processed Parquet. Missing exchange sessions are not inferred because
holiday calendars and suspensions require an authoritative trading calendar.

## Downloading and access

Install with `python -m pip install -e ".[dev]"`. Then run:

```powershell
python scripts\download_data.py --start 2015-01-01 --end 2025-12-31
```

The downloader accepts inclusive dates and can be restricted, for example:

```powershell
python scripts\download_data.py --start 2022-01-01 --end 2022-12-31 --symbols TCS.NS
```

Access is local-only; ingest data first:

```python
from datetime import date
from quantedge.data import (
    get_available_stocks,
    get_latest_available_date,
    get_multiple_stocks,
    get_stock_data,
)

reliance = get_stock_data("RELIANCE.NS", date(2020, 1, 1), date(2020, 12, 31))
selected = get_multiple_stocks(
    ["RELIANCE.NS", "TCS.NS"], date(2020, 1, 1), date(2020, 12, 31)
)
symbols = get_available_stocks()
latest = get_latest_available_date("RELIANCE.NS")
```

The access date bounds are inclusive. Unsupported tickers raise
`InvalidSymbolError`; a supported ticker with no ingested Parquet data raises
`DataNotAvailableError`. The data remains subject to Yahoo Finance terms and
applicable provider licensing; no redistribution rights are asserted.

## Tests

Run the offline unit tests with `python -m pytest`. Provider requests are mocked;
the tests do not require internet access.
