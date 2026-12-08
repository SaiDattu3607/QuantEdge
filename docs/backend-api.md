# QuantEdge Backend

The backend exposes authenticated FastAPI endpoints around the existing market
data, backtesting, and portfolio libraries. API handlers validate requests and
delegate work to services; SQLAlchemy repositories persist application state.
PostgreSQL is the intended deployment database. SQLite is the local-development
default and is also used by the offline tests.

## Install and configure

From the repository root, install the package and development dependencies:

```powershell
python -m pip install -e ".[dev]"
```

Set the database URL, Redis URL, and a private JWT signing key in the process
environment. The key must contain at least 32 characters; generate a strong
random value rather than reusing the example placeholder.

```powershell
$env:QUANTEDGE_DATABASE_URL = "postgresql+psycopg://user:password@localhost:5432/quantedge"
$env:QUANTEDGE_REDIS_URL = "redis://localhost:6379/0"
$env:QUANTEDGE_JWT_SECRET = "<private random value of at least 32 characters>"
```

`QUANTEDGE_DATABASE_URL` defaults to `sqlite:///./quantedge.db` and
`QUANTEDGE_REDIS_URL` defaults to `redis://localhost:6379/0`.
`QUANTEDGE_ACCESS_TOKEN_EXPIRE_MINUTES` defaults to 30 and
`QUANTEDGE_BACKTEST_TIMEOUT_SECONDS` defaults to 600; both must be positive
integers. The API refuses to issue/validate tokens when the signing secret is
missing or too short.

Apply the database migration before starting the API:

```powershell
alembic -c alembic.ini upgrade head
```

The initial migration creates the schema and registers the five configured
NSE instruments. Migrations are not run automatically during application
startup. To undo the initial schema during local development, use
`alembic -c alembic.ini downgrade base`.

## Run the services

Start Redis and PostgreSQL, then start the API and a Celery worker in separate
terminals with the same environment variables:

```powershell
uvicorn quantedge.backend.app:app --reload
celery -A quantedge.backend.jobs.celery_app:celery_app worker --loglevel=info
```

The health endpoint is `GET /health`. Interactive OpenAPI documentation and
the schema are available at `/docs` and `/openapi.json`. The API does not
automatically create database tables.

## Authentication and endpoints

Except for registration and login, routes require a bearer access token
obtained from `POST /auth/login`. Register with `POST /auth/register`; inspect
the authenticated account with `GET /auth/me`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/stocks` | List instruments seeded in the database. |
| GET | `/market-data/{symbol}?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` | Read available daily history for an inclusive date range. |
| POST, GET | `/projects` | Create and list the authenticated user's projects. |
| POST | `/strategies` | Create a strategy and version; currently accepts registered built-in strategies only. |
| GET | `/strategies/{strategy_id}` | Read an owned strategy and its versions. |
| POST | `/backtests` | Queue an asynchronous backtest and return its run identifier. |
| GET | `/backtests/{run_id}` | Read run status and metadata. |
| GET | `/backtests/{run_id}/results` | Read persisted results after completion. |
| POST | `/portfolios/optimize` | Optimize and persist a portfolio using historical data. |
| GET | `/portfolios/{portfolio_id}` | Read an owned portfolio configuration and allocations. |
| GET | `/risk/{portfolio_id}?confidence=0.95` | Calculate supported historical/parametric portfolio risk measures. |

Most resources are scoped to their owner; attempting to read another user's
project, strategy, backtest, or portfolio returns not found. Validation and
application errors use a structured `error` response. Backtest results and
failure status are persisted in SQL; Redis/Celery transports the task rather
than serving as the source of truth for results.

Late acknowledgements and a Redis visibility timeout longer than the hard task
limit allow lost-worker tasks to be redelivered; a redelivered task can resume
a run whose database status is still `running`. Validate this behavior against
the configured Redis broker before relying on it in production.

## Backtest safety and limitations

The API accepts only strategy identifiers registered as built-ins and does
not accept user-supplied Python source or import paths. A queued task invokes
the existing backtesting engine and records the result or a sanitized failure
message. Process separation is not a security sandbox for hostile code; this
backend does not execute arbitrary client-provided strategies.

Market-data endpoints use the existing Phase 1 local data access layer. They
do not download data automatically, and historical-data availability and
provider terms remain subject to the data pipeline's documentation. Portfolio
optimization likewise requires sufficient local processed price history.

## Tests

Run the API and background-execution tests without PostgreSQL, Redis, or
internet access:

```powershell
python -m pytest -q tests\test_backend_api.py
```

The tests use SQLite and mock the task queue and market-data provider. For the
complete repository test suite, run `python -m pytest`.
