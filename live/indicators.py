from typing import Optional, Tuple

import pandas as pd


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = close.ewm(span=fast, adjust=False).mean() - close.ewm(span=slow, adjust=False).mean()
    sig = line.ewm(span=signal, adjust=False).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def last_cross(m: pd.DataFrame, within: int, col: str = "hist") -> Tuple[Optional[str], Optional[pd.Timestamp], Optional[int]]:
    """Most recent zero cross of m[col] in the last `within` candles.
    col="hist": MACD line crossing its signal line.  col="signal": signal line (9 EMA of MACD) crossing 0.
    Returns (side, candle_time, candles_ago) where side is 'BULL' or 'BEAR'."""
    d = m[col].values
    n = len(d)
    for i in range(n - 1, max(n - 1 - within, 0), -1):
        if d[i - 1] <= 0 < d[i]:
            return "BULL", m.index[i], n - 1 - i
        if d[i - 1] >= 0 > d[i]:
            return "BEAR", m.index[i], n - 1 - i
    return None, None, None
