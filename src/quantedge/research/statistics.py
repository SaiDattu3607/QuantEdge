"""Descriptive and inferential statistics for return observations."""

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.stattools import adfuller

from quantedge.research._validation import ResearchData, validate_data


@dataclass(frozen=True)
class TestResult:
    """Compact, serializable result for a statistical test."""

    statistic: float
    p_value: float
    observations: int


@dataclass(frozen=True)
class ADFResult:
    """Augmented Dickey-Fuller test output."""

    statistic: float
    p_value: float
    used_lag: int
    observations: int
    critical_values: dict[str, float]


def descriptive_statistics(values: ResearchData) -> pd.DataFrame:
    """Return per-column count, moments, extrema, and quartiles."""
    validate_data(values, "values")
    frame = values.to_frame() if isinstance(values, pd.Series) else values
    summary = frame.describe(percentiles=[0.25, 0.5, 0.75]).T
    summary["skew"] = frame.skew()
    summary["excess_kurtosis"] = frame.kurtosis()
    return summary.rename(
        columns={
            "25%": "q25",
            "50%": "median",
            "75%": "q75",
        }
    )


def one_sample_t_test(
    values: pd.Series,
    population_mean: float = 0.0,
    *,
    alternative: Literal["two-sided", "less", "greater"] = "two-sided",
) -> TestResult:
    """Test whether a sample mean differs from a hypothesized mean."""
    sample = _clean_sample(values, "values", min_observations=2)
    if not np.isfinite(population_mean):
        raise ValueError("population_mean must be finite.")
    result = stats.ttest_1samp(
        sample, population_mean, alternative=alternative, nan_policy="omit"
    )
    return TestResult(float(result.statistic), float(result.pvalue), len(sample))


def two_sample_t_test(
    first: pd.Series,
    second: pd.Series,
    *,
    alternative: Literal["two-sided", "less", "greater"] = "two-sided",
) -> TestResult:
    """Welch independent-samples t-test; unequal variances are allowed."""
    first_sample = _clean_sample(first, "first", min_observations=2)
    second_sample = _clean_sample(second, "second", min_observations=2)
    result = stats.ttest_ind(
        first_sample,
        second_sample,
        equal_var=False,
        alternative=alternative,
        nan_policy="omit",
    )
    return TestResult(float(result.statistic), float(result.pvalue), len(first_sample) + len(second_sample))


def mean_confidence_interval(
    values: pd.Series, confidence: float = 0.95
) -> tuple[float, float]:
    """Return a two-sided Student-t confidence interval for the sample mean."""
    sample = _clean_sample(values, "values", min_observations=2)
    _validate_confidence(confidence)
    interval = stats.t.interval(
        confidence,
        df=len(sample) - 1,
        loc=float(sample.mean()),
        scale=float(stats.sem(sample)),
    )
    return float(interval[0]), float(interval[1])


def adf_stationarity_test(
    values: pd.Series,
    *,
    max_lag: int | None = None,
    regression: Literal["c", "ct", "ctt", "n"] = "c",
    autolag: Literal["AIC", "BIC", "t-stat"] | None = "AIC",
) -> ADFResult:
    """Run the Augmented Dickey-Fuller unit-root test on non-missing values."""
    sample = _clean_sample(values, "values", min_observations=4)
    if max_lag is not None and (
        isinstance(max_lag, bool) or not isinstance(max_lag, int) or max_lag < 0
    ):
        raise ValueError("max_lag must be a non-negative integer or None.")
    result = adfuller(
        sample.to_numpy(dtype=float),
        maxlag=max_lag,
        regression=regression,
        autolag=autolag,
        result_object=True,
    )
    return ADFResult(
        statistic=float(result.statistic),
        p_value=float(result.pvalue),
        used_lag=int(result.lags),
        observations=int(result.nobs),
        critical_values={
            key: float(value) for key, value in result.critical_values.items()
        },
    )


def normality_tests(values: pd.Series) -> dict[str, TestResult]:
    """Run Shapiro-Wilk and D'Agostino-Pearson normality tests.

    Shapiro-Wilk requires at least three observations; the omnibus
    D'Agostino-Pearson test requires at least eight.
    """
    sample = _clean_sample(values, "values", min_observations=3)
    shapiro = stats.shapiro(sample.to_numpy(dtype=float))
    results = {
        "shapiro_wilk": TestResult(
            float(shapiro.statistic), float(shapiro.pvalue), len(sample)
        )
    }
    if len(sample) >= 8:
        omnibus = stats.normaltest(sample.to_numpy(dtype=float))
        results["dagostino_pearson"] = TestResult(
            float(omnibus.statistic), float(omnibus.pvalue), len(sample)
        )
    return results


def return_distribution_analysis(
    returns: ResearchData,
) -> pd.DataFrame:
    """Summarize moments and Jarque-Bera normality per return series."""
    validate_data(returns, "returns", returns=True)
    frame = returns.to_frame() if isinstance(returns, pd.Series) else returns
    rows: list[dict[str, float]] = []
    for column in frame:
        sample = frame[column].dropna()
        if len(sample) < 2:
            raise ValueError(
                f"At least two observations are required for {column!r}."
            )
        jb = stats.jarque_bera(sample.to_numpy(dtype=float))
        rows.append(
            {
                "count": float(len(sample)),
                "mean": float(sample.mean()),
                "standard_deviation": float(sample.std(ddof=1)),
                "skew": float(stats.skew(sample, bias=False)),
                "excess_kurtosis": float(
                    stats.kurtosis(sample, fisher=True, bias=False)
                ),
                "jarque_bera_statistic": float(jb.statistic),
                "jarque_bera_p_value": float(jb.pvalue),
            }
        )
    return pd.DataFrame(rows, index=frame.columns)


def _clean_sample(
    values: pd.Series, name: str, *, min_observations: int
) -> pd.Series:
    validate_data(values, name)
    sample = values.dropna()
    if len(sample) < min_observations:
        raise ValueError(
            f"{name} requires at least {min_observations} non-missing observations."
        )
    return sample.astype(float)


def _validate_confidence(confidence: float) -> None:
    if isinstance(confidence, bool) or not np.isfinite(confidence) or not 0 < confidence < 1:
        raise ValueError("confidence must be strictly between 0 and 1.")
