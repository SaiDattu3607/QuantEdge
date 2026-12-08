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

Alternatively, install the package and development dependencies from the
requirements file:

```powershell
python -m pip install -r requirements.txt
```

`requirements.txt` delegates to the dependency declarations in `pyproject.toml`
so the backend, data, research, and test dependencies stay in sync.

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

## Quantitative research

The numerical library is available under `quantedge.research`. It provides
returns, volatility, correlation, trailing technical indicators, CAPM,
statistical tests, and basic momentum/market/size factors. Install research
dependencies with the project; install notebook tools with
`python -m pip install -e ".[notebooks]"`.

The five sample studies are in [notebooks/](notebooks/). Ingest historical
prices first. See [docs/research-engine.md](docs/research-engine.md) for
formulas, input conventions, benchmark requirements, factor limitations, and
notebook instructions.

## Event-driven backtesting

The independent daily-bar engine is available under `quantedge.backtesting`.
It runs strategy callbacks in a spawned worker process, generates signals
after a session close, and fills market orders no earlier than the next
represented session's open. Install the development extra and run
`python -m pytest` for the offline test suite. See
[docs/backtesting-engine.md](docs/backtesting-engine.md) for the architecture,
strategy API, execution assumptions, performance metrics, and worker-process
security limitations.

## Portfolio optimization and risk

The portfolio library is available under `quantedge.portfolio` for equal and
user-defined weights, long-only Markowitz optimization, CAPM estimates, risk
measures, Monte Carlo scenarios, and comparison against a supplied benchmark.
It uses historical estimates and caller-provided assumptions; it does not
provide or license NIFTY 50 data. See
[docs/portfolio-engine.md](docs/portfolio-engine.md) for formulas,
constraints, model assumptions, and examples.

## Backend API

The FastAPI backend provides authenticated market-data, project, strategy,
backtest-job, and portfolio endpoints backed by SQLAlchemy. It uses PostgreSQL
and Redis/Celery for deployment, with SQLite and mocked jobs for offline tests.
See [docs/backend-api.md](docs/backend-api.md) for configuration, migrations,
API usage, and service startup instructions.

## Frontend

The React and TypeScript application is in [frontend/](frontend/), uses the
existing API through a Vite development proxy, and includes Monaco Editor and
Plotly charts. Run `npm ci` and `npm run dev` from that folder; see
[frontend/README.md](frontend/README.md) for configuration and current API
capability limits.
