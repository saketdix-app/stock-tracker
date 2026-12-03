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


# MACD rules for the F&O signal and Trade Picks. Each is a zero cross of one column.
MACD_RULES = {
    "today0": (None, "MACD or signal line crossed 0 today"),
    "macd0": ("macd", "MACD line crosses 0"),
    "signal0": ("signal", "Signal line crosses 0"),
    "cross": ("hist", "MACD crosses signal line"),
}


def rule_col(rule: str) -> str:
    return MACD_RULES.get(rule, MACD_RULES["macd0"])[0] or "macd"


def zero_cross_today(m: pd.DataFrame, within: int) -> Tuple[Optional[str], Optional[pd.Timestamp], Optional[int]]:
    """Rule "today0": the MACD line or the signal line crossed 0 during the latest session (or within the last
    `within` candles, whichever reaches further back), and both lines are still on that side of 0 now.
    BULL = crossed above and both > 0; BEAR = crossed below and both < 0. Returns the latest such cross."""
    n = len(m)
    if n < 2:
        return None, None, None
    last = m.index[-1]
    day = last.date() if hasattr(last, "date") else None
    today = sum(1 for t in m.index if hasattr(t, "date") and t.date() == day)
    look = max(within, today)
    mac, sig = m["macd"].values, m["signal"].values
    if mac[-1] > 0 and sig[-1] > 0:
        side = "BULL"
    elif mac[-1] < 0 and sig[-1] < 0:
        side = "BEAR"
    else:
        return None, None, None
    for i in range(n - 1, max(n - 1 - look, 0), -1):
        for v in (mac, sig):
            if (side == "BULL" and v[i - 1] <= 0 < v[i]) or (side == "BEAR" and v[i - 1] >= 0 > v[i]):
                return side, m.index[i], n - 1 - i
    return None, None, None


def cross_chip(rule: str, up: bool) -> str:
    """Short label, e.g. 'MACD ↑ 0'."""
    arrow = "↑" if up else "↓"
    if rule == "today0":
        return f"MACD {arrow} 0 today"
    if rule == "signal0":
        return f"Signal {arrow} 0"
    if rule == "cross":
        return f"MACD {'bull' if up else 'bear'} cross"
    return f"MACD {arrow} 0"


def cross_phrase(rule: str, up: bool) -> str:
    """Sentence form, e.g. 'MACD line crossed above 0'."""
    side = "above" if up else "below"
    if rule == "today0":
        return f"MACD/signal line crossed {side} 0 today"
    if rule == "signal0":
        return f"signal line crossed {side} 0"
    if rule == "cross":
        return f"MACD crossed {side} its signal line"
    return f"MACD line crossed {side} 0"
