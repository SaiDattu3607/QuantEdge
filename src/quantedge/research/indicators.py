"""Trailing technical indicators with explicit warm-up periods."""

import numpy as np
import pandas as pd

from quantedge.research._validation import validate_data, validate_window


def sma(prices: pd.Series, window: int = 20) -> pd.Series:
    """Simple moving average of the current and preceding ``window - 1`` prices."""
    _validate_prices(prices, "prices")
    validate_window(window)
    return prices.rolling(window, min_periods=window).mean().rename("sma")


def ema(prices: pd.Series, span: int = 20) -> pd.Series:
    """Exponential moving average using current and past prices only."""
    _validate_prices(prices, "prices")
    validate_window(span, "span")
    result = prices.ewm(span=span, adjust=False, min_periods=span).mean()
    return result.where(prices.notna()).rename("ema")


def rsi(prices: pd.Series, window: int = 14) -> pd.Series:
    """Wilder-style RSI using exponentially smoothed trailing price changes."""
    _validate_prices(prices, "prices")
    validate_window(window)
    change = prices.diff()
    average_gain = _wilder_smooth(change.clip(lower=0), window)
    average_loss = _wilder_smooth(-change.clip(upper=0), window)
    relative_strength = average_gain / average_loss
    result = 100 - 100 / (1 + relative_strength)
    result = result.mask((average_loss == 0) & (average_gain > 0), 100.0)
    result = result.mask((average_loss == 0) & (average_gain == 0), 50.0)
    result = result.where(change.notna())
    return result.rename("rsi")


def macd(
    prices: pd.Series,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> pd.DataFrame:
    """Return MACD, signal, and histogram from trailing exponential averages."""
    _validate_prices(prices, "prices")
    validate_window(fast, "fast")
    validate_window(slow, "slow")
    validate_window(signal, "signal")
    if fast >= slow:
        raise ValueError("fast must be smaller than slow.")
    fast_ema = prices.ewm(span=fast, adjust=False, min_periods=fast).mean().where(
        prices.notna()
    )
    slow_ema = prices.ewm(span=slow, adjust=False, min_periods=slow).mean().where(
        prices.notna()
    )
    line = fast_ema - slow_ema
    signal_line = line.ewm(
        span=signal, adjust=False, min_periods=signal
    ).mean()
    return pd.DataFrame(
        {
            "macd": line,
            "signal": signal_line,
            "histogram": line - signal_line,
        },
        index=prices.index,
    )


def bollinger_bands(
    prices: pd.Series, window: int = 20, num_std: float = 2.0
) -> pd.DataFrame:
    """Return rolling mean and bands using population standard deviation."""
    _validate_prices(prices, "prices")
    validate_window(window)
    if not np.isfinite(num_std) or num_std <= 0:
        raise ValueError("num_std must be a finite positive number.")
    middle = prices.rolling(window, min_periods=window).mean()
    deviation = prices.rolling(window, min_periods=window).std(ddof=0)
    return pd.DataFrame(
        {
            "middle": middle,
            "upper": middle + num_std * deviation,
            "lower": middle - num_std * deviation,
        },
        index=prices.index,
    )


def average_true_range(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    window: int = 14,
) -> pd.Series:
    """Calculate Wilder-smoothed ATR from high, low, and prior close.

    The first true range is ``high - low``; subsequent values also consider
    the previous close. No future observations are used.
    """
    _validate_prices(high, "high", allow_zero=True)
    _validate_prices(low, "low", allow_zero=True)
    _validate_prices(close, "close")
    validate_window(window)
    if not high.index.equals(low.index) or not high.index.equals(close.index):
        raise ValueError("high, low, and close must have identical indexes.")
    if (high < low).fillna(False).any():
        raise ValueError("high cannot be below low.")
    previous_close = close.shift(1)
    true_range = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1, skipna=True)
    result = _wilder_smooth(true_range, window).where(
        high.notna() & low.notna() & close.notna()
    )
    return result.rename("atr")


def _validate_prices(
    prices: pd.Series, name: str, *, allow_zero: bool = False
) -> None:
    validate_data(prices, name)
    observed = prices.dropna()
    if allow_zero:
        invalid = observed < 0
    else:
        invalid = observed <= 0
    if invalid.any():
        rule = "non-negative" if allow_zero else "strictly positive"
        raise ValueError(f"{name} values must be {rule}.")


def _wilder_smooth(values: pd.Series, window: int) -> pd.Series:
    """Seed Wilder smoothing with a trailing-window arithmetic mean."""
    seeds = values.rolling(window, min_periods=window).mean()
    first_seed = seeds.first_valid_index()
    if first_seed is None:
        return pd.Series(np.nan, index=values.index, dtype=float)
    seeded = values.copy()
    seed_position = values.index.get_loc(first_seed)
    seeded.iloc[:seed_position] = np.nan
    seeded.iloc[seed_position] = seeds.iloc[seed_position]
    return seeded.ewm(alpha=1 / window, adjust=False, min_periods=1).mean()
