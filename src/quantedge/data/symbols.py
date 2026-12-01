"""Initial supported NSE equity universe."""

from quantedge.data.exceptions import InvalidSymbolError

SUPPORTED_SYMBOLS = (
    "RELIANCE.NS",
    "TCS.NS",
    "HDFCBANK.NS",
    "ASIANPAINT.NS",
    "TATAMOTORS.NS",
)


def normalize_symbol(symbol: str) -> str:
    """Return a canonical Yahoo-style ticker for a supported NSE symbol."""
    if not isinstance(symbol, str) or not symbol.strip():
        raise InvalidSymbolError(f"Invalid stock symbol: {symbol!r}")

    canonical = symbol.strip().upper()
    if not canonical.endswith(".NS"):
        canonical = f"{canonical}.NS"
    if canonical not in SUPPORTED_SYMBOLS:
        raise InvalidSymbolError(
            f"Unsupported NSE symbol {symbol!r}; supported symbols: "
            f"{', '.join(SUPPORTED_SYMBOLS)}"
        )
    return canonical
