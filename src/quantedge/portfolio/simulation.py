"""Reproducible correlated-lognormal portfolio scenario simulation."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from quantedge.portfolio._validation import (
    validate_finite_scalar,
    validate_periods,
    validate_weights,
)


@dataclass(frozen=True)
class MonteCarloResult:
    """Simulated equity paths and assumptions for one scenario run."""

    equity_paths: pd.DataFrame
    terminal_values: pd.Series
    assumptions: dict[str, object]


def simulate_portfolio(
    weights: pd.Series,
    expected_returns: pd.Series,
    volatilities: pd.Series,
    *,
    correlation: pd.DataFrame | None = None,
    initial_capital: float = 100_000.0,
    periods: int = 252,
    periods_per_year: int = 252,
    simulations: int = 10_000,
    random_seed: int | None = None,
) -> MonteCarloResult:
    """Simulate fixed-rebalanced portfolio paths under correlated lognormal assets.

    Expected returns and volatilities are annual arithmetic return and
    annualized standard-deviation assumptions. The model converts the
    arithmetic mean to log drift, assumes constant parameters and correlation,
    and rebalances to fixed weights each simulated period.
    """
    named_weights = validate_weights(weights, fully_invested=True, allow_short=False)
    if (named_weights < 0).any():
        raise ValueError("Monte Carlo portfolio simulation is long-only.")
    mean = _aligned_assumptions(expected_returns, named_weights.index, "expected_returns")
    volatility = _aligned_assumptions(volatilities, named_weights.index, "volatilities")
    if (mean <= -1).any():
        raise ValueError("Expected returns must be greater than -100%.")
    if (volatility < 0).any():
        raise ValueError("Volatilities cannot be negative.")
    capital = validate_finite_scalar(initial_capital, "initial_capital")
    if capital <= 0:
        raise ValueError("initial_capital must be positive.")
    if isinstance(periods, bool) or not isinstance(periods, int) or periods < 1:
        raise ValueError("periods must be a positive integer.")
    if (
        isinstance(simulations, bool)
        or not isinstance(simulations, int)
        or simulations < 1
    ):
        raise ValueError("simulations must be a positive integer.")
    validate_periods(periods_per_year)
    if random_seed is not None and (
        isinstance(random_seed, bool) or not isinstance(random_seed, int)
    ):
        raise TypeError("random_seed must be an integer or None.")

    assets = list(named_weights.index)
    correlation_matrix = _correlation_matrix(correlation, assets)
    annual_covariance = correlation_matrix * np.outer(
        volatility.to_numpy(), volatility.to_numpy()
    )
    eigenvalues, eigenvectors = np.linalg.eigh(annual_covariance)
    scale = max(float(np.max(np.abs(eigenvalues))), 1.0)
    if eigenvalues.min() < -1e-10 * scale:
        raise ValueError("Return covariance assumptions must be positive semidefinite.")
    square_root = eigenvectors @ np.diag(np.sqrt(np.maximum(eigenvalues, 0.0)))

    annual_log_drift = np.log1p(mean.to_numpy()) - 0.5 * volatility.to_numpy() ** 2
    generator = np.random.default_rng(random_seed)
    standard_normal = generator.standard_normal(
        size=(simulations, periods, len(assets))
    )
    log_returns = (
        annual_log_drift / periods_per_year
        + (standard_normal @ square_root.T) / np.sqrt(periods_per_year)
    )
    with np.errstate(over="ignore", invalid="ignore"):
        asset_returns = np.expm1(log_returns)
        portfolio_returns = asset_returns @ named_weights.to_numpy()
        equity = capital * np.cumprod(1 + portfolio_returns, axis=1)
    if not np.isfinite(equity).all():
        raise ValueError("Simulation overflowed; reduce assumptions or horizon.")
    equity_paths = np.column_stack(
        [np.full(simulations, capital, dtype=float), equity]
    )
    paths = pd.DataFrame(
        equity_paths,
        index=pd.RangeIndex(simulations, name="simulation"),
        columns=pd.RangeIndex(periods + 1, name="period"),
    )
    terminal = paths.iloc[:, -1].rename("terminal_value")
    assumptions: dict[str, object] = {
        "return_model": "correlated lognormal asset returns with fixed-weight rebalancing",
        "expected_returns_annual_arithmetic": mean.to_dict(),
        "volatilities_annualized": volatility.to_dict(),
        "correlation": pd.DataFrame(
            correlation_matrix, index=assets, columns=assets
        ).to_dict(),
        "periods": periods,
        "periods_per_year": periods_per_year,
        "simulations": simulations,
        "initial_capital": capital,
        "random_seed": random_seed,
        "weights": named_weights.to_dict(),
    }
    return MonteCarloResult(paths, terminal, assumptions)


def _aligned_assumptions(
    values: pd.Series, assets: pd.Index, name: str
) -> pd.Series:
    if not isinstance(values, pd.Series):
        raise TypeError(f"{name} must be a pandas Series indexed by asset.")
    if not values.index.is_unique:
        raise ValueError(f"{name} asset indexes must be unique.")
    if set(values.index) != set(assets):
        raise ValueError(f"{name} must contain exactly the portfolio assets.")
    aligned = pd.to_numeric(values.reindex(assets), errors="coerce").astype(float)
    if not np.isfinite(aligned.to_numpy()).all():
        raise ValueError(f"{name} values must be finite numeric values.")
    return aligned


def _correlation_matrix(
    correlation: pd.DataFrame | None, assets: list[str]
) -> np.ndarray:
    if correlation is None:
        return np.eye(len(assets))
    if not isinstance(correlation, pd.DataFrame):
        raise TypeError("correlation must be a DataFrame or None.")
    if (
        not correlation.index.is_unique
        or not correlation.columns.is_unique
        or set(correlation.index) != set(assets)
        or set(correlation.columns) != set(assets)
    ):
        raise ValueError("Correlation labels must match the portfolio assets.")
    aligned = correlation.reindex(index=assets, columns=assets).to_numpy(dtype=float)
    if not np.isfinite(aligned).all():
        raise ValueError("Correlation values must be finite.")
    if not np.allclose(aligned, aligned.T, atol=1e-10, rtol=0):
        raise ValueError("Correlation matrix must be symmetric.")
    if not np.allclose(np.diag(aligned), 1.0, atol=1e-10, rtol=0):
        raise ValueError("Correlation matrix diagonal values must equal one.")
    if (np.abs(aligned) > 1 + 1e-10).any():
        raise ValueError("Correlation values must be between -1 and 1.")
    eigenvalues = np.linalg.eigvalsh(aligned)
    if eigenvalues.min() < -1e-10:
        raise ValueError("Correlation matrix must be positive semidefinite.")
    return aligned
