from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quantedge.research import (
    adf_stationarity_test,
    annualized_returns,
    annualized_volatility,
    average_true_range,
    bollinger_bands,
    capm_regression,
    correlation_heatmap_data,
    covariance_matrix,
    cumulative_returns,
    descriptive_statistics,
    ema,
    expected_return,
    historical_volatility,
    logarithmic_returns,
    macd,
    market_factor,
    market_returns,
    mean_confidence_interval,
    momentum_factor,
    normality_tests,
    one_sample_t_test,
    pearson_correlation,
    return_distribution_analysis,
    rolling_correlation,
    rolling_returns,
    rolling_volatility,
    rsi,
    simple_returns,
    size_factor,
    sma,
    spearman_correlation,
    stock_beta,
    two_sample_t_test,
)


def test_returns_and_annualization_match_known_values() -> None:
    prices = pd.Series([100.0, 110.0, 121.0], name="price")

    simple = simple_returns(prices)
    logarithmic = logarithmic_returns(prices)
    cumulative = cumulative_returns(simple)

    assert simple.iloc[1:].to_numpy() == pytest.approx([0.1, 0.1])
    assert logarithmic.iloc[1:].to_numpy() == pytest.approx(
        [np.log(1.1), np.log(1.1)]
    )
    assert cumulative.iloc[2] == pytest.approx(0.21)
    assert annualized_returns(simple, periods_per_year=2) == pytest.approx(0.21)
    assert rolling_returns(prices, window=2).iloc[2] == pytest.approx(0.21)


def test_returns_do_not_fill_missing_prices_and_reject_invalid_values() -> None:
    prices = pd.Series([10.0, np.nan, 12.0])

    assert simple_returns(prices).isna().all()
    with pytest.raises(ValueError, match="strictly positive"):
        simple_returns(pd.Series([10.0, 0.0]))
    with pytest.raises(ValueError, match="below -100%"):
        cumulative_returns(pd.Series([-1.01]))


def test_indicators_preserve_missing_observation_gaps() -> None:
    prices = pd.Series([10.0, 11.0, np.nan, 12.0, 13.0, 14.0])

    assert pd.isna(ema(prices, span=2).iloc[2])
    assert pd.isna(rsi(prices, window=2).iloc[2])
    assert pd.isna(macd(prices, fast=1, slow=2, signal=1).loc[2, "macd"])


def test_volatility_uses_sample_standard_deviation() -> None:
    returns = pd.Series([0.1, -0.1, 0.1, -0.1], name="asset")

    assert historical_volatility(returns) == pytest.approx(np.sqrt(0.0133333333))
    assert annualized_volatility(returns, periods_per_year=4) == pytest.approx(
        np.sqrt(0.0133333333) * 2
    )
    rolling = rolling_volatility(returns, window=2, periods_per_year=None)
    assert rolling.iloc[0] != rolling.iloc[0]
    assert rolling.iloc[1] == pytest.approx(np.sqrt(0.02))


def test_correlation_covariance_and_heatmap_shapes() -> None:
    returns = pd.DataFrame(
        {
            "up": [1.0, 2.0, 3.0],
            "scaled_up": [2.0, 4.0, 6.0],
            "down": [3.0, 2.0, 1.0],
        }
    )
    pearson = pearson_correlation(returns)
    spearman = spearman_correlation(returns)

    assert pearson.loc["up", "scaled_up"] == pytest.approx(1.0)
    assert pearson.loc["up", "down"] == pytest.approx(-1.0)
    assert spearman.loc["up", "scaled_up"] == pytest.approx(1.0)
    assert covariance_matrix(returns).loc["up", "scaled_up"] == pytest.approx(2.0)
    assert len(correlation_heatmap_data(pearson)) == 9
    assert rolling_correlation(returns, "up", "down", window=2).iloc[-1] == pytest.approx(-1.0)


def test_trailing_indicators_have_expected_values_and_no_future_dependency() -> None:
    prices = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    changed_future = prices.copy()
    changed_future.iloc[-1] = 1000.0

    assert sma(prices, window=2).iloc[2] == pytest.approx(2.5)
    assert sma(prices, window=2).iloc[2] == sma(changed_future, window=2).iloc[2]
    assert ema(prices, span=2).iloc[2] == pytest.approx(2.5555555556)
    assert ema(prices, span=2).iloc[2] == ema(changed_future, span=2).iloc[2]
    assert rsi(pd.Series([10.0, 11.0, 10.0, 12.0]), window=3).iloc[-1] == pytest.approx(75.0)
    bands = bollinger_bands(pd.Series([1.0, 2.0, 3.0]), window=2, num_std=1)
    assert bands.loc[2, "middle"] == pytest.approx(2.5)
    assert bands.loc[2, "upper"] == pytest.approx(3.0)
    assert bands.loc[2, "lower"] == pytest.approx(2.0)

    macd_values = macd(prices, fast=2, slow=3, signal=2)
    assert list(macd_values.columns) == ["macd", "signal", "histogram"]
    assert macd_values.loc[3, "macd"] == pytest.approx(
        macd(changed_future, fast=2, slow=3, signal=2).loc[3, "macd"]
    )


def test_atr_uses_current_range_and_previous_close_only() -> None:
    index = pd.RangeIndex(3)
    high = pd.Series([11.0, 13.0, 14.0], index=index)
    low = pd.Series([9.0, 11.0, 12.0], index=index)
    close = pd.Series([10.0, 12.0, 13.0], index=index)

    atr = average_true_range(high, low, close, window=2)

    assert atr.iloc[1] == pytest.approx(2.5)
    assert atr.iloc[2] == pytest.approx(2.25)


def test_capm_and_benchmark_returns_match_synthetic_model() -> None:
    market = pd.Series([-0.1, 0.0, 0.1, 0.2], name="market")
    stock = 0.01 + 2.0 * market

    result = capm_regression(stock, market)

    assert market_returns(pd.Series([100.0, 110.0, 99.0])).iloc[1:].to_numpy() == pytest.approx(
        [0.1, -0.1]
    )
    assert stock_beta(stock, market) == pytest.approx(2.0)
    assert result.alpha == pytest.approx(0.01)
    assert result.beta == pytest.approx(2.0)
    assert result.r_squared == pytest.approx(1.0)
    assert result.observations == 4
    assert expected_return(0.02, 1.5, 0.08) == pytest.approx(0.11)


def test_capm_aligns_missing_observations_and_requires_market_variance() -> None:
    index = pd.RangeIndex(5)
    market = pd.Series([0.0, 0.1, np.nan, 0.2, 0.3], index=index)
    stock = pd.Series([0.01, 0.21, 0.02, 0.41, 0.61], index=index)
    assert stock_beta(stock, market) == pytest.approx(2.0)
    with pytest.raises(ValueError, match="non-zero variance"):
        stock_beta(pd.Series([0.1, 0.2, 0.3]), pd.Series([0.01, 0.01, 0.01]))
    assert market_factor(
        pd.Series([100.0, 110.0, 121.0]),
        pd.Series([0.01, 0.01, 0.01]),
    ).iloc[1:].to_numpy() == pytest.approx([0.09, 0.09])


def test_statistical_summaries_and_tests() -> None:
    sample = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0])
    summary = descriptive_statistics(sample)
    interval = mean_confidence_interval(sample, confidence=0.95)

    assert summary.loc[0, "mean"] == pytest.approx(4.5)
    assert summary.loc[0, "median"] == pytest.approx(4.5)
    assert interval[0] < 4.5 < interval[1]
    assert one_sample_t_test(sample, population_mean=0).observations == 8
    assert two_sample_t_test(sample, sample + 1).observations == 16
    assert set(normality_tests(sample)) == {"shapiro_wilk", "dagostino_pearson"}
    distribution = return_distribution_analysis(
        pd.DataFrame({"first": sample / 100, "second": sample / 200})
    )
    assert distribution.loc["first", "count"] == 8
    assert "jarque_bera_p_value" in distribution


def test_adf_stationarity_test_returns_diagnostics() -> None:
    generator = np.random.default_rng(42)
    white_noise = pd.Series(generator.normal(size=100))

    result = adf_stationarity_test(white_noise)

    assert result.observations > 0
    assert result.used_lag >= 0
    assert "5%" in result.critical_values


def test_momentum_and_size_factors_use_lagged_observations() -> None:
    prices = pd.DataFrame({"A": [100.0, 110.0, 120.0, 130.0]})
    momentum = momentum_factor(prices, lookback=2, skip_recent=1)

    assert momentum.iloc[3, 0] == pytest.approx(0.2)
    assert np.isnan(momentum.iloc[2, 0])
    extended_prices = pd.DataFrame({"A": [100.0, 110.0, 120.0, 130.0, 10_000.0]})
    assert momentum.iloc[3, 0] == pytest.approx(
        momentum_factor(extended_prices, lookback=2, skip_recent=1).iloc[3, 0]
    )

    index = pd.RangeIndex(3)
    returns = pd.DataFrame(
        {
            "small_1": [0.0, 0.1, 0.0],
            "small_2": [0.0, 0.05, 0.0],
            "large_1": [0.0, 0.0, 0.0],
            "large_2": [0.0, -0.05, 0.0],
        },
        index=index,
    )
    caps = pd.DataFrame(
        {
            "small_1": [10.0, 10.0, 10.0],
            "small_2": [20.0, 20.0, 20.0],
            "large_1": [30.0, 30.0, 30.0],
            "large_2": [40.0, 40.0, 40.0],
        },
        index=index,
    )
    smb = size_factor(returns, caps)

    assert np.isnan(smb.iloc[0])
    assert smb.iloc[1] == pytest.approx(0.1)


def test_sorted_unique_indexes_and_valid_windows_are_required() -> None:
    unsorted = pd.Series([1.0, 2.0], index=[2, 1])
    with pytest.raises(ValueError, match="sorted"):
        simple_returns(unsorted)
    with pytest.raises(ValueError, match="positive integer"):
        sma(pd.Series([1.0, 2.0]), window=0)
