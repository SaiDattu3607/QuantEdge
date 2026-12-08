"""FastAPI application factory and structured exception handlers."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from quantedge.backend.api.routes import router
from quantedge.backend.database import create_database_engine, create_session_factory
from quantedge.backend.errors import BackendError
from quantedge.backend.jobs.tasks import run_backtest_task
from quantedge.backend.settings import Settings

logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    enqueue_backtest=None,
) -> FastAPI:
    """Create an API instance; database schema is applied only by migrations."""
    app_settings = settings or Settings.from_environment()
    app = FastAPI(
        title="QuantEdge API",
        version="0.5.0",
        description=(
            "Authenticated market-data, research, backtest, and portfolio APIs. "
            "Interactive OpenAPI documentation is available at /docs."
        ),
    )
    engine = None
    if session_factory is None:
        engine = create_database_engine(app_settings.database_url)
        session_factory = create_session_factory(engine)
    app.state.settings = app_settings
    app.state.session_factory = session_factory
    app.state.engine = engine
    app.state.enqueue_backtest = enqueue_backtest or _enqueue_backtest
    app.include_router(router)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.exception_handler(BackendError)
    async def backend_error_handler(
        request: Request, exc: BackendError
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {"code": exc.code, "message": exc.message}
            },
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        del request
        errors = [
            {
                "location": [str(part) for part in error["loc"]],
                "message": error["msg"],
                "type": error["type"],
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "request_validation_failed", "details": errors}},
        )

    @app.exception_handler(HTTPException)
    async def http_error_handler(
        request: Request, exc: HTTPException
    ) -> JSONResponse:
        del request
        headers = exc.headers or {}
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": "unauthorized" if exc.status_code == 401 else "http_error",
                    "message": str(exc.detail),
                }
            },
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled backend request failure at %s.", request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_server_error",
                    "message": "An unexpected server error occurred.",
                }
            },
        )

    return app


def _enqueue_backtest(run_identifier: str):
    return run_backtest_task.apply_async(args=[run_identifier])


app = create_app()
