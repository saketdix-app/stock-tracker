"""
Core scanning logic: fetch intraday bars from Yahoo Finance (free, no API key),
compute MACD(12,26,9), and flag stocks where the MACD line has just crossed
the zero line or its signal line, optionally confirmed by a price move and a
volume spike.
"""
from typing import Dict, List, Optional, Tuple

import pandas as pd
import yfinance as yf

# Yahoo supports 5m and 15m natively; 10m is built by resampling 5m bars.
TIMEFRAMES = {
    "5m": {"source": "5m", "resample": None, "minutes": 5},
    "10m": {"source": "5m", "resample": "10min", "minutes": 10},
    "15m": {"source": "15m", "resample": None, "minutes": 15},
}

DEFAULT_WATCHLIST = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AMD", "AVGO", "NFLX",
    "PLTR", "SMCI", "COIN", "MSTR", "UBER", "SHOP", "CRM", "ORCL", "INTC", "MU",
    "BA", "DIS", "JPM", "BAC", "XOM", "CVX", "WMT", "COST", "NKE", "PYPL",
    "SOFI", "RIVN", "LCID", "NIO", "HOOD", "SNOW", "CRWD", "PANW", "ARM", "TSM",
    "SPY", "QQQ", "IWM",
]


def fetch_bars(tickers: List[str], timeframe: str, period: str = "5d",
               tz: Optional[str] = None, completed_only: bool = True) -> Dict[str, pd.DataFrame]:
    """Download OHLCV bars for many tickers at once. Returns {ticker: DataFrame}."""
    cfg = TIMEFRAMES[timeframe]
    out: Dict[str, pd.DataFrame] = {}
    pending = list(tickers)
    # First pass multi-threaded; retry any failures (e.g. transient "database is locked"
    # from yfinance's cache) single-threaded.
    for threads in (True, False):
        if not pending:
            break
        raw = yf.download(
            tickers=pending,
            period=period,
            interval=cfg["source"],
            group_by="ticker",
            auto_adjust=False,
            prepost=False,
            threads=threads,
            progress=False,
        )
        if raw is None or raw.empty:
            continue
        for t in pending:
            try:
                df = raw[t].copy() if isinstance(raw.columns, pd.MultiIndex) else raw.copy()
            except KeyError:
                continue
            df = df.dropna(subset=["Close"])
            if df.empty:
                continue
            if tz:
                df.index = df.index.tz_convert(tz)
            df = _drop_unfinished(df, cfg["source"], completed_only)
            if cfg["resample"]:
                df = resample(df, cfg["resample"])
            out[t] = df
        pending = [t for t in pending if t not in out]
    return out


def _drop_unfinished(df: pd.DataFrame, source_interval: str, completed_only: bool) -> pd.DataFrame:
    if len(df) < 2:
        return df
    if completed_only and len(df) > 1:
        minutes = int(source_interval.rstrip("m"))
        now = pd.Timestamp.now(tz=df.index.tz)
        if df.index[-1] + pd.Timedelta(minutes=minutes) > now:
            df = df.iloc[:-1]  # candle still forming
    return df


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    # Resample within each trading day so bars never span the overnight gap.
    parts = []
    for _, day in df.groupby(df.index.date):
        parts.append(day.resample(rule, origin="start").agg(agg).dropna(subset=["Close"]))
    return pd.concat(parts) if parts else df


def add_indicators(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9,
                   vol_window: int = 20) -> pd.DataFrame:
    df = df.copy()
    ema_fast = df["Close"].ewm(span=fast, adjust=False).mean()
    ema_slow = df["Close"].ewm(span=slow, adjust=False).mean()
    df["MACD"] = ema_fast - ema_slow
    df["Signal"] = df["MACD"].ewm(span=signal, adjust=False).mean()
    df["Hist"] = df["MACD"] - df["Signal"]
    # Average volume of the *previous* bars, so the current bar doesn't dilute its own spike.
    df["AvgVol"] = df["Volume"].rolling(vol_window).mean().shift(1)
    df["VolRatio"] = df["Volume"] / df["AvgVol"]
    return df


def _last_cross(diff: pd.Series, lookback: int) -> Tuple[Optional[str], Optional[int]]:
    """Find the most recent sign change of `diff` within the last `lookback` bars."""
    up = (diff > 0) & (diff.shift(1) <= 0)
    down = (diff < 0) & (diff.shift(1) >= 0)
    n = len(diff)
    for i in range(n - 1, max(n - 1 - lookback, 0), -1):
        if up.iloc[i]:
            return "Bullish", n - 1 - i
        if down.iloc[i]:
            return "Bearish", n - 1 - i
    return None, None


def evaluate(df: pd.DataFrame, cross_type: str = "zero", direction: str = "bullish",
             cross_lookback: int = 3, use_price: bool = True, min_change_pct: float = 2.0,
             change_basis: str = "prev_close", change_bars: int = 6,
             use_volume: bool = True, min_vol_ratio: float = 1.5) -> Optional[dict]:
    """Return a result dict for one ticker, with a 'match' flag.

    cross_type: "zero"   -> MACD line crosses the 0 line
                "signal" -> MACD line crosses its signal line
    direction:  "bullish" | "bearish" | "both"
    """
    if len(df) < 40:
        return None

    diff = df["MACD"] if cross_type == "zero" else df["Hist"]
    side, bars_since = _last_cross(diff, cross_lookback)
    # The cross must still hold on the latest bar
    if side == "Bullish" and diff.iloc[-1] <= 0:
        side = None
    if side == "Bearish" and diff.iloc[-1] >= 0:
        side = None
    cross_ok = side is not None and (direction == "both" or side.lower() == direction)

    last = df.iloc[-1]
    price = float(last["Close"])

    dates = pd.Series(df.index.date, index=df.index)
    today = dates.iloc[-1]
    prev_day = df[dates < today]
    if change_basis == "prev_close" and not prev_day.empty:
        ref = float(prev_day["Close"].iloc[-1])
    elif change_basis == "today_open":
        ref = float(df[dates == today]["Open"].iloc[0])
    else:  # last N bars
        ref = float(df["Close"].iloc[-1 - change_bars]) if len(df) > change_bars else float(df["Close"].iloc[0])
    change_pct = (price / ref - 1) * 100 if ref else 0.0
    if side == "Bearish":
        price_ok = change_pct <= -min_change_pct
    else:
        price_ok = change_pct >= min_change_pct

    # Yahoo's final candle of a session often carries little or no volume (a closing price
    # snapshot): keep it for MACD, but judge the volume spike on the last two candles.
    recent = df.iloc[-2:]
    vol_bar = recent.loc[recent["VolRatio"].fillna(0).idxmax()]
    vol_ratio = float(vol_bar["VolRatio"]) if pd.notna(vol_bar["VolRatio"]) else 0.0
    if bars_since is not None:  # accept the spike on the crossover bar too
        vr_cross = df["VolRatio"].iloc[-1 - bars_since]
        if pd.notna(vr_cross):
            vol_ratio = max(vol_ratio, float(vr_cross))
    vol_ok = vol_ratio >= min_vol_ratio

    match = cross_ok and (price_ok or not use_price) and (vol_ok or not use_volume)
    return {
        "Cross": side or "",
        "Bars since cross": bars_since,
        "Price": round(price, 2),
        "Change %": round(change_pct, 2),
        "MACD": round(float(last["MACD"]), 4),
        "Signal": round(float(last["Signal"]), 4),
        "Vol x Avg": round(vol_ratio, 2),
        "Volume": int(vol_bar["Volume"]),
        "Last candle": df.index[-1].tz_localize(None),
        "MACD ✓": cross_ok,
        "Price ✓": price_ok,
        "Volume ✓": vol_ok,
        "match": match,
    }


def scan(tickers: List[str], timeframe: str, tz: Optional[str] = None,
         completed_only: bool = True, strip_suffix: str = "",
         **criteria) -> Tuple[pd.DataFrame, Dict[str, pd.DataFrame]]:
    """Scan all tickers on one timeframe. Returns (results table, {ticker: bars with indicators})."""
    bars = fetch_bars(tickers, timeframe, tz=tz, completed_only=completed_only)
    rows, enriched = [], {}
    for t, df in bars.items():
        name = t[: -len(strip_suffix)] if strip_suffix and t.endswith(strip_suffix) else t
        df = add_indicators(df)
        enriched[name] = df
        res = evaluate(df, **criteria)
        if res:
            res["Ticker"] = name
            rows.append(res)
    table = pd.DataFrame(rows)
    if not table.empty:
        table["Bars since cross"] = table["Bars since cross"].astype("Int64")
        cols = ["Ticker"] + [c for c in table.columns if c != "Ticker"]
        table = table[cols].sort_values(["match", "Bars since cross", "Change %"],
                                        ascending=[False, True, False], na_position="last")
    return table, enriched
