"""
Sector rotation: which sectors may lead next.

Relative Rotation (RRG-style), each sector against NIFTY 50:
    RS          = 100 * sector / NIFTY 50
    RS-Ratio    = 100 + z-score of RS over the last N periods        (>100: beating NIFTY 50)
    RS-Momentum = 100 + z-score of the 1-period change of RS-Ratio  (>100: that lead is growing)
Quadrants (sectors tend to rotate clockwise): Improving -> Leading -> Weakening -> Lagging.

Next-up score (-100 .. +100), each part scaled to -1..+1 and weighted:
    Rotation momentum   25   RS-Momentum - 100 (±2 = full)
    RS-Ratio heading    10   RS-Ratio change over the last 3 periods (±1.5 = full)
    Breadth level       10   % of sector stocks above their 20 EMA (0% = -1, 100% = +1)
    Breadth thrust      15   that % now vs 5 sessions ago (±30 points = full)
    Breakouts           10   % of stocks at a 20-day or 52-week high today (25% = full)
    Acceleration        15   1-week return vs a quarter of the 1-month return (±2% = full)
    F&O build-up        15   share of the sector's F&O stocks in long build-up (price up, OI up)
                             minus share in short build-up (price down, OI up)
Sector history: NSE indices via Yahoo where Yahoo has it; otherwise an equal-weight composite of
the index's stocks (marked ≈). Today's value comes live from NSE.
"""
import os
import threading
from datetime import date
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from .cash import TZ, _clip
from .config import CFG

BENCH = "NIFTY 50"
# Sector (NSE name) -> Yahoo ticker, None = build from constituents
SECTORS = {
    "NIFTY BANK": "^NSEBANK", "NIFTY FINANCIAL SERVICES": "NIFTY_FIN_SERVICE.NS", "NIFTY PSU BANK": "^CNXPSUBANK",
    "NIFTY IT": "^CNXIT", "NIFTY PHARMA": "^CNXPHARMA", "NIFTY HEALTHCARE INDEX": None, "NIFTY AUTO": "^CNXAUTO",
    "NIFTY FMCG": "^CNXFMCG", "NIFTY METAL": "^CNXMETAL", "NIFTY REALTY": "^CNXREALTY", "NIFTY ENERGY": "^CNXENERGY",
    "NIFTY OIL & GAS": None, "NIFTY MEDIA": None, "NIFTY CONSUMER DURABLES": None, "NIFTY INFRASTRUCTURE": "^CNXINFRA",
    "NIFTY PSE": "^CNXPSE", "NIFTY CPSE": None,
}
YAHOO_BENCH = "^NSEI"
WINDOW = {"Weekly": 10, "Daily": 14}
QUAD_ORDER = ["Improving", "Leading", "Weakening", "Lagging"]


def quadrant(rsr: float, rsm: float) -> str:
    if rsr >= 100:
        return "Leading" if rsm >= 100 else "Weakening"
    return "Improving" if rsm >= 100 else "Lagging"


def rrg(sec: pd.Series, bench: pd.Series, n: int) -> pd.DataFrame:
    d = pd.concat([sec, bench], axis=1, join="inner").dropna()
    rs = (100 * d.iloc[:, 0] / d.iloc[:, 1]).ewm(span=3, adjust=False).mean()  # light smoothing, less zig-zag
    rsr = 100 + (rs - rs.rolling(n).mean()) / rs.rolling(n).std()
    roc = rsr.diff().ewm(span=3, adjust=False).mean()
    rsm = 100 + (roc - roc.rolling(n).mean()) / roc.rolling(n).std()
    return pd.DataFrame({"rsr": rsr, "rsm": rsm}).dropna()


class Rotation:
    def __init__(self, cash):
        self.cash = cash
        self.hist: Dict[str, pd.Series] = {}  # completed daily closes per sector + NIFTY 50
        self.proxy: set = set()
        self.breadth5: Dict[str, Optional[float]] = {}  # % above 20 EMA, 5 sessions ago
        self.status = "not loaded"
        self._lock = threading.Lock()
        self._started = False

    # ------------------------------------------------------------ history
    def start(self):
        if not self._started:
            self._started = True
            threading.Thread(target=self._load, daemon=True, name="rotation").start()

    def _load(self):
        import time

        import yfinance as yf

        try:
            self.status = "loading index history"
            path = os.path.join(CFG.data_dir, f"sector_hist_{date.today().isoformat()}.pkl")
            today = pd.Timestamp.now(tz=TZ).date()
            if os.path.exists(path):
                hist = pd.read_pickle(path)
            else:
                tick = [YAHOO_BENCH] + [t for t in SECTORS.values() if t]
                raw = yf.download(tick, period="2y", interval="1d", group_by="ticker", progress=False,
                                  auto_adjust=False, threads=True)
                hist = {}
                for name, t in [(BENCH, YAHOO_BENCH)] + [(k, v) for k, v in SECTORS.items() if v]:
                    try:
                        c = raw[t]["Close"].dropna()
                    except KeyError:
                        continue
                    c = c[[x.date() < today for x in c.index]]
                    if len(c) > 100:
                        c.index = pd.DatetimeIndex([x.date() for x in c.index])
                        hist[name] = c
                pd.to_pickle(hist, path)
            # Constituent composites need the stocks' daily history (loaded by CashMarket)
            while not self.cash.daily:
                self.status = "waiting for stock history"
                time.sleep(2)
            daily = self.cash.daily
            proxy = set()
            for name, t in SECTORS.items():
                if name in hist:
                    continue
                comp = self._composite(self.cash.members.get(name, []), daily)
                if comp is not None:
                    hist[name] = comp
                    proxy.add(name)
            b5 = {}
            for name in SECTORS:
                b5[name] = self._breadth_ago(self.cash.members.get(name, []), daily, 5)
            with self._lock:
                self.hist, self.proxy, self.breadth5 = hist, proxy, b5
            self.status = f"ready ({len(hist) - 1} sectors)"
        except Exception as ex:
            self.status = f"error: {ex}"[:200]

    @staticmethod
    def _composite(members: List[str], daily: Dict[str, pd.DataFrame]) -> Optional[pd.Series]:
        rets = []
        for s in members:
            df = daily.get(s)
            if df is not None and len(df) > 100:
                c = df["Close"].copy()
                c.index = pd.DatetimeIndex([x.date() for x in c.index])
                r = c.pct_change()
                rets.append(r[r.abs() < 0.2])  # drop split/bonus days
        if len(rets) < 3:
            return None
        avg = pd.concat(rets, axis=1).mean(axis=1, skipna=True).fillna(0)
        return 1000 * (1 + avg).cumprod()

    @staticmethod
    def _breadth_ago(members: List[str], daily: Dict[str, pd.DataFrame], ago: int) -> Optional[float]:
        above = n = 0
        for s in members:
            df = daily.get(s)
            if df is None or len(df) < 30 + ago:
                continue
            c = df["Close"]
            ema = c.ewm(span=20, adjust=False).mean()
            n += 1
            above += bool(c.iloc[-1 - ago] > ema.iloc[-1 - ago])
        return above / n * 100 if n else None

    # ------------------------------------------------------------ live series
    def _live_value(self, name: str) -> Optional[float]:
        """Today's value: NSE live index level, or the composite moved by today's equal-weight return."""
        if name in self.proxy:
            chg = [r["chg_pct"] for r in self.cash.rows(self.cash.members.get(name, []))
                   if r["chg_pct"] is not None and abs(r["chg_pct"]) <= 20]
            return float(self.hist[name].iloc[-1] * (1 + np.mean(chg) / 100)) if chg else None
        r = self.cash.index_row(name)
        return float(r["last"]) if r and r.get("last") not in (None, "") else None

    def series(self, name: str, live: bool = True) -> Optional[pd.Series]:
        s = self.hist.get(name)
        if s is None:
            return None
        if live and pd.Timestamp.now(tz=TZ).weekday() < 5:
            v = self._live_value(name)
            if v:
                s = s.copy()
                s.loc[pd.Timestamp(pd.Timestamp.now(tz=TZ).date())] = v
        return s

    @staticmethod
    def _resample(s: pd.Series, tf: str) -> pd.Series:
        return s.resample("W-FRI").last().dropna() if tf == "Weekly" else s

    # ------------------------------------------------------------ table
    def table(self, tf: str = "Weekly", tail: int = 8) -> (pd.DataFrame, Dict[str, pd.DataFrame]):
        """One row per sector with RRG position, the next-up score and its parts; plus each sector's tail."""
        bench = self.series(BENCH)
        if bench is None:
            return pd.DataFrame(), {}
        n = WINDOW[tf]
        bench_tf = self._resample(bench, tf)
        fno = {r["symbol"]: r for r in self.cash.e.compute_rows()} if getattr(self.cash.e, "stocks", None) else {}
        rows, tails = [], {}
        for name in SECTORS:
            s = self.series(name)
            if s is None:
                continue
            g = rrg(self._resample(s, tf), bench_tf, n)
            if len(g) < 4:
                continue
            tails[name] = g.iloc[-tail:]
            rsr, rsm = float(g["rsr"].iloc[-1]), float(g["rsm"].iloc[-1])
            heading = rsr - float(g["rsr"].iloc[-4])
            r5 = (s.iloc[-1] / s.iloc[-6] - 1) * 100 if len(s) > 6 else None
            r20 = (s.iloc[-1] / s.iloc[-21] - 1) * 100 if len(s) > 21 else None
            accel = r5 - r20 / 4 if r5 is not None and r20 is not None else None

            members = self.cash.members.get(name, [])
            mrows = [r for r in self.cash.rows(members) if r["chg_pct"] is not None and r.get("ema20")]
            breadth = sum(r["ltp"] > r["ema20"] for r in mrows) / len(mrows) * 100 if mrows else None
            b5 = self.breadth5.get(name)
            thrust = breadth - b5 if breadth is not None and b5 is not None else None
            brk = (sum(("20D breakout" in r["tags"]) or ("52W high" in r["tags"]) for r in mrows) / len(mrows) * 100
                   if mrows else None)
            f = [fno[m] for m in members if m in fno and fno[m]["chg_pct"] is not None
                 and fno[m]["oi_chg_pct"] is not None and not fno[m]["note"]]
            long_b = sum(x["chg_pct"] > 0 and x["oi_chg_pct"] > 1 for x in f)
            short_b = sum(x["chg_pct"] < 0 and x["oi_chg_pct"] > 1 for x in f)
            build = (long_b - short_b) / len(f) if f else None

            parts = {
                "p_rot": 25 * _clip((rsm - 100) / 2),
                "p_head": 10 * _clip(heading / 1.5),
                "p_breadth": 10 * (_clip(breadth / 50 - 1) if breadth is not None else 0),
                "p_thrust": 15 * _clip((thrust or 0) / 30),
                "p_brk": 10 * (_clip(brk / 25) if brk is not None else 0),
                "p_accel": 15 * _clip((accel or 0) / 2),
                "p_fno": 15 * _clip(build or 0),
            }
            ir = self.cash.index_row(name) or {}
            rows.append({
                "sector": name, "label": name.replace("NIFTY ", "").replace(" INDEX", "").replace("FINANCIAL SERVICES", "FIN SERVICES")
                                         .replace("CONSUMER DURABLES", "CONS DURABLES").replace("INFRASTRUCTURE", "INFRA")
                                         + (" ≈" if name in self.proxy else ""),
                "quadrant": quadrant(rsr, rsm), "rsr": rsr, "rsm": rsm, "heading": heading,
                "chg": pd.to_numeric(ir.get("percentChange"), errors="coerce"), "r5": r5, "r20": r20, "accel": accel,
                "breadth": breadth, "thrust": thrust, "breakouts": brk,
                "fno_n": len(f), "long_b": long_b, "short_b": short_b,
                "score": round(sum(parts.values()), 1), **parts,
            })
        df = pd.DataFrame(rows)
        if not df.empty:
            df = df.sort_values("score", ascending=False).reset_index(drop=True)
        return df, tails
