"""QuantEdge quantitative research calculations."""

from quantedge.research.capm import (
    CAPMRegression,
    capm_alpha,
    capm_regression,
    expected_return,
    market_returns,
    stock_beta,
)
from quantedge.research.correlation import (
    correlation_heatmap_data,
    covariance_matrix,
    pearson_correlation,
    rolling_correlation,
    spearman_correlation,
)
from quantedge.research.factors import market_factor, momentum_factor, size_factor
from quantedge.research.indicators import (
    average_true_range,
    bollinger_bands,
    ema,
    macd,
    rsi,
    sma,
)
from quantedge.research.returns import (
    annualized_returns,
    cumulative_returns,
    logarithmic_returns,
    rolling_returns,
    simple_returns,
)
from quantedge.research.statistics import (
    ADFResult,
    TestResult,
    adf_stationarity_test,
    descriptive_statistics,
    mean_confidence_interval,
    normality_tests,
    one_sample_t_test,
    return_distribution_analysis,
    two_sample_t_test,
)
from quantedge.research.volatility import (
    annualized_volatility,
    compare_volatility,
    historical_volatility,
    rolling_volatility,
)

__all__ = [
    "ADFResult",
    "CAPMRegression",
    "TestResult",
    "adf_stationarity_test",
    "annualized_returns",
    "annualized_volatility",
    "average_true_range",
    "bollinger_bands",
    "capm_alpha",
    "capm_regression",
    "compare_volatility",
    "correlation_heatmap_data",
    "covariance_matrix",
    "cumulative_returns",
    "descriptive_statistics",
    "ema",
    "expected_return",
    "historical_volatility",
    "logarithmic_returns",
    "macd",
    "market_factor",
    "market_returns",
    "mean_confidence_interval",
    "momentum_factor",
    "normality_tests",
    "one_sample_t_test",
    "pearson_correlation",
    "return_distribution_analysis",
    "rolling_correlation",
    "rolling_returns",
    "rolling_volatility",
    "rsi",
    "size_factor",
    "simple_returns",
    "sma",
    "spearman_correlation",
    "stock_beta",
    "two_sample_t_test",
]
