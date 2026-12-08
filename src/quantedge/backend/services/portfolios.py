"""Portfolio optimization persistence and risk analytics integration."""

import logging
from uuid import UUID

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from quantedge.backend.errors import BackendError
from quantedge.backend.models import (
    PortfolioConfiguration,
    PortfolioHolding,
    User,
)
from quantedge.backend.repositories import PortfolioRepository
from quantedge.backend.schemas import PortfolioOptimizeRequest
from quantedge.data import get_multiple_stocks
from quantedge.data.exceptions import DataNotAvailableError
from quantedge.data.symbols import normalize_symbol
from quantedge.portfolio import (
    PortfolioConstraints,
    downside_deviation,
    expected_shortfall,
    historical_var,
    maximum_drawdown,
    maximum_sharpe_portfolio,
    minimum_variance_portfolio,
    parametric_expected_shortfall,
    parametric_var,
    portfolio_volatility,
)
from quantedge.research import simple_returns

logger = logging.getLogger(__name__)


class PortfolioService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.portfolios = PortfolioRepository(session)

    def optimize(self, user: User, request: PortfolioOptimizeRequest):
        symbols = _normalize_symbols(request.symbols)
        asset_returns = _load_returns(symbols, request.start_date, request.end_date)
        constraints = PortfolioConstraints(
            min_weight=request.min_weight,
            max_weight=request.max_weight,
        )
        try:
            if request.objective == "minimum_variance":
                result = minimum_variance_portfolio(
                    asset_returns,
                    constraints=constraints,
                    periods_per_year=request.periods_per_year,
                )
            else:
                result = maximum_sharpe_portfolio(
                    asset_returns,
                    constraints=constraints,
                    periods_per_year=request.periods_per_year,
                    risk_free_rate=request.risk_free_rate,
                )
        except (ValueError, KeyError) as exc:
            raise BackendError(422, "optimization_failed", str(exc)) from exc

        weights = {symbol: float(weight) for symbol, weight in result.weights.items()}
        sharpe = (
            float(result.sharpe_ratio)
            if np.isfinite(result.sharpe_ratio)
            else None
        )
        portfolio = PortfolioConfiguration(
            owner_id=user.id,
            name=request.name.strip(),
            symbols=symbols,
            weights=weights,
            constraints={
                "min_weight": request.min_weight,
                "max_weight": request.max_weight,
            },
            start_date=request.start_date,
            end_date=request.end_date,
            investment_capital=request.investment_capital,
            objective=request.objective,
            expected_return=float(result.expected_return),
            volatility=float(result.volatility),
            sharpe_ratio=sharpe,
            periods_per_year=request.periods_per_year,
            risk_free_rate=request.risk_free_rate,
        )
        portfolio.holdings = [
            PortfolioHolding(
                symbol=symbol,
                weight=weight,
                allocation=weight * request.investment_capital,
            )
            for symbol, weight in weights.items()
        ]
        self.session.add(portfolio)
        self.session.commit()
        self.session.refresh(portfolio)
        return portfolio

    def get(self, portfolio_id: UUID, user: User):
        portfolio = self.portfolios.get_owned(portfolio_id, user.id)
        if portfolio is None:
            raise BackendError(404, "portfolio_not_found", "Portfolio not found.")
        return portfolio

    def risk(self, portfolio_id: UUID, user: User, confidence: float) -> dict[str, object]:
        portfolio = self.get(portfolio_id, user)
        asset_returns = _load_returns(
            portfolio.symbols, portfolio.start_date, portfolio.end_date
        )
        weights = pd.Series(portfolio.weights, dtype=float)
        returns = asset_returns.loc[:, list(weights.index)].dot(weights).dropna()
        if len(returns) < 2:
            raise BackendError(422, "insufficient_history", "At least two portfolio return observations are required.")
        return {
            "portfolio_id": portfolio.id,
            "confidence": confidence,
            "historical_var": historical_var(returns, confidence),
            "historical_expected_shortfall": expected_shortfall(returns, confidence),
            "parametric_var": parametric_var(returns, confidence),
            "parametric_expected_shortfall": parametric_expected_shortfall(
                returns, confidence
            ),
            "maximum_drawdown": maximum_drawdown(returns),
            "annualized_volatility": portfolio_volatility(
                returns, portfolio.periods_per_year
            ),
            "downside_deviation": downside_deviation(
                returns, periods_per_year=portfolio.periods_per_year
            ),
        }


def _normalize_symbols(symbols: list[str]) -> list[str]:
    try:
        normalized = [normalize_symbol(symbol) for symbol in symbols]
    except ValueError as exc:
        raise BackendError(422, "invalid_symbol", "One or more symbols are not supported.") from exc
    if len(set(normalized)) != len(normalized):
        raise BackendError(422, "duplicate_symbols", "Symbols must be unique after normalization.")
    return normalized


def _load_returns(symbols: list[str], start_date, end_date) -> pd.DataFrame:
    try:
        data = get_multiple_stocks(symbols, start_date, end_date)
    except DataNotAvailableError as exc:
        raise BackendError(404, "market_data_not_found", "Market data is not available for the requested portfolio.") from exc
    except ValueError as exc:
        raise BackendError(422, "invalid_market_data_request", str(exc)) from exc
    if data.empty:
        raise BackendError(404, "market_data_not_found", "No market data exists for the requested range.")
    prices = data.pivot(index="date", columns="symbol", values="adjusted_close").sort_index()
    prices = prices.reindex(columns=symbols)
    returns = simple_returns(prices).dropna(how="all")
    if returns.dropna(how="any").shape[0] < 2:
        raise BackendError(
            422, "insufficient_history", "At least two complete return observations are required."
        )
    return returns
