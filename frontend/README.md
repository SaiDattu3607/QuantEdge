# QuantEdge Frontend

React and TypeScript workspace for the existing QuantEdge FastAPI services.

## Local setup

Use Node.js 20.19+ and npm:

```powershell
cd frontend
npm ci
Copy-Item .env.example .env
npm run dev
```

By default, Vite forwards browser requests from `/api/*` to
`http://localhost:8000/*`. Set `QUANTEDGE_API_PROXY` in `.env` if the backend
uses another address. For production, reverse-proxy `/api` to FastAPI on the
same origin, or set `VITE_API_BASE_URL` to the API origin and configure CORS
on the backend.

Before using protected pages, start and configure the backend, apply its
database migration, and ensure the Redis/Celery worker is running for
backtests. See [the backend guide](../docs/backend-api.md). Market data and
portfolio requests also require available processed historical data.

## Commands

```powershell
npm run dev
npm run build
npm test
npm run lint
```

## API-backed behavior and current limits

- Sign-up and sign-in use backend authentication; access tokens are held in
  browser session storage.
- Projects and stock catalog are loaded from the API. Market history is
  requested for selected symbols and inclusive date ranges.
- Strategy records use backend built-in identifiers. Monaco drafts autosave
  locally per account and are not uploaded or executed.
- Backtests are queued through FastAPI, polled by run ID, and rendered from
  persisted results. Backend metrics, equity points, trades, and optional
  benchmark points are the source for result displays.
- Portfolio weights and supported risk measures come from the backend.
- Recent strategies, backtests, and portfolios are discoverable only when
  their IDs were saved by this browser because the API currently has no
  collection endpoints for those resources.
- The backend does not currently expose an efficient-frontier endpoint,
  beta/risk-comparison response, correlation endpoint, user Python storage,
  or paper-trading APIs. Those areas are identified as unavailable rather
  than populated with invented data.
