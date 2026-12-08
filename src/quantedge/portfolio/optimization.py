"""Long-only mean-variance optimization and efficient-frontier construction."""

from dataclasses import dataclass
from collections.abc import Mapping

import numpy as np
import pandas as pd
from scipy.optimize import OptimizeResult as SciPyOptimizeResult
from scipy.optimize import linprog, minimize

from quantedge.portfolio._validation import (
    expand_bound,
    validate_asset_returns,
    validate_finite_scalar,
    validate_periods,
)


@dataclass(frozen=True)
class PortfolioConstraints:
    """Fully invested long-only bounds, scalar or specified per asset."""

    min_weight: float | Mapping[str, float] = 0.0
    max_weight: float | Mapping[str, float] = 1.0


@dataclass(frozen=True)
class OptimizationResult:
    """Allocation and annualized in-sample mean-variance estimates."""

    weights: pd.Series
    expected_return: float
    volatility: float
    sharpe_ratio: float
    objective: str

    def allocation(self, investment_capital: float) -> pd.Series:
        """Return currency allocations for a positive investment amount."""
        if (
            isinstance(investment_capital, bool)
            or not isinstance(investment_capital, (int, float, np.number))
            or not np.isfinite(investment_capital)
            or investment_capital <= 0
        ):
            raise ValueError("investment_capital must be finite and positive.")
        return (self.weights * float(investment_capital)).rename("allocation")


def estimate_expected_returns(
    asset_returns: pd.DataFrame, periods_per_year: int = 252
) -> pd.Series:
    """Estimate annual arithmetic expected returns from complete observations."""
    validate_periods(periods_per_year)
    complete = validate_asset_returns(asset_returns)
    return (complete.mean() * periods_per_year).rename("expected_return")


def estimate_covariance_matrix(
    asset_returns: pd.DataFrame, periods_per_year: int = 252
) -> pd.DataFrame:
    """Estimate annual covariance from listwise-complete periodic returns."""
    validate_periods(periods_per_year)
    complete = validate_asset_returns(asset_returns)
    covariance = complete.cov(ddof=1) * periods_per_year
    covariance.index.name = "asset"
    covariance.columns.name = "asset"
    return covariance


def minimum_variance_portfolio(
    asset_returns: pd.DataFrame,
    *,
    constraints: PortfolioConstraints | None = None,
    periods_per_year: int = 252,
) -> OptimizationResult:
    """Find the fully invested long-only portfolio with minimum variance."""
    means, covariance, bounds = _moments_and_bounds(
        asset_returns, constraints, periods_per_year
    )
    initial = _feasible_point(bounds)
    matrix = covariance.to_numpy()
    result = minimize(
        lambda weights: float(weights @ matrix @ weights),
        initial,
        jac=lambda weights: 2 * matrix @ weights,
        method="SLSQP",
        bounds=bounds,
        constraints=[{"type": "eq", "fun": lambda weights: weights.sum() - 1}],
        options={"ftol": 1e-12, "maxiter": 1000},
    )
    weights = _validated_solution(result, bounds)
    return _result(weights, means, covariance, 0.0, "minimum_variance")


def maximum_sharpe_portfolio(
    asset_returns: pd.DataFrame,
    *,
    risk_free_rate: float = 0.0,
    constraints: PortfolioConstraints | None = None,
    periods_per_year: int = 252,
) -> OptimizationResult:
    """Maximize annualized Sharpe ratio for annualized arithmetic estimates."""
    risk_free_rate = validate_finite_scalar(risk_free_rate, "risk_free_rate")
    means, covariance, bounds = _moments_and_bounds(
        asset_returns, constraints, periods_per_year
    )
    matrix = covariance.to_numpy()
    initial_points = [_feasible_point(bounds)]
    minimum_variance = minimum_variance_portfolio(
        asset_returns, constraints=constraints, periods_per_year=periods_per_year
    )
    initial_points.append(minimum_variance.weights.to_numpy())
    equal = _feasible_equal_start(bounds)
    if equal is not None:
        initial_points.append(equal)

    def negative_sharpe(weights: np.ndarray) -> float:
        variance = float(weights @ matrix @ weights)
        if variance <= 1e-24:
            return 1e12
        return -float((means.to_numpy() @ weights - risk_free_rate) / np.sqrt(variance))

    def gradient(weights: np.ndarray) -> np.ndarray:
        variance = float(weights @ matrix @ weights)
        if variance <= 1e-24:
            return np.zeros_like(weights)
        excess = float(means.to_numpy() @ weights - risk_free_rate)
        return -means.to_numpy() / np.sqrt(variance) + (
            excess * (matrix @ weights) / variance**1.5
        )

    candidates = []
    for initial in initial_points:
        result = minimize(
            negative_sharpe,
            initial,
            jac=gradient,
            method="SLSQP",
            bounds=bounds,
            constraints=[{"type": "eq", "fun": lambda weights: weights.sum() - 1}],
            options={"ftol": 1e-12, "maxiter": 1500},
        )
        try:
            weights = _validated_solution(result, bounds)
        except ValueError:
            continue
        candidates.append((negative_sharpe(weights), weights))
    if not candidates:
        raise ValueError("Maximum-Sharpe optimization failed to find a feasible solution.")
    _, weights = min(candidates, key=lambda candidate: candidate[0])
    final = _result(weights, means, covariance, risk_free_rate, "maximum_sharpe")
    if final.volatility <= 1e-12:
        raise ValueError("Sharpe ratio is undefined for a zero-volatility portfolio.")
    return final


def target_return_portfolio(
    asset_returns: pd.DataFrame,
    target_return: float,
    *,
    constraints: PortfolioConstraints | None = None,
    periods_per_year: int = 252,
) -> OptimizationResult:
    """Find the minimum-variance allocation at an annual expected return."""
    target_return = validate_finite_scalar(target_return, "target_return")
    means, covariance, bounds = _moments_and_bounds(
        asset_returns, constraints, periods_per_year
    )
    mean_values = means.to_numpy()
    minimum_return, maximum_return = _feasible_return_range(mean_values, bounds)
    tolerance = 1e-9
    if target_return < minimum_return - tolerance or target_return > maximum_return + tolerance:
        raise ValueError(
            f"Target return is infeasible; feasible range is "
            f"[{minimum_return:.10g}, {maximum_return:.10g}]."
        )
    if np.isclose(minimum_return, maximum_return, atol=tolerance, rtol=0):
        weights = _feasible_point(bounds)
        return _result(weights, means, covariance, 0.0, "target_return")

    start = linprog(
        np.zeros(len(bounds)),
        A_eq=np.vstack([np.ones(len(bounds)), mean_values]),
        b_eq=np.array([1.0, target_return]),
        bounds=bounds,
        method="highs",
    )
    if not start.success:
        raise ValueError("Target-return constraints are infeasible.")
    matrix = covariance.to_numpy()
    result = minimize(
        lambda weights: float(weights @ matrix @ weights),
        start.x,
        jac=lambda weights: 2 * matrix @ weights,
        method="SLSQP",
        bounds=bounds,
        constraints=[
            {"type": "eq", "fun": lambda weights: weights.sum() - 1},
            {
                "type": "eq",
                "fun": lambda weights: float(mean_values @ weights - target_return),
            },
        ],
        options={"ftol": 1e-12, "maxiter": 1500},
    )
    weights = _validated_solution(result, bounds)
    if not np.isclose(mean_values @ weights, target_return, atol=1e-7, rtol=0):
        raise ValueError("Optimizer did not satisfy the requested target return.")
    return _result(weights, means, covariance, 0.0, "target_return")


def efficient_frontier(
    asset_returns: pd.DataFrame,
    *,
    points: int = 25,
    constraints: PortfolioConstraints | None = None,
    periods_per_year: int = 252,
) -> pd.DataFrame:
    """Generate minimum-volatility allocations over the feasible return range."""
    if isinstance(points, bool) or not isinstance(points, int) or points < 2:
        raise ValueError("points must be an integer of at least two.")
    means, _, bounds = _moments_and_bounds(
        asset_returns, constraints, periods_per_year
    )
    low, high = _feasible_return_range(means.to_numpy(), bounds)
    targets = np.linspace(low, high, points)
    rows = []
    for target in targets:
        result = target_return_portfolio(
            asset_returns,
            float(target),
            constraints=constraints,
            periods_per_year=periods_per_year,
        )
        rows.append(
            {
                "target_return": float(target),
                "expected_return": result.expected_return,
                "volatility": result.volatility,
                "sharpe_ratio": result.sharpe_ratio,
                "weights": result.weights.to_dict(),
            }
        )
    return pd.DataFrame(rows)


def _moments_and_bounds(
    asset_returns: pd.DataFrame,
    constraints: PortfolioConstraints | None,
    periods_per_year: int,
) -> tuple[pd.Series, pd.DataFrame, list[tuple[float, float]]]:
    validate_periods(periods_per_year)
    complete = validate_asset_returns(asset_returns)
    means = (complete.mean() * periods_per_year).rename("expected_return")
    covariance = complete.cov(ddof=1) * periods_per_year
    matrix = covariance.to_numpy(dtype=float)
    matrix = (matrix + matrix.T) / 2
    eigenvalues = np.linalg.eigvalsh(matrix)
    scale = max(float(np.max(np.abs(eigenvalues))), 1.0)
    if eigenvalues.min() < -1e-10 * scale:
        raise ValueError("Estimated covariance matrix is not positive semidefinite.")
    if eigenvalues.min() < 0:
        values, vectors = np.linalg.eigh(matrix)
        matrix = (vectors * np.maximum(values, 0)) @ vectors.T
        covariance = pd.DataFrame(matrix, index=means.index, columns=means.index)
    selected = constraints or PortfolioConstraints()
    if not isinstance(selected, PortfolioConstraints):
        raise TypeError("constraints must be PortfolioConstraints or None.")
    assets = list(means.index)
    lower = expand_bound(selected.min_weight, assets, 0.0, "min_weight")
    upper = expand_bound(selected.max_weight, assets, 1.0, "max_weight")
    for asset, lo, hi in zip(assets, lower, upper, strict=True):
        if lo < 0:
            raise ValueError(f"Long-only minimum weight for {asset!r} cannot be negative.")
        if hi > 1:
            raise ValueError(f"Long-only maximum weight for {asset!r} cannot exceed one.")
        if lo > hi:
            raise ValueError(f"Minimum weight exceeds maximum weight for {asset!r}.")
    bounds = list(zip(lower, upper, strict=True))
    _feasible_point(bounds)
    return means, covariance, bounds


def _feasible_point(bounds: list[tuple[float, float]]) -> np.ndarray:
    result = linprog(
        np.zeros(len(bounds)),
        A_eq=np.ones((1, len(bounds))),
        b_eq=np.array([1.0]),
        bounds=bounds,
        method="highs",
    )
    if not result.success:
        raise ValueError("Portfolio constraints are infeasible for a fully invested portfolio.")
    return result.x


def _feasible_equal_start(bounds: list[tuple[float, float]]) -> np.ndarray | None:
    values = np.full(len(bounds), 1 / len(bounds))
    if all(lower - 1e-12 <= value <= upper + 1e-12 for value, (lower, upper) in zip(values, bounds)):
        return values
    return None


def _feasible_return_range(
    expected_returns: np.ndarray, bounds: list[tuple[float, float]]
) -> tuple[float, float]:
    minimum = linprog(
        expected_returns,
        A_eq=np.ones((1, len(bounds))),
        b_eq=np.array([1.0]),
        bounds=bounds,
        method="highs",
    )
    maximum = linprog(
        -expected_returns,
        A_eq=np.ones((1, len(bounds))),
        b_eq=np.array([1.0]),
        bounds=bounds,
        method="highs",
    )
    if not minimum.success or not maximum.success:
        raise ValueError("Could not determine a feasible portfolio return range.")
    return float(minimum.fun), float(-maximum.fun)


def _validated_solution(
    result: SciPyOptimizeResult, bounds: list[tuple[float, float]]
) -> np.ndarray:
    if not result.success:
        raise ValueError(f"Portfolio optimization failed: {result.message}")
    weights = np.asarray(result.x, dtype=float)
    lower = np.array([bound[0] for bound in bounds])
    upper = np.array([bound[1] for bound in bounds])
    if (
        not np.isfinite(weights).all()
        or not np.isclose(weights.sum(), 1.0, atol=1e-7, rtol=0)
        or (weights < lower - 1e-7).any()
        or (weights > upper + 1e-7).any()
    ):
        raise ValueError("Optimizer returned weights outside configured constraints.")
    return np.clip(weights, lower, upper)


def _result(
    weights: np.ndarray,
    expected_returns: pd.Series,
    covariance: pd.DataFrame,
    risk_free_rate: float,
    objective: str,
) -> OptimizationResult:
    named_weights = pd.Series(weights, index=expected_returns.index, name="weight")
    expected = float(expected_returns @ named_weights)
    variance = float(named_weights.to_numpy() @ covariance.to_numpy() @ named_weights.to_numpy())
    volatility = float(np.sqrt(max(variance, 0.0)))
    sharpe = (
        float((expected - risk_free_rate) / volatility)
        if volatility > 1e-12
        else float("nan")
    )
    return OptimizationResult(named_weights, expected, volatility, sharpe, objective)
