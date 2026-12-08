"""Pydantic request and response contracts for the REST API."""

from datetime import date, datetime
import math
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator, model_validator

from quantedge.backtesting.models import BacktestConfig


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


def _non_blank_name(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError("name must contain a non-whitespace character.")
    return normalized


class UserCreate(APIModel):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)


class UserRead(BaseModel):
    id: UUID
    email: EmailStr
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LoginRequest(APIModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class TokenRead(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class ProjectCreate(APIModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        return _non_blank_name(value)


class ProjectRead(BaseModel):
    id: UUID
    name: str
    description: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StockRead(BaseModel):
    symbol: str
    name: str
    exchange: str
    available_data: bool


class MarketBarRead(BaseModel):
    date: date
    symbol: str
    open: float
    high: float
    low: float
    close: float
    adjusted_close: float
    volume: int


class StrategyCreate(APIModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    project_id: UUID | None = None
    identifier: Literal[
        "sma_crossover", "momentum", "mean_reversion", "pairs_trading"
    ]
    version: str = Field(min_length=1, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        return _non_blank_name(value)

    @field_validator("parameters")
    @classmethod
    def parameters_must_be_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        import json

        try:
            json.dumps(value, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("parameters must contain only finite JSON values.") from exc
        return value


class StrategyVersionRead(BaseModel):
    id: UUID
    version: str
    identifier: str
    parameters: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StrategyRead(BaseModel):
    id: UUID
    project_id: UUID | None
    name: str
    description: str | None
    created_at: datetime
    versions: list[StrategyVersionRead]

    model_config = ConfigDict(from_attributes=True)


class BacktestCreate(APIModel):
    strategy_version_id: UUID
    symbols: list[str] = Field(min_length=1, max_length=20)
    start_date: date
    end_date: date
    initial_capital: float = Field(gt=0)
    brokerage_rate: float = Field(default=0.0, ge=0)
    transaction_cost_rate: float = Field(default=0.0, ge=0)
    slippage_rate: float = Field(default=0.0, ge=0, lt=1)
    max_participation_rate: float = Field(default=1.0, gt=0, le=1)
    max_position_fraction: float = Field(default=0.25, gt=0, le=1)
    max_gross_leverage: float = Field(default=1.0, gt=0)
    allow_short: bool = True
    periods_per_year: int = Field(default=252, ge=1)
    risk_free_rate: float = Field(default=0.0, gt=-1)
    worker_timeout_seconds: float = Field(default=120.0, gt=0, le=600)

    @field_validator("symbols")
    @classmethod
    def unique_symbols(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("symbols must be unique.")
        if any(not symbol.strip() for symbol in values):
            raise ValueError("symbols cannot contain blank values.")
        return values

    @model_validator(mode="after")
    def dates_and_domain_config_are_valid(self) -> "BacktestCreate":
        if self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date.")
        BacktestConfig(
            initial_capital=self.initial_capital,
            start_date=self.start_date,
            end_date=self.end_date,
            brokerage_rate=self.brokerage_rate,
            transaction_cost_rate=self.transaction_cost_rate,
            slippage_rate=self.slippage_rate,
            max_participation_rate=self.max_participation_rate,
            max_position_fraction=self.max_position_fraction,
            max_gross_leverage=self.max_gross_leverage,
            allow_short=self.allow_short,
            periods_per_year=self.periods_per_year,
            risk_free_rate=self.risk_free_rate,
            worker_timeout_seconds=self.worker_timeout_seconds,
        )
        return self

    def config_payload(self) -> dict[str, Any]:
        return {
            "initial_capital": self.initial_capital,
            "brokerage_rate": self.brokerage_rate,
            "transaction_cost_rate": self.transaction_cost_rate,
            "slippage_rate": self.slippage_rate,
            "max_participation_rate": self.max_participation_rate,
            "max_position_fraction": self.max_position_fraction,
            "max_gross_leverage": self.max_gross_leverage,
            "allow_short": self.allow_short,
            "periods_per_year": self.periods_per_year,
            "risk_free_rate": self.risk_free_rate,
            "worker_timeout_seconds": self.worker_timeout_seconds,
        }


class BacktestRunRead(BaseModel):
    id: UUID
    strategy_version_id: UUID
    symbols: list[str]
    start_date: date
    end_date: date
    initial_capital: float
    status: Literal["queued", "running", "completed", "failed"]
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BacktestResultsRead(BaseModel):
    run_id: UUID
    status: str
    results: dict[str, Any] | None


class PortfolioOptimizeRequest(APIModel):
    name: str = Field(default="Optimized portfolio", min_length=1, max_length=120)
    symbols: list[str] = Field(min_length=2, max_length=20)
    start_date: date
    end_date: date
    investment_capital: float = Field(gt=0)
    objective: Literal["minimum_variance", "maximum_sharpe"] = "maximum_sharpe"
    min_weight: float | dict[str, float] = 0.0
    max_weight: float | dict[str, float] = 1.0
    risk_free_rate: float = Field(default=0.0, gt=-1)
    periods_per_year: int = Field(default=252, ge=1)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        return _non_blank_name(value)

    @field_validator("symbols")
    @classmethod
    def unique_symbols(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("symbols must be unique.")
        if any(not symbol.strip() for symbol in values):
            raise ValueError("symbols cannot contain blank values.")
        return values

    @model_validator(mode="after")
    def validate_dates_and_weight_bounds(self) -> "PortfolioOptimizeRequest":
        if self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date.")
        _validate_weight_bound(self.min_weight, "min_weight", self.symbols)
        _validate_weight_bound(self.max_weight, "max_weight", self.symbols)
        for symbol in self.symbols:
            minimum = _bound_for(self.min_weight, symbol, 0.0)
            maximum = _bound_for(self.max_weight, symbol, 1.0)
            if minimum > maximum:
                raise ValueError(f"Minimum weight exceeds maximum weight for {symbol}.")
        return self


class PortfolioHoldingRead(BaseModel):
    symbol: str
    weight: float
    allocation: float

    model_config = ConfigDict(from_attributes=True)


class PortfolioRead(BaseModel):
    id: UUID
    name: str
    symbols: list[str]
    start_date: date
    end_date: date
    investment_capital: float
    objective: str
    expected_return: float
    volatility: float
    sharpe_ratio: float | None
    holdings: list[PortfolioHoldingRead]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PortfolioOptimizeRead(PortfolioRead):
    pass


class RiskRead(BaseModel):
    portfolio_id: UUID
    confidence: float
    historical_var: float
    historical_expected_shortfall: float
    parametric_var: float
    parametric_expected_shortfall: float
    maximum_drawdown: float
    annualized_volatility: float
    downside_deviation: float


def _validate_weight_bound(
    bound: float | dict[str, float], name: str, symbols: list[str]
) -> None:
    if isinstance(bound, dict):
        unknown = set(bound).difference(symbols)
        if unknown:
            raise ValueError(f"{name} contains unselected symbols: {sorted(unknown)}")
        values = list(bound.values())
    else:
        values = [bound]
    for value in values:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not 0 <= value <= 1
        ):
            raise ValueError(f"{name} values must be finite numbers in [0, 1].")


def _bound_for(
    bound: float | dict[str, float], symbol: str, default: float
) -> float:
    if isinstance(bound, dict):
        return bound.get(symbol, default)
    return bound
