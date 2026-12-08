# QuantEdge Portfolio Optimization and Risk Engine

## Install

The portfolio package uses the project's existing NumPy, pandas, and SciPy
dependencies. From the repository root:

```powershell
python -m pip install -e ".[dev]"
python -m pytest
```

## Input data and conventions

Import functions from `quantedge.portfolio`. Estimators accept a sorted,
unique-indexed `pandas.DataFrame` of periodic simple asset returns, with one
asset per column. Returns must be decimals (`0.01` means 1%). Missing rows are
handled listwise for expected-return and covariance estimation, yielding one
consistent sample and a positive-semidefinite sample covariance when the data
is valid. At least two complete rows are required.

The optimization layer annualizes the arithmetic sample mean and sample
covariance by `periods_per_year` (252 by default). These are historical
estimates, not forecasts or guarantees. The maximum-Sharpe `risk_free_rate` is
an annual decimal assumption. Return/risk estimates and the optimized weights
are therefore in-sample.

## Construct and allocate portfolios

```python
from datetime import date
import pandas as pd

from quantedge.data import get_multiple_stocks
from quantedge.portfolio import (
    PortfolioConstraints,
    allocate_capital,
    equal_weight_portfolio,
    maximum_sharpe_portfolio,
    minimum_variance_portfolio,
    user_defined_portfolio,
)
from quantedge.research import simple_returns

prices = get_multiple_stocks(
    ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"],
    date(2020, 1, 1),
    date(2024, 12, 31),
).pivot(index="date", columns="symbol", values="adjusted_close").sort_index()
returns = simple_returns(prices).dropna(how="all")

equal = equal_weight_portfolio(["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"])
custom = user_defined_portfolio(
    {"RELIANCE.NS": 0.4, "TCS.NS": 0.35, "HDFCBANK.NS": 0.25},
    min_weight=0.1,
    max_weight=0.6,
)

constraints = PortfolioConstraints(min_weight=0.05, max_weight=0.5)
minimum_variance = minimum_variance_portfolio(returns, constraints=constraints)
maximum_sharpe = maximum_sharpe_portfolio(
    returns, constraints=constraints, risk_free_rate=0.04
)
rupee_allocations = allocate_capital(maximum_sharpe.weights, 1_000_000)
```

`user_defined_portfolio` validates weights; it does not normalize or repair
them. By default weights must be non-negative and sum to one. Minimum and
maximum bounds may be scalar or asset-specific mappings. `allocate_capital`
multiplies valid weights by positive investment capital; fractional shares,
cash reserves, taxes, and brokerage are not modeled.

## Markowitz optimization

- Expected return estimate: annual arithmetic mean
  `periods_per_year * mean(periodic returns)`.
- Covariance estimate: annualized sample covariance
  `periods_per_year * sample_covariance(periodic returns)`.
- Minimum variance solves `min w.T @ covariance @ w`.
- Maximum Sharpe solves `max (w.T @ expected_returns - risk_free_rate) /
  sqrt(w.T @ covariance @ w)`.
- Target return minimizes variance subject to the target expected return.
- The efficient frontier solves target-return problems across the feasible
  return range.

All optimizers are fully invested and long-only, with `0 <= weight <= 1`.
`PortfolioConstraints` supports per-asset as well as common minimum and
maximum weights. Feasibility is checked before solving; an infeasible bound
set or target return raises `ValueError`. SLSQP results are checked against
budget and bound constraints before being returned. Zero-volatility
maximum-Sharpe portfolios are rejected because their Sharpe ratio is
undefined.

`OptimizationResult` provides named weights, historical expected return,
volatility, Sharpe estimate, objective name, and `allocation(capital)`.
`efficient_frontier` returns one row per target, including its allocation.

## CAPM

`asset_betas`, `portfolio_beta`, and `capm_expected_returns` use
caller-supplied benchmark returns and CAPM assumptions. Betas are historical
covariance/variance estimates; CAPM expected returns are model outputs:
`risk_free_rate + beta * (expected_market_return - risk_free_rate)`.
All CAPM inputs must use the same return frequency. QuantEdge does not
download, hardcode, or claim to license NIFTY 50 data; provide an appropriate
benchmark series yourself.

## Risk analytics

Risk functions accept periodic portfolio return series:

- Historical VaR: negative empirical `(1 - confidence)` return quantile.
- Historical expected shortfall: negative average return at or below that
  quantile.
- Parametric VaR and expected shortfall: normal-distribution estimates using
  sample mean and sample standard deviation.
- Monte Carlo VaR: bootstrap resampling of observed periodic portfolio returns.
- Maximum drawdown: worst peak-to-trough loss, with initial wealth (1.0)
  included as the starting peak.
- Portfolio volatility and tracking error: sample standard deviation,
  annualized by `sqrt(periods_per_year)`.
- Downside deviation: annualized root-mean-square return shortfall below the
  supplied periodic target.
- Beta: historical covariance of aligned portfolio and benchmark returns
  divided by benchmark return variance.

VaR and expected shortfall are reported as loss fractions; they can be
negative when the estimated lower-tail return is positive. Confidence must be
strictly between zero and one. These measures are historical/model estimates,
not loss limits.

## Monte Carlo scenario simulation

```python
from quantedge.portfolio import (
    estimate_covariance_matrix,
    estimate_expected_returns,
    simulate_portfolio,
)

annual_expected_returns = estimate_expected_returns(returns)
annual_covariance = estimate_covariance_matrix(returns)
annual_volatilities = pd.Series(
    annual_covariance.to_numpy().diagonal() ** 0.5,
    index=annual_covariance.index,
)
historical_correlation = annual_covariance.div(annual_volatilities, axis=0).div(
    annual_volatilities, axis=1
)
scenarios = simulate_portfolio(
    weights=maximum_sharpe.weights,
    expected_returns=annual_expected_returns,
    volatilities=annual_volatilities,
    correlation=historical_correlation,
    initial_capital=1_000_000,
    periods=252,
    periods_per_year=252,
    simulations=10_000,
    random_seed=42,
)
terminal_values = scenarios.terminal_values
```

The simulator assumes correlated lognormal asset returns, constant annual
arithmetic return and volatility assumptions, a constant correlation matrix,
and fixed-weight rebalancing at every simulated period. Arithmetic means are
converted to log drift; asset prices remain non-negative. If no correlation
matrix is supplied, assets are assumed independent. The simulation requires
long-only fully invested weights and validates the correlation matrix for
symmetry and positive semidefiniteness. A fixed seed makes paths reproducible.

This model does not capture fat tails, changing correlations/volatility,
serial dependence, liquidity, costs, taxes, changing holdings between
rebalances, or market-impact constraints. Simulation output is a scenario
distribution under assumptions, not a forecast.

## Portfolio comparison

`compare_portfolios(asset_returns, benchmark_returns, ...)` reports equal
weight, minimum variance, maximum Sharpe, and a `nifty_50_benchmark` row. The
benchmark return series is required from the caller; the label does not mean
data is supplied by the package. Metrics include annualized arithmetic return
and volatility, Sharpe, historical VaR/expected shortfall, maximum drawdown,
tracking error, and beta. Optimized weights and reported historical metrics
use the same input sample, so comparisons are in-sample. The equal-weight
baseline is not constrained by optimizer-specific bounds.

## Tests

Run the offline unit suite with:

```powershell
python -m pytest
```

The portfolio tests use deterministic arrays and do not call a market-data
provider or require internet access.
