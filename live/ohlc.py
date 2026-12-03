"""
OHLCV candles for the chart, any stock, any timeframe.

    1m 5m 15m 30m 1h   Yahoo intraday (1m: 5 days, 5m-30m: 60 days, 1h: 1 year)
    1D 1W 1M           Yahoo daily / weekly / monthly (5y / 10y / max)
F&O stocks on 15m use the app's own live 15m candles for the recent days (Yahoo fills the older part).
The latest bar is updated with the live quote (LTP, day high/low/volume) when the app has one.
Results are cached for 60 seconds per (symbol, timeframe).
"""
import threading
import time
from typing import Dict, Tuple

import pandas as pd

TZ = "Asia/Kolkata"
TIMEFRAMES = {  # label -> (yahoo interval, yahoo period, intraday?)
    "1m": ("1m", "5d", True), "5m": ("5m", "60d", True), "15m": ("15m", "60d", True),
    "30m": ("30m", "60d", True), "1h": ("60m", "1y", True),
    "1D": ("1d", "5y", False), "1W": ("1wk", "10y", False), "1M": ("1mo", "max", False),
}
TTL = 60
_cache: Dict[Tuple[str, str], Tuple[float, pd.DataFrame]] = {}
_lock = threading.Lock()
COLS = ["open", "high", "low", "close", "volume"]


def _yahoo(sym: str, tf: str) -> pd.DataFrame:
    import yfinance as yf
    interval, period, intra = TIMEFRAMES[tf]
    raw = yf.download(f"{sym}.NS", period=period, interval=interval, progress=False, auto_adjust=False,
                      threads=False)
    if raw is None or raw.empty:
        return pd.DataFrame(columns=COLS)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    df = raw.rename(columns=str.lower)[COLS].dropna(subset=["open", "high", "low", "close"])
    df["volume"] = df["volume"].fillna(0)
    idx = pd.DatetimeIndex(df.index)
    if intra:
        idx = idx.tz_localize("UTC") if idx.tz is None else idx
        df.index = idx.tz_convert(TZ)
    else:
        df.index = pd.DatetimeIndex([pd.Timestamp(x).date() for x in idx])
    return df[~df.index.duplicated(keep="last")]


def _live_patch(df: pd.DataFrame, engine, sym: str, tf: str) -> pd.DataFrame:
    """Update the last bar with the live LTP / day high-low (daily) so the chart matches the app."""
    q = engine.cash.quotes.get(sym) or {}
    s = engine.stocks.get(sym)
    ltp = (s.ltp if s and s.ltp else None) or q.get("ltp")
    if not ltp or df.empty:
        return df
    now = pd.Timestamp.now(tz=TZ)
    df = df.copy()
    if tf == "1D":
        today = pd.Timestamp(now.date())
        if now.weekday() < 5:
            row = [q.get("open") or ltp, max(q.get("high") or ltp, ltp), min(q.get("low") or ltp, ltp), ltp,
                   q.get("volume") or (df.loc[today, "volume"] if today in df.index else 0)]
            df.loc[today] = row
        return df.sort_index()
    i = df.index[-1]
    df.loc[i, "close"] = ltp
    df.loc[i, "high"] = max(df.loc[i, "high"], ltp)
    df.loc[i, "low"] = min(df.loc[i, "low"], ltp)
    return df


def candles(engine, sym: str, tf: str) -> pd.DataFrame:
    """Index: tz-aware IST timestamps (intraday) or naive dates (1D/1W/1M). Columns: open high low close volume."""
    key = (sym, tf)
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        df = hit[1]
    else:
        try:
            df = _yahoo(sym, tf)
        except Exception:
            df = pd.DataFrame(columns=COLS)
        with _lock:
            _cache[key] = (time.time(), df)
    if tf == "15m" and sym in engine.stocks:  # the app's own live candles for recent days
        s = engine.stocks[sym]
        with engine.lock:
            own = s.frame()
        if len(own):
            own = own[COLS].astype(float)
            own.index = pd.DatetimeIndex(own.index)
            if own.index.tz is None:
                own.index = own.index.tz_localize(TZ)
            else:
                own.index = own.index.tz_convert(TZ)
            older = df[df.index < own.index[0]] if len(df) else df
            df = pd.concat([older, own]).sort_index()
            df = df[~df.index.duplicated(keep="last")]
            return df
    return _live_patch(df, engine, sym, tf)
