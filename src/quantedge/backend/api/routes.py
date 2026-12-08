"""Versioned-resource HTTP endpoints; business logic remains in services."""

from datetime import date
from uuid import UUID

import pandas as pd
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from quantedge.backend.api.dependencies import current_user
from quantedge.backend.database import get_db
from quantedge.backend.models import User
from quantedge.backend.schemas import (
    BacktestCreate,
    BacktestResultsRead,
    BacktestRunRead,
    LoginRequest,
    MarketBarRead,
    PortfolioOptimizeRead,
    PortfolioOptimizeRequest,
    PortfolioRead,
    ProjectCreate,
    ProjectRead,
    RiskRead,
    StockRead,
    StrategyCreate,
    StrategyRead,
    TokenRead,
    UserCreate,
    UserRead,
)
from quantedge.backend.services.authentication import AuthenticationService
from quantedge.backend.services.backtests import BacktestService
from quantedge.backend.services.market_data import MarketDataService
from quantedge.backend.services.portfolios import PortfolioService
from quantedge.backend.services.projects import ProjectService
from quantedge.backend.services.strategies import StrategyService

router = APIRouter()


@router.post(
    "/auth/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    tags=["authentication"],
)
def register(
    payload: UserCreate,
    request: Request,
    session: Session = Depends(get_db),
) -> UserRead:
    return AuthenticationService(session, request.app.state.settings).register(payload)


@router.post(
    "/auth/login",
    response_model=TokenRead,
    tags=["authentication"],
)
def login(
    payload: LoginRequest,
    request: Request,
    session: Session = Depends(get_db),
) -> TokenRead:
    token, expires_in = AuthenticationService(
        session, request.app.state.settings
    ).login(payload)
    return TokenRead(access_token=token, expires_in=expires_in)


@router.get("/auth/me", response_model=UserRead, tags=["authentication"])
def me(user: User = Depends(current_user)) -> User:
    return user


@router.get("/stocks", response_model=list[StockRead], tags=["market data"])
def list_stocks(
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, object]]:
    del user
    return MarketDataService(session).stocks()


@router.get(
    "/market-data/{symbol}",
    response_model=list[MarketBarRead],
    tags=["market data"],
)
def market_data(
    symbol: str,
    start_date: date = Query(...),
    end_date: date = Query(...),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict[str, object]]:
    del user
    frame = MarketDataService(session).history(symbol, start_date, end_date)
    if frame.empty:
        return []
    return _market_records(frame)


@router.post(
    "/projects",
    response_model=ProjectRead,
    status_code=status.HTTP_201_CREATED,
    tags=["projects"],
)
def create_project(
    payload: ProjectCreate,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ProjectRead:
    return ProjectService(session).create(user, payload)


@router.get("/projects", response_model=list[ProjectRead], tags=["projects"])
def list_projects(
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[ProjectRead]:
    return ProjectService(session).list(user)


@router.post(
    "/strategies",
    response_model=StrategyRead,
    status_code=status.HTTP_201_CREATED,
    tags=["strategies"],
)
def create_strategy(
    payload: StrategyCreate,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> StrategyRead:
    return StrategyService(session).create(user, payload)


@router.get(
    "/strategies/{strategy_id}",
    response_model=StrategyRead,
    tags=["strategies"],
)
def get_strategy(
    strategy_id: UUID,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> StrategyRead:
    return StrategyService(session).get(strategy_id, user)


@router.post(
    "/backtests",
    response_model=BacktestRunRead,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["backtests"],
)
def submit_backtest(
    payload: BacktestCreate,
    request: Request,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> BacktestRunRead:
    return BacktestService(session).submit(
        user, payload, request.app.state.enqueue_backtest
    )


@router.get(
    "/backtests/{run_id}",
    response_model=BacktestRunRead,
    tags=["backtests"],
)
def get_backtest(
    run_id: UUID,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> BacktestRunRead:
    return BacktestService(session).get(run_id, user)


@router.get(
    "/backtests/{run_id}/results",
    response_model=BacktestResultsRead,
    tags=["backtests"],
)
def get_backtest_results(
    run_id: UUID,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> BacktestResultsRead:
    service = BacktestService(session)
    run = service.get(run_id, user)
    return BacktestResultsRead(
        run_id=run.id,
        status=run.status,
        results=service.results(run_id, user),
    )


@router.post(
    "/portfolios/optimize",
    response_model=PortfolioOptimizeRead,
    status_code=status.HTTP_201_CREATED,
    tags=["portfolios"],
)
def optimize_portfolio(
    payload: PortfolioOptimizeRequest,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> PortfolioOptimizeRead:
    return PortfolioService(session).optimize(user, payload)


@router.get(
    "/portfolios/{portfolio_id}",
    response_model=PortfolioRead,
    tags=["portfolios"],
)
def get_portfolio(
    portfolio_id: UUID,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> PortfolioRead:
    return PortfolioService(session).get(portfolio_id, user)


@router.get("/risk/{portfolio_id}", response_model=RiskRead, tags=["risk"])
def get_portfolio_risk(
    portfolio_id: UUID,
    confidence: float = Query(default=0.95, gt=0, lt=1),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> RiskRead:
    return PortfolioService(session).risk(portfolio_id, user, confidence)


def _market_records(frame: pd.DataFrame) -> list[dict[str, object]]:
    result = frame.copy()
    if "adjusted_close" not in result and "adj_close" in result:
        result["adjusted_close"] = result["adj_close"]
    result["date"] = pd.to_datetime(result["date"]).dt.date
    required = (
        "date",
        "symbol",
        "open",
        "high",
        "low",
        "close",
        "adjusted_close",
        "volume",
    )
    return result.loc[:, list(required)].to_dict(orient="records")
