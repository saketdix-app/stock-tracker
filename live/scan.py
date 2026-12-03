"""
Indicator scanner: RSI crossing above 60 and the MACD signal line crossing 0, for F&O and other stocks.

Timeframes
    Daily   every stock the app tracks (index members + F&O stocks), Yahoo daily history + today's live bar
    15m     F&O stocks only (the app keeps 15-minute candles for those), completed candles only

For each stock, within the last N candles (default 3):
    RSI ↑ 60       RSI(14) crossed above 60
    Signal ↑ 0     MACD signal line crossed above 0
    MACD ↑ 0       MACD line crossed above 0 (shown for reference; it usually comes a few candles earlier)
Setup
    Both           RSI ↑ 60 and Signal ↑ 0 within the window, and RSI still above 60 and signal still above 0
    RSI 60         only the RSI cross (signal may already be above 0)
    MACD 0         only the signal-line cross
Trend filter (optional): close above SMA 20 and SMA 50 (daily SMAs, also used for 15m).
Screening only: not a recommendation to buy or sell.
"""
import threading
import time
from typing import Dict, List

import pandas as pd

from .charts import RSI_LEVEL, add_indicators, daily_frame


def _cross_ago(flag: pd.Series, within: int):
    """Candles since the last True in the last `within` candles, else None."""
    tail = flag.iloc[-within:].values
    for i in range(len(tail) - 1, -1, -1):
        if tail[i]:
            return len(tail) - 1 - i
    return None


class Scanner:
    TTL = 30  # seconds between recomputes (shared by all open tabs)

    def __init__(self, engine):
        self.e = engine
        self._cache: Dict[tuple, tuple] = {}
        self._lock = threading.Lock()

    def _row(self, sym: str, df: pd.DataFrame, within: int, fno: bool, daily_sma: pd.DataFrame) -> dict:
        d = add_indicators(df.tail(300))
        last = d.iloc[-1]
        r_ago, s_ago = _cross_ago(d["rsi60_up"], within), _cross_ago(d["sig0_up"], within)
        m_ago = _cross_ago((d["macd"].shift(1) <= 0) & (d["macd"] > 0), within)
        rsi_ok = r_ago is not None and last["rsi"] > RSI_LEVEL
        sig_ok = s_ago is not None and last["signal"] > 0
        setup = "Both" if rsi_ok and sig_ok else "RSI 60" if rsi_ok else "MACD 0" if sig_ok else ""
        sma20, sma50 = (daily_sma["sma20"], daily_sma["sma50"]) if daily_sma is not None else (None, None)
        close = float(last["close"])
        prev = float(d["close"].iloc[-2]) if len(d) > 1 else None
        return {"symbol": sym, "fno": fno, "setup": setup, "ltp": close,
                "chg_pct": (close / prev - 1) * 100 if prev else None,
                "rsi": float(last["rsi"]), "rsi_ago": r_ago, "macd": float(last["macd"]),
                "signal": float(last["signal"]), "sig_ago": s_ago, "macd0_ago": m_ago,
                "sma20": sma20, "sma50": sma50,
                "above_smas": bool(sma20 and sma50 and close > sma20 and close > sma50),
                "sma_trend": bool(sma20 and sma50 and sma20 > sma50)}

    def _daily_smas(self, sym: str):
        df = daily_frame(self.e.cash, sym)
        if len(df) < 50:
            return df, None
        c = df["close"]
        return df, {"sma20": float(c.iloc[-20:].mean()), "sma50": float(c.iloc[-50:].mean())}

    def compute(self, tf: str, within: int) -> List[dict]:
        e = self.e
        fno = set(e.stocks)
        out = []
        if tf == "Daily":
            for sym in sorted(set(e.cash.symbols) | fno):
                df, sm = self._daily_smas(sym)
                if len(df) < 60:
                    continue
                try:
                    out.append(self._row(sym, df, within, sym in fno, sm))
                except Exception:
                    continue
        else:
            now = pd.Timestamp.now(tz="Asia/Kolkata")
            for sym in sorted(fno):
                s = e.stocks[sym]
                n = s.completed_count(now)
                if n < 60:
                    continue
                with e.lock:
                    bars = [list(b) for b in s.bars[:n]]
                df = pd.DataFrame(bars, columns=["time", "open", "high", "low", "close", "volume"]).set_index("time")
                _, sm = self._daily_smas(sym)
                try:
                    out.append(self._row(sym, df, within, True, sm))
                except Exception:
                    continue
        order = {"Both": 0, "RSI 60": 1, "MACD 0": 2, "": 3}
        out.sort(key=lambda r: (order[r["setup"]], -r["rsi"]))
        return out

    def get(self, tf: str, within: int) -> (List[dict], float):
        key = (tf, within)
        with self._lock:
            hit = self._cache.get(key)
            if hit and time.time() - hit[1] < self.TTL:
                return hit
        rows = self.compute(tf, within)
        with self._lock:
            self._cache[key] = (rows, time.time())
        return rows, time.time()
