# QuantEdge Event-Driven Backtesting Engine

## Install and run

The backtester uses the project runtime dependencies. Install the package and
test tools, ingest data with the Phase 1 pipeline, then run tests:

```powershell
python -m pip install -e ".[dev]"
python scripts\download_data.py --start 2015-01-01 --end 2025-12-31
python -m pytest
```

Run backtests from an importable Python module. Windows and other spawn-based
process environments require the `if __name__ == "__main__"` guard:

```python
from datetime import date

from quantedge.backtesting import BacktestConfig, BacktestEngine, builtin_strategy
from quantedge.data import get_multiple_stocks


def main() -> None:
    bars = get_multiple_stocks(
        ["RELIANCE.NS", "TCS.NS"],
        date(2018, 1, 1),
        date(2024, 12, 31),
    )
    config = BacktestConfig(
        initial_capital=1_000_000,
        start_date=date(2018, 1, 1),
        end_date=date(2024, 12, 31),
        max_position_fraction=0.25,
        max_gross_leverage=1.0,
        brokerage_rate=0.0003,
        transaction_cost_rate=0.001,
        slippage_rate=0.0005,
    )
    result = BacktestEngine().run(
        bars,
        builtin_strategy(
            "momentum",
            {"lookback": 60, "top_n": 2, "weight_per_asset": 0.2},
        ),
        config,
        dataset_id="nse-daily",
    )
    print(result.metrics)
    print(result.trades)


if __name__ == "__main__":
    main()
```

`BacktestEngine.run` accepts a daily-bar DataFrame with `date`, `symbol`,
`open`, `high`, `low`, `close`, and `volume`. `adjusted_close` is optional; if
absent, `close` is used. Duplicate symbol/date rows, invalid OHLC relationships,
non-positive prices, non-finite numbers, and fractional or negative share
volumes are rejected. Data is sorted by date and symbol before the dataset
fingerprint is computed.

The Phase 1 `get_multiple_stocks` helper is one source of input data. The
backtesting library itself does not download data or depend on the storage
implementation.

## Architecture

The public API is exported by `quantedge.backtesting`.

| Module | Responsibility |
| --- | --- |
| `data` | Validate input bars, expose as-of history, and emit daily market events |
| `events` | Market, signal, order, fill, and portfolio events with chronological dispatch |
| `strategy` / `runner` | Strategy protocol, callback context, and intent validation |
| `orders` | Convert target weights to share orders and track lifecycle/status |
| `execution` | Apply next-session timing, market/limit rules, costs, and exposure limits |
| `portfolio` | Cash, signed positions, average entry price, realized and unrealized P&L |
| `performance` | Portfolio and benchmark performance metrics |
| `strategies` | SMA crossover, momentum, mean reversion, and pairs-trading examples |
| `engine` | Serialize inputs/results and orchestrate the worker process |

### Daily event timeline

1. A market-data event supplies that session's daily bars.
2. The portfolio is marked at the session open.
3. Outstanding orders from prior sessions are eligible to execute.
4. The portfolio is marked at the session close.
5. `on_data(context, data)` runs with the completed current-session bar.
6. Its target-weight intents become orders eligible no earlier than the next
   represented session.

Thus a strategy cannot generate a signal from a close and fill that same order
at that close. The supplied data's represented dates are the trading calendar;
the engine does not add exchange holidays or infer missing sessions.

### Strategy API

Strategies implement `initialize(context)` and
`on_data(context, data)`. `on_data` may return one `OrderIntent`, a sequence of
intents, or `None`. Each intent is a target portfolio weight, not a share
quantity. The order manager converts the weight to integer shares using current
close and equity; actual execution may be clipped by cash, volume, position,
and gross-leverage limits.

User strategies must be importable top-level classes in a Python module and
must have a no-argument constructor. Pass only a `StrategySpec` containing the
module/class name and finite JSON parameters; the engine does not accept a
strategy object. For example, package a custom class in an installed/importable
module and construct:

```python
from quantedge.backtesting import StrategySpec

spec = StrategySpec(
    identifier="my-strategy",
    version="1.0.0",
    module="my_strategies.trend",
    class_name="TrendStrategy",
    parameters={"lookback": 40},
)
```

Strategy callbacks receive only point-in-time market bars and a detached
historical snapshot ending at the callback's as-of time. Initialization sees
pre-start observations only. Do not rely on private engine state.

**Worker-process warning:** strategy import and callbacks execute in a spawned
child process, not in the main application process. A timeout terminates a
non-responsive worker. This is a process boundary, **not a security sandbox**:
strategy code may access the worker's filesystem/network and may consume system
resources before timeout. Do not run hostile code. Production execution of
untrusted user strategies needs a separately designed OS/container isolation
layer with resource and network controls.

## Orders, fills, and accounting assumptions

- Market orders fill at the next represented session's open, adjusted by
  adverse `slippage_rate`.
- A limit order can fill only if the next eligible bar opens through its limit
  or its daily range touches the limit. A gap-through fill receives the open
  price; otherwise the fill price is the limit. Daily OHLC cannot model
  intraday queue priority or partial price paths.
- `brokerage_rate` and `transaction_cost_rate` are decimal fractions applied
  to filled notional. `slippage_rate` worsens the market fill price. Set all
  three to zero for a frictionless model.
- `max_participation_rate` caps each fill to a fraction of that bar's volume.
  Remaining quantity can fill on later represented bars; open orders expire at
  the end of the simulation.
- Orders are subject to available-cash, per-symbol position-fraction, and gross
  leverage checks. Permitted short positions use sale proceeds as cash and are
  constrained by these limits. This is not a broker margin, borrow, locate, or
  liquidation model.
- Portfolio valuation and execution use raw OHLC prices; adjusted close is
  available for strategy history. Dividend cashflows are not credited, and
  corporate-action processing is not modeled as a separate event. Results are
  therefore not a complete total-return simulation. Confirm the provider's
  split-adjustment conventions and use an appropriate, licensed data source
  before drawing conclusions.

## Metrics and benchmark comparison

The result contains order events, fills, closed trades, daily portfolio
history, an equity curve, metrics, and reproducibility metadata. Metrics are:

- Total return: ending equity divided by initial capital minus one.
- CAGR: ending-equity growth annualized using the count of represented daily
  observations and `periods_per_year` (252 by default).
- Annualized volatility: sample standard deviation of daily equity returns
  multiplied by `sqrt(periods_per_year)`.
- Sharpe ratio: annualized mean excess return divided by sample return
  volatility. `risk_free_rate` is an annual decimal and is converted to the
  equivalent per-period rate.
- Sortino ratio: annualized excess return divided by downside deviation.
- Maximum drawdown: worst peak-to-trough decline, including initial capital as
  the starting peak.
- Win rate, profit factor, and trade count use closed realized trades net of
  allocated entry and exit fees.

Supply `benchmark_prices` as a positive, finite, sorted `pandas.Series` indexed
by session timestamps for a benchmark equity curve. The curve is normalized to
initial capital at its first in-range observation. Benchmark data is not
downloaded or licensed by QuantEdge; align a suitable benchmark and check its
return convention (price versus total return) before comparing.

Metadata records the strategy identifier/version/parameters, dataset
identifier/version/fingerprint, date range, initial capital, transaction cost
assumptions, execution assumptions, and results. The fingerprint hashes the
normalized input bars; it does not identify a provider's licensing status.

## Built-in strategies

- `builtin_strategy("sma_crossover", {...})`: trailing short/long SMA cross.
- `builtin_strategy("momentum", {...})`: rank trailing adjusted-close returns
  and target equal weights for the selected top assets.
- `builtin_strategy("mean_reversion", {...})`: trade trailing adjusted-close
  z-score excursions.
- `builtin_strategy("pairs_trading", {...})`: fixed two-symbol log-price
  spread. It estimates the hedge ratio and Engle-Granger cointegration test
  from pre-start history only, and rejects non-cointegrated pairs by default.

Pairs trading requires at least 20 paired pre-start adjusted-close observations.
Pair choice, training window, p-value threshold, hedge-ratio stability, and
spread stationarity are research decisions; the example does not automatically
select pairs or guarantee profitability.

## Tests

Run the complete offline suite with:

```powershell
python -m pytest
```

Backtesting tests use deterministic in-memory bars and an importable fixture
strategy. No internet access or live provider response is required.
