# QuantEdge Quantitative Research Engine

## Install and run

The project runtime declares NumPy, pandas, SciPy, and Statsmodels for
quantitative calculations. From the repository root:

```powershell
python -m pip install -e ".[dev]"
python -m pytest
```

For Jupyter and notebook plots, install the optional extra:

```powershell
python -m pip install -e ".[notebooks]"
```

Ingest Phase 1 stock history before opening the studies:

```powershell
python scripts\download_data.py --start 2015-01-01 --end 2025-12-31
```

The notebooks read processed Parquet through the existing Phase 1 access
functions. They require all five supported symbols for the chosen date range.

## Library organization

Import calculations from `quantedge.research`. Research functions accept
`pandas.Series` or `pandas.DataFrame` values and do not read files, download
data, or depend on notebooks:

| Module | Functions |
| --- | --- |
| `returns` | `simple_returns`, `logarithmic_returns`, `cumulative_returns`, `annualized_returns`, `rolling_returns` |
| `volatility` | `historical_volatility`, `annualized_volatility`, `rolling_volatility`, `compare_volatility` |
| `correlation` | `pearson_correlation`, `spearman_correlation`, `covariance_matrix`, `rolling_correlation`, `correlation_heatmap_data` |
| `indicators` | `sma`, `ema`, `rsi`, `macd`, `bollinger_bands`, `average_true_range` |
| `capm` | `market_returns`, `stock_beta`, `capm_alpha`, `expected_return`, `capm_regression` |
| `statistics` | `descriptive_statistics`, `one_sample_t_test`, `two_sample_t_test`, `adf_stationarity_test`, `mean_confidence_interval`, `normality_tests`, `return_distribution_analysis` |
| `factors` | `momentum_factor`, `market_factor`, `size_factor` |

Example:

```python
from datetime import date
from quantedge.data import get_stock_data
from quantedge.research import annualized_returns, simple_returns

history = get_stock_data("RELIANCE.NS", date(2020, 1, 1), date(2024, 12, 31))
prices = history.set_index("date")["adjusted_close"]
returns = simple_returns(prices)
annual_return = annualized_returns(returns)
```

## Input and missing-data conventions

- Time series indexes must be unique and sorted in ascending order. Duplicate
  or unsorted inputs raise rather than being silently reordered.
- Inputs must be numeric. NaN values are allowed and are not filled. Infinite
  values are rejected.
- Price inputs must be positive. Simple returns below -100% are rejected.
- Return and price functions preserve the input index. Pairwise correlation and
  CAPM use overlapping observations; per-series volatility and annualized
  return use each series' observed values.
- Rolling calculations use trailing windows and require the complete number of
  valid observations in each window.
- Returns and risk-free rates are decimals (0.01 means 1%). Default annual
  frequency is 252 observations.

## Formulas and choices

### Returns and risk

- Simple return: `P[t] / P[t-1] - 1`.
- Log return: `log(P[t]) - log(P[t-1])`.
- Cumulative return: `cumprod(1 + r) - 1`.
- Geometric annualized return: `prod(1 + r) ** (periods_per_year / n) - 1`,
  where `n` counts observed returns.
- Historical volatility is sample standard deviation (`ddof=1`).
- Annualized volatility is periodic volatility multiplied by
  `sqrt(periods_per_year)`.
- Rolling return compares prices `window` observations apart. Rolling
  volatility uses a trailing window and sample standard deviation.

### Correlation

Pearson, Spearman, and covariance calculations are pairwise-complete. Covariance
uses sample estimation. Rolling correlation is trailing Pearson correlation.
`correlation_heatmap_data` returns one row per ordered pair of labels, including
NaN values so the complete matrix shape is retained for plotting.

### Technical indicators

- SMA: trailing arithmetic mean.
- EMA/MACD: `adjust=False` exponential weighting, with warm-up observations
  hidden until the specified span is available.
- RSI: gain/loss averages use Wilder smoothing seeded by the first complete
  window's arithmetic mean. RSI uses a value of 100 when loss is zero and gain
  is positive, and 50 when both are zero.
- Bollinger Bands use the rolling mean and population standard deviation
  (`ddof=0`) with the requested number of deviations.
- ATR uses the maximum of high-low, absolute high minus previous close, and
  absolute low minus previous close, followed by Wilder smoothing seeded by a
  complete true-range window.

All indicator outputs are trailing; no function shifts future prices into an
indicator. This does not make a future backtest safe by itself: callers must
align signal timestamps to a later execution time.

### CAPM and benchmark inputs

CAPM accepts caller-supplied benchmark closes or returns. For NSE equities,
use a matching, licensed, date-aligned NIFTY 50 total-return or price-index
series appropriate to the research question. The Phase 1 supported equity
universe does not include index data, so this library does not download,
hardcode, or claim to license a benchmark dataset.

`market_returns` converts benchmark prices to simple returns. `stock_beta`
uses sample covariance divided by sample benchmark variance. The regression
fits:

```text
R_stock - Rf = alpha + beta * (R_market - Rf) + error
```

Risk-free rates must use the same periodicity as asset and benchmark returns.
Regression alpha and diagnostics are periodic, not automatically annualized.
`expected_return` calculates `Rf + beta * (E[R_market] - Rf)`. Results are
only meaningful when benchmark definition, currency, dates, and return
frequency match the stock data.

Example with a benchmark series loaded from a separately licensed source:

```python
from quantedge.research import capm_regression, market_returns, simple_returns

stock_returns = simple_returns(stock_adjusted_close)
benchmark = market_returns(licensed_nifty_close)
diagnostics = capm_regression(
    stock_returns, benchmark, risk_free_rate=daily_risk_free_returns
)
```

### Statistical analysis

Descriptive statistics include count, mean, standard deviation, quartiles,
skew, and excess kurtosis. One-sample and Welch two-sample t-tests use SciPy.
Mean confidence intervals use Student's t distribution. ADF results include
the test statistic, p-value, selected lag, observation count, and critical
values. Normality checks include Shapiro-Wilk (at least three observations)
and D'Agostino-Pearson (at least eight observations). Return distribution
analysis reports moments and Jarque-Bera results. These tests do not establish
causality or guarantee model assumptions.

### Factors

- Momentum is a trailing price return over `lookback`, ending
  `skip_recent` observations before the signal date. Apply an execution lag
  before using it as a hypothetical position signal.
- Market factor is benchmark simple return minus the supplied periodic
  risk-free rate.
- The size factor requires a point-in-time market-capitalization DataFrame
  aligned with the return asset columns. It shifts capitalization by one
  observation, then calculates equal-weight small-minus-big returns around the
  cross-sectional median. Missing data, ties, or fewer than two eligible
  assets can yield NaN.

Size and momentum results depend on point-in-time universe membership and
corporate-action-consistent data. The initial five-stock universe is not a
historical index membership dataset; the size factor cannot produce a
survivorship-free historical factor without broader constituent and
capitalization history.

## Research notebooks

1. `experiment_01_highest_returns.ipynb` ranks geometric annualized returns.
2. `experiment_02_highest_volatility.ipynb` ranks annualized volatility.
3. `experiment_03_asian_paints_tata_motors_correlation.ipynb` examines Pearson
   and 60-session rolling correlation.
4. `experiment_04_momentum_persistence.ipynb` compares lagged momentum signals
   with future-return labels. The forward returns are evaluation outcomes
   only, never signal inputs.
5. `experiment_05_diversification_benefits.ipynb` compares constituent and
   equal-weight, daily rebalanced portfolio volatility on complete dates.

These are exploratory studies, not backtests or recommendations. They do not
model transaction costs, taxes, slippage, benchmark constituent history, or
data-vendor licensing rights.
