# QuantEdge

QuantEdge is a quantitative research platform. The initial data phase provides
a provider-independent pipeline for NSE daily equity history.

## Install

Use Python 3.10 or newer. From the repository root, create and activate a
virtual environment, then install the project and its test tools:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

The existing pinned environment can also be installed from `requirements.txt`;
the editable install above declares the runtime dependencies for this package.

## Download historical data

Download all five configured symbols, or provide an inclusive date range and a
subset of supported tickers:

```powershell
python scripts\download_data.py --start 2015-01-01 --end 2025-12-31
python scripts\download_data.py --start 2020-01-01 --end 2024-12-31 --symbols TCS.NS RELIANCE.NS
```

The end date is inclusive. Downloads use Yahoo Finance through `yfinance` for
prototyping; availability, accuracy, terms, and any redistribution rights must
be verified independently. The project does not claim that downloaded data is
licensed for redistribution.

See [docs/data-pipeline.md](docs/data-pipeline.md) for architecture, schemas,
validation behavior, storage layout, and access examples.