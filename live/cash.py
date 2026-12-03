"""
Cash-market side: index constituents, daily history, live quotes for every stock in the
tracked indices, NSE index values, and the daily momentum signals.

Momentum score (-100 .. +100), each part scaled to -1..+1 and weighted:
    Day change              20   today's % move (±3% = full)
    Relative strength       15   move vs NIFTY 50 today (±2% = full)
    Price vs VWAP           15   above/below today's average traded price (±1% = full)
    Trend                   20   price above 20 EMA, 50 DMA, 200 DMA (each counts a third)
    RSI(14, daily)          10   (RSI-50)/20
    1-month return          10   20-day return (±10% = full)
    Position in day range   10   close near day high = +1, near low = -1
Relative volume (RVOL) is not in the score: it is the conviction filter for the "strong" views
and for breakouts, because a move on thin volume is easier to reverse.
"""
import json
import logging
import os
import threading
import time
from datetime import date, datetime
from typing import Dict, List, Optional

import pandas as pd
import requests

from .config import CFG
from .nse_data import HEADERS

log = logging.getLogger("cash")

# Display name (as NSE names the index) -> constituent file id on nsearchives
INDEX_FILES = {
    "NIFTY 50": "nifty50", "NIFTY NEXT 50": "niftynext50", "NIFTY 100": "nifty100", "NIFTY 200": "nifty200",
    "NIFTY 500": "nifty500", "NIFTY MIDCAP 100": "niftymidcap100", "NIFTY MIDCAP 150": "niftymidcap150",
    "NIFTY SMALLCAP 100": "niftysmallcap100", "NIFTY SMALLCAP 250": "niftysmallcap250",
    "NIFTY MIDSMALLCAP 400": "niftymidsmallcap400", "NIFTY BANK": "niftybank", "NIFTY FINANCIAL SERVICES": "niftyfinance",
    "NIFTY PSU BANK": "niftypsubank", "NIFTY IT": "niftyit", "NIFTY PHARMA": "niftypharma",
    "NIFTY HEALTHCARE INDEX": "niftyhealthcare", "NIFTY AUTO": "niftyauto", "NIFTY FMCG": "niftyfmcg",
    "NIFTY METAL": "niftymetal", "NIFTY REALTY": "niftyrealty", "NIFTY ENERGY": "niftyenergy",
    "NIFTY OIL & GAS": "niftyoilgas", "NIFTY MEDIA": "niftymedia", "NIFTY CONSUMER DURABLES": "niftyconsumerdurables",
    "NIFTY INFRASTRUCTURE": "niftyinfra", "NIFTY PSE": "niftypse", "NIFTY CPSE": "niftycpse",
}
MEMBERS_URL = "https://nsearchives.nseindia.com/content/indices/ind_{}list.csv"
ALL_INDICES_URL = "https://www.nseindia.com/api/allIndices"
TZ = "Asia/Kolkata"


def _clip(x: Optional[float], lo: float = -1.0, hi: float = 1.0) -> float:
    if x is None or pd.isna(x):
        return 0.0
    return max(lo, min(hi, x))


class CashMarket:
    def __init__(self, engine):
        self.e = engine
        self.members: Dict[str, List[str]] = {}
        self.symbols: List[str] = []
        self.token_sym: Dict[str, str] = {}
        self.sym_token: Dict[str, str] = {}
        self.quotes: Dict[str, dict] = {}
        self.feat: Dict[str, dict] = {}
        self.daily: Dict[str, pd.DataFrame] = {}
        self.daily_status = "not loaded"
        self.rotation = None  # sector rotation (live/rotation.py), shared by Index Movers and Trade Picks
        from .news import News
        self.news = News(self)  # market news (live/news.py), started with the rest in start()
        self.indices: List[dict] = []
        self.indices_time: Optional[pd.Timestamp] = None
        self.indices_err = ""
        self.lock = threading.RLock()

    # ------------------------------------------------------------ universe
    def load_universe(self, eq_tokens: Dict[str, str], extra: Optional[List[str]] = None):
        """Index constituents, plus `extra` symbols (the F&O stocks) so they also get daily history and VWAP."""
        path = os.path.join(CFG.data_dir, f"index_members_{date.today().isoformat()}.json")
        if os.path.exists(path):
            with open(path) as f:
                self.members = json.load(f)
        else:
            s = requests.Session()
            s.headers.update(HEADERS)
            for name, fid in INDEX_FILES.items():
                try:
                    r = s.get(MEMBERS_URL.format(fid), timeout=20)
                    r.raise_for_status()
                    df = pd.read_csv(pd.io.common.StringIO(r.text))
                    self.members[name] = sorted(df.loc[df["Series"] == "EQ", "Symbol"].astype(str).str.strip())
                except Exception as ex:
                    self.e._err(f"Index list {name}: {ex}")
            if self.members:
                with open(path, "w") as f:
                    json.dump(self.members, f)
        self.symbols = sorted({s for m in self.members.values() for s in m} | set(extra or []))
        self.sym_token = {s: eq_tokens[s] for s in self.symbols if s in eq_tokens}
        self.token_sym = {t: s for s, t in self.sym_token.items()}

    # ------------------------------------------------------------ live quotes
    def on_snapshot(self, q: dict):
        sym = self.token_sym.get(str(q.get("symbolToken")))
        if not sym:
            return
        self.quotes[sym] = {
            "ltp": float(q.get("ltp") or 0), "open": float(q.get("open") or 0), "high": float(q.get("high") or 0),
            "low": float(q.get("low") or 0), "prev_close": float(q.get("close") or 0),
            "volume": int(q.get("tradeVolume") or 0), "vwap": float(q.get("avgPrice") or 0),
            "ts": pd.Timestamp.now(tz=TZ)}

    def on_tick(self, token: str, m: dict, ts: pd.Timestamp):
        sym = self.token_sym.get(token)
        if not sym:
            return
        q = self.quotes.setdefault(sym, {})
        ltp = (m.get("last_traded_price") or 0) / 100
        if ltp:
            q["ltp"] = ltp
        for src, dst in (("open_price_of_the_day", "open"), ("high_price_of_the_day", "high"),
                         ("low_price_of_the_day", "low"), ("closed_price", "prev_close"),
                         ("average_traded_price", "vwap")):
            v = m.get(src)
            if v:
                q[dst] = v / 100
        if m.get("volume_trade_for_the_day") is not None:
            q["volume"] = int(m["volume_trade_for_the_day"])
        q["ts"] = ts

    # ------------------------------------------------------------ background work
    def start(self):
        from .rotation import Rotation
        if self.rotation is None:
            self.rotation = Rotation(self)
        self.rotation.start()
        self.news.start()
        threading.Thread(target=self._load_daily, daemon=True, name="daily").start()
        threading.Thread(target=self._poll_indices, daemon=True, name="indices").start()

    def _poll_indices(self):
        s = requests.Session()
        s.headers.update(HEADERS)
        while True:
            try:
                r = s.get(ALL_INDICES_URL, timeout=15)
                r.raise_for_status()
                self.indices = r.json()["data"]
                self.indices_time = pd.Timestamp.now(tz=TZ)
                self.indices_err = ""
            except Exception as ex:
                self.indices_err = str(ex)[:200]
            time.sleep(30)

    def _load_daily(self):
        import yfinance as yf

        while not self.symbols:
            time.sleep(1)
        syms = list(self.symbols)
        path = os.path.join(CFG.data_dir, f"daily_{date.today().isoformat()}.pkl")
        today = pd.Timestamp.now(tz=TZ).date()
        frames: Dict[str, pd.DataFrame] = {}
        if os.path.exists(path):
            frames = pd.read_pickle(path)
        todo = [s for s in syms if s not in frames]
        for i in range(0, len(todo), 100):
            chunk = todo[i:i + 100]
            self.daily_status = f"loading daily history {len(frames)}/{len(syms)}"
            for attempt in range(3):
                try:
                    raw = yf.download([f"{s}.NS" for s in chunk], period="15mo", interval="1d", group_by="ticker",
                                      progress=False, threads=True, auto_adjust=False)
                    break
                except Exception as ex:
                    self.e._err(f"Yahoo daily: {ex}")
                    time.sleep(5 * (attempt + 1))
            else:
                continue
            for s in chunk:
                try:
                    df = raw[f"{s}.NS"].dropna(subset=["Close"])
                except KeyError:
                    continue
                df = df[[d.date() < today for d in df.index]]  # completed sessions only
                if len(df) >= 30:
                    frames[s] = df[["Open", "High", "Low", "Close", "Volume"]]
        pd.to_pickle(frames, path)
        with self.lock:
            self.daily = frames
            self.feat = {s: self._features(df) for s, df in frames.items()}
        missing = len(syms) - len(frames)
        self.daily_status = f"ready ({len(frames)} stocks" + (f", {missing} without history)" if missing else ")")

    @staticmethod
    def _features(df: pd.DataFrame) -> dict:
        c, h, l, v = df["Close"], df["High"], df["Low"], df["Volume"]
        d = c.diff()
        ag = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean().iloc[-1]
        al = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean().iloc[-1]
        return {
            "prev_close": float(c.iloc[-1]),
            "ema20": float(c.ewm(span=20, adjust=False).mean().iloc[-1]),
            "sum49": float(c.iloc[-49:].sum()), "n49": int(min(49, len(c))),
            "sum199": float(c.iloc[-199:].sum()) if len(c) >= 199 else None,
            "ag": float(ag), "al": float(al),
            "high20": float(h.iloc[-20:].max()), "low20": float(l.iloc[-20:].min()),
            "hi52": float(h.iloc[-252:].max()), "lo52": float(l.iloc[-252:].min()),
            "avgvol20": float(v.iloc[-20:].mean()),
            "c20": float(c.iloc[-20]), "c5": float(c.iloc[-5]),
            "ph": float(h.iloc[-1]), "pl": float(l.iloc[-1]),  # previous session high / low
            "rng20": float(((h - l) / c).iloc[-20:].mean() * 100),  # average daily range, % of close
        }

    # ------------------------------------------------------------ indices
    def index_row(self, name: str) -> Optional[dict]:
        return next((x for x in self.indices if x.get("index") == name), None)

    def bench_chg(self) -> Optional[float]:
        r = self.index_row("NIFTY 50")
        return float(r["percentChange"]) if r else None

    # ------------------------------------------------------------ momentum rows
    @staticmethod
    def _session_fraction(now: pd.Timestamp) -> float:
        start = now.normalize() + pd.Timedelta(hours=9, minutes=15)
        f = (now - start).total_seconds() / (375 * 60)
        return min(max(f, 0.05), 1.0)

    def rows(self, symbols: List[str]) -> List[dict]:
        bench = self.bench_chg()
        now = pd.Timestamp.now(tz=TZ)
        frac = self._session_fraction(now) if now.weekday() < 5 else 1.0
        out = []
        for sym in symbols:
            q = self.quotes.get(sym) or {}
            f = self.feat.get(sym)
            ltp = q.get("ltp")
            pc = q.get("prev_close") or (f or {}).get("prev_close")
            row = {"symbol": sym, "ltp": ltp, "chg_pct": None, "score": None, "view": "", "tags": "",
                   "rvol": None, "vwap_pct": None, "rs_pct": None, "rsi": None, "ret20": None, "gap_pct": None,
                   "range_pos": None, "volume": q.get("volume")}
            if not ltp or not pc:
                out.append(row)
                continue
            chg = (ltp / pc - 1) * 100
            row["chg_pct"] = chg
            if abs(chg) > 20:
                row.update(view="Check", tags="⚠ corporate action? (split/bonus)")
                out.append(row)
                continue
            hi, lo, op, vwap = q.get("high") or ltp, q.get("low") or ltp, q.get("open"), q.get("vwap")
            rng = (ltp - lo) / (hi - lo) if hi > lo else 0.5
            vwap_pct = (ltp / vwap - 1) * 100 if vwap else None
            rs = chg - bench if bench is not None else None
            gap = (op / pc - 1) * 100 if op else None
            row.update(range_pos=rng, vwap_pct=vwap_pct, rs_pct=rs, gap_pct=gap)

            trend = rsi = ret20 = rvol = None
            tags = []
            ema20 = dma50 = dma200 = None
            if f:
                a = 2 / 21
                ema20 = f["ema20"] * (1 - a) + ltp * a
                dma50 = (f["sum49"] + ltp) / (f["n49"] + 1)
                dma200 = (f["sum199"] + ltp) / 200 if f["sum199"] else None
                ch = ltp - f["prev_close"]
                ag = (f["ag"] * 13 + max(ch, 0)) / 14
                al = (f["al"] * 13 + max(-ch, 0)) / 14
                rsi = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
                ret20 = (ltp / f["c20"] - 1) * 100
                vol = q.get("volume")
                rvol = vol / (f["avgvol20"] * frac) if vol and f["avgvol20"] else None
                parts = [1 if ltp > ema20 else -1, 1 if ltp > dma50 else -1]
                if dma200:
                    parts.append(1 if ltp > dma200 else -1)
                trend = sum(parts) / len(parts)
                strong_rvol = rvol is not None and rvol >= 1.5
                if ltp > f["high20"] and chg > 0:
                    tags.append("🚀 20D breakout" + ("" if strong_rvol else " (low vol)"))
                if ltp < f["low20"] and chg < 0:
                    tags.append("🔻 20D breakdown" + ("" if strong_rvol else " (low vol)"))
                if max(hi, ltp) >= f["hi52"]:
                    tags.append("🏔 52W high")
                elif ltp >= f["hi52"] * 0.98:
                    tags.append("near 52W high")
                if min(lo, ltp) <= f["lo52"]:
                    tags.append("🕳 52W low")
                if dma200 and ltp > ema20 > dma50 > dma200:
                    tags.append("💪 uptrend")
                if dma200 and ltp < ema20 < dma50 < dma200:
                    tags.append("📉 downtrend")
                if rsi >= 75:
                    tags.append("⚠ overbought")
                elif rsi <= 25:
                    tags.append("⚠ oversold")
                if rvol is not None and rvol >= 2:
                    tags.append("🔥 volume x%.1f" % rvol)
            if gap is not None and abs(gap) >= 2:
                tags.append(("⬆ gap up " if gap > 0 else "⬇ gap down ") + f"{gap:+.1f}%")

            score = (20 * _clip(chg / 3) + 15 * _clip((rs or 0) / 2) + 15 * _clip((vwap_pct or 0) / 1)
                     + 20 * (trend or 0) + 10 * _clip(((rsi or 50) - 50) / 20) + 10 * _clip((ret20 or 0) / 10)
                     + 10 * (2 * rng - 1))
            conviction = rvol is not None and rvol >= 1.2
            if score >= 50 and conviction:
                view = "Strong bullish"
            elif score >= 25:
                view = "Bullish"
            elif score <= -50 and conviction:
                view = "Strong bearish"
            elif score <= -25:
                view = "Bearish"
            else:
                view = "Neutral"
            row.update(score=round(score, 1), view=view, tags="  ".join(tags), rvol=rvol, rsi=rsi, ret20=ret20,
                       ema20=ema20, dma50=dma50, dma200=dma200)
            out.append(row)
        return out

    def demo_quotes(self):
        """DEMO mode: last daily bar as the quote (no live feed)."""
        for s, df in self.daily.items():
            last = df.iloc[-1]
            prev = df.iloc[-2]
            self.quotes[s] = {"ltp": float(last.Close), "open": float(last.Open), "high": float(last.High),
                              "low": float(last.Low), "prev_close": float(prev.Close), "volume": int(last.Volume),
                              "vwap": float((last.High + last.Low + last.Close) / 3), "ts": None}
