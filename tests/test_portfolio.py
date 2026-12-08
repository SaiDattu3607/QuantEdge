from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from quantedge.portfolio import (
    PortfolioConstraints,
    allocate_capital,
    asset_betas,
    capm_expected_returns,
    compare_portfolios,
    downside_deviation,
    efficient_frontier,
    equal_weight_portfolio,
    estimate_covariance_matrix,
    estimate_expected_returns,
    expected_shortfall,
    historical_var,
    maximum_drawdown,
    maximum_sharpe_portfolio,
    minimum_variance_portfolio,
    monte_carlo_var,
    parametric_expected_shortfall,
    parametric_var,
    portfolio_beta,
    portfolio_expected_return,
    portfolio_volatility,
    simulate_portfolio,
    target_return_portfolio,
    tracking_error,
    user_defined_portfolio,
)


def sample_returns() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "A": [0.01, -0.02, 0.03, -0.01, 0.04, 0.02],
            "B": [0.02, 0.01, -0.01, 0.03, 0.00, 0.04],
            "C": [-0.01, 0.02, 0.00, 0.01, -0.02, 0.03],
        },
        index=pd.date_range("2024-01-01", periods=6, freq="D"),
    )


def test_equal_and_user_weights_and_capital_allocations() -> None:
    equal = equal_weight_portfolio(["A", "B", "C"])
    assert equal.sum() == pytest.approx(1)
    assert equal.to_list() == pytest.approx([1 / 3] * 3)
    allocations = allocate_capital(equal, 900)
    assert allocations.sum() == pytest.approx(900)

    custom = user_defined_portfolio(
        {"A": 0.5, "B": 0.3, "C": 0.2},
        min_weight={"A": 0.4},
        max_weight=0.6,
    )
    assert custom.sum() == pytest.approx(1)
    with pytest.raises(ValueError, match="violates configured bounds"):
        user_defined_portfolio({"A": 0.7, "B": 0.2, "C": 0.1}, max_weight=0.6)
    with pytest.raises(ValueError, match="sum to one"):
        user_defined_portfolio({"A": 0.4, "B": 0.3, "C": 0.2})


def test_expected_return_and_covariance_estimators_use_complete_rows() -> None:
    returns = sample_returns()
    returns.loc[returns.index[-1], "C"] = np.nan
    expected = estimate_expected_returns(returns, periods_per_year=2)
    covariance = estimate_covariance_matrix(returns, periods_per_year=2)
    complete = returns.dropna()

    assert expected.loc["A"] == pytest.approx(complete["A"].mean() * 2)
    assert covariance.loc["A", "B"] == pytest.approx(
        complete["A"].cov(complete["B"]) * 2
    )
    assert np.linalg.eigvalsh(covariance.to_numpy()).min() >= -1e-12


def test_minimum_variance_and_maximum_sharpe_respect_bounds() -> None:
    returns = sample_returns()
    constraints = PortfolioConstraints(
        min_weight={"A": 0.1, "B": 0.1, "C": 0.1},
        max_weight={"A": 0.6, "B": 0.7, "C": 0.5},
    )
    minimum = minimum_variance_portfolio(
        returns, constraints=constraints, periods_per_year=12
    )
    maximum = maximum_sharpe_portfolio(
        returns,
        constraints=constraints,
        periods_per_year=12,
        risk_free_rate=0.01,
    )
    for result in (minimum, maximum):
        assert result.weights.sum() == pytest.approx(1)
        assert (result.weights >= 0.1 - 1e-7).all()
        assert result.weights["A"] <= 0.6 + 1e-7
        assert result.volatility >= 0
    assert minimum.objective == "minimum_variance"
    assert maximum.objective == "maximum_sharpe"
    assert minimum.allocation(1000).sum() == pytest.approx(1000)


def test_maximum_sharpe_matches_dense_two_asset_reference_grid() -> None:
    generator = np.random.default_rng(42)
    returns = pd.DataFrame(
        {
            "A": generator.normal(0.0005, 0.008, 500),
            "B": generator.normal(0.001, 0.015, 500),
        }
    )
    risk_free_rate = 0.01
    result = maximum_sharpe_portfolio(
        returns, risk_free_rate=risk_free_rate
    )
    means = returns.mean().to_numpy() * 252
    covariance = returns.cov().to_numpy() * 252
    grid_a = np.linspace(0, 1, 10_001)
    grid_weights = np.column_stack([grid_a, 1 - grid_a])
    grid_returns = grid_weights @ means
    grid_volatility = np.sqrt(
        np.einsum("ni,ij,nj->n", grid_weights, covariance, grid_weights)
    )
    grid_sharpe = (grid_returns - risk_free_rate) / grid_volatility

    assert result.sharpe_ratio >= grid_sharpe.max() - 1e-7


def test_optimization_detects_infeasible_bounds_and_target_returns() -> None:
    returns = sample_returns()[["A", "B"]]
    with pytest.raises(ValueError, match="infeasible"):
        minimum_variance_portfolio(
            returns,
            constraints=PortfolioConstraints(min_weight=0.6),
        )
    with pytest.raises(ValueError, match="infeasible"):
        target_return_portfolio(returns, 100.0)


def test_target_return_and_efficient_frontier_satisfy_constraints() -> None:
    returns = sample_returns()
    means = estimate_expected_returns(returns, periods_per_year=10)
    minimum_return = float(means.min())
    maximum_return = float(means.max())
    target = (minimum_return + maximum_return) / 2

    result = target_return_portfolio(
        returns, target, periods_per_year=10,
        constraints=PortfolioConstraints(max_weight=0.8),
    )
    frontier = efficient_frontier(
        returns,
        points=5,
        periods_per_year=10,
        constraints=PortfolioConstraints(max_weight=0.8),
    )

    assert result.expected_return == pytest.approx(target, abs=1e-7)
    assert result.weights.sum() == pytest.approx(1)
    assert len(frontier) == 5
    assert frontier["expected_return"].is_monotonic_increasing
    assert all(sum(weights.values()) == pytest.approx(1) for weights in frontier["weights"])


def test_zero_volatility_minimum_variance_and_sharpe_edge_case() -> None:
    returns = pd.DataFrame({"A": [0.0, 0.0, 0.0], "B": [0.0, 0.0, 0.0]})
    minimum = minimum_variance_portfolio(returns)
    assert minimum.volatility == pytest.approx(0)
    assert np.isnan(minimum.sharpe_ratio)
    with pytest.raises(ValueError, match="zero-volatility"):
        maximum_sharpe_portfolio(returns)


def test_var_expected_shortfall_drawdown_and_deviation_match_known_values() -> None:
    returns = pd.Series([-0.1, 0.0, 0.1, 0.2])
    assert historical_var(returns, confidence=0.75) == pytest.approx(0.025)
    assert expected_shortfall(returns, confidence=0.75) == pytest.approx(0.1)
    mean = returns.mean()
    sigma = returns.std(ddof=1)
    assert parametric_var(returns, 0.95) == pytest.approx(
        -(mean + sigma * norm.ppf(0.05))
    )
    assert parametric_expected_shortfall(returns, 0.95) == pytest.approx(
        -mean + sigma * norm.pdf(norm.ppf(0.05)) / 0.05
    )
    assert maximum_drawdown(pd.Series([-0.1, 0.1])) == pytest.approx(-0.1)
    assert maximum_drawdown(pd.Series([0.1, -0.2, 0.1])) == pytest.approx(-0.2)
    assert portfolio_volatility(returns, periods_per_year=4) == pytest.approx(
        sigma * 2
    )
    assert downside_deviation(returns, periods_per_year=4) == pytest.approx(
        np.sqrt((0.1**2) / 4) * 2
    )
    assert historical_var(pd.Series([-1.0])) == pytest.approx(1.0)
    assert maximum_drawdown(pd.Series([-1.0])) == pytest.approx(-1.0)
    with pytest.raises(ValueError, match="At least 2"):
        parametric_var(pd.Series([0.01]))


def test_monte_carlo_var_is_reproducible() -> None:
    returns = pd.Series(np.linspace(-0.1, 0.1, 100))
    first = monte_carlo_var(returns, simulations=5000, random_seed=42)
    second = monte_carlo_var(returns, simulations=5000, random_seed=42)
    assert first == second


def test_tracking_error_and_capm_beta_use_aligned_returns() -> None:
    index = pd.RangeIndex(5)
    benchmark = pd.Series([-0.02, -0.01, 0.0, 0.01, 0.02], index=index)
    asset = 0.01 + 1.5 * benchmark
    asset_returns = pd.DataFrame({"A": asset, "B": benchmark * 0.5}, index=index)
    weights = pd.Series({"A": 0.6, "B": 0.4})
    portfolio = asset_returns.dot(weights)

    assert portfolio_beta(asset_returns, weights, benchmark) == pytest.approx(1.1)
    assert asset_betas(asset_returns, benchmark)["A"] == pytest.approx(1.5)
    assert tracking_error(portfolio, benchmark, periods_per_year=4) == pytest.approx(
        (portfolio - benchmark).std(ddof=1) * 2
    )
    assert portfolio_expected_return(weights, pd.Series({"A": 0.1, "B": 0.05})) == pytest.approx(
        0.08
    )
    capm = capm_expected_returns(
        pd.Series({"A": 1.5, "B": 0.5}),
        risk_free_rate=0.02,
        expected_market_return=0.08,
    )
    assert capm["A"] == pytest.approx(0.11)
    assert capm["B"] == pytest.approx(0.05)


def test_monte_carlo_paths_are_reproducible_and_zero_volatility_is_deterministic() -> None:
    weights = pd.Series({"A": 0.6, "B": 0.4})
    means = pd.Series({"A": 0.08, "B": 0.03})
    vols = pd.Series({"A": 0.2, "B": 0.1})
    correlation = pd.DataFrame([[1.0, 0.25], [0.25, 1.0]], index=weights.index, columns=weights.index)
    first = simulate_portfolio(
        weights,
        means,
        vols,
        correlation=correlation,
        periods=12,
        periods_per_year=12,
        simulations=100,
        random_seed=7,
    )
    second = simulate_portfolio(
        weights,
        means,
        vols,
        correlation=correlation,
        periods=12,
        periods_per_year=12,
        simulations=100,
        random_seed=7,
    )
    pd.testing.assert_frame_equal(first.equity_paths, second.equity_paths)

    deterministic = simulate_portfolio(
        pd.Series({"A": 1.0}),
        pd.Series({"A": 0.05}),
        pd.Series({"A": 0.0}),
        periods=4,
        periods_per_year=4,
        simulations=5,
        random_seed=1,
    )
    assert deterministic.terminal_values.to_numpy() == pytest.approx(
        np.full(5, 100_000 * 1.05)
    )


def test_portfolio_comparison_includes_benchmark_and_allocation_types() -> None:
    assets = sample_returns()
    benchmark = (assets["A"] + assets["B"]) / 2
    result = compare_portfolios(
        assets,
        benchmark,
        constraints=PortfolioConstraints(max_weight=0.8),
        periods_per_year=12,
    )

    assert set(result.weights.index) == {
        "equal_weight",
        "minimum_variance",
        "maximum_sharpe",
        "nifty_50_benchmark",
    }
    assert result.weights.loc["equal_weight"].sum() == pytest.approx(1)
    assert result.metrics.loc["nifty_50_benchmark", "tracking_error"] == pytest.approx(0)
