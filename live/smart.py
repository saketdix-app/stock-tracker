"""Smart Picks: the two rules that held up in testing, instead of the threshold settings.

1. Momentum leaders (all stocks, held about a month), long only.
   Score = return from 12 months ago to 1 month ago (the last month is skipped). Ranked across NIFTY 500 + F&O stocks.
   Tested 2020-2026 on NIFTY 500 (today's members, so the numbers are flattered by survivorship): the top 20,
   rebalanced every 20 trading days, beat the average stock by about 1.2% per 20 days after costs (t = 2.3) and in
   5 of 7 years. The weakest stocks did NOT keep falling, so there is no short list.

2. Opening-range breakout on stocks in play (F&O, intraday), experimental.
   At 09:30, rank F&O stocks by the volume of the 09:15-09:30 candle vs its average over the last 14 sessions. Take the
   top 20 with at least normal volume. Direction = colour of that first candle. Entry = 09:30 open, stop = the other
   end of the first candle, exit 15:15. Tested on 44 days (Oct-Dec 2026): about +0.07% a trade after 0.10% costs,
   42% winners, not statistically proven (t = 1.0-1.7) and weaker in the second half. Tracked live below so its real
   record builds up.

Rules tested and dropped (no edge after costs): MACD/RSI/VWAP/previous-day-level crosses (today's Trade Picks),
relative strength vs NIFTY at 10:15, chasing or fading 3% moves after 13:00, last-15-minute reversals, noise-band
breakouts, a walk-forward ridge model on 14 intraday features, and a walk-forward model mixing 8 daily factors.
Signals only, not a recommendation to buy or sell.
"""
import glob
import json
import logging
import os
import threading
import time
from datetime import date
from typing import Dict, List, Optional

import pandas as pd

from .config import CFG

log = logging.getLogger(__name__)

MOM_LOOKBACK, MOM_SKIP = 252, 21     # 12-month return, skipping the latest month
ORB_TOP, ORB_MIN_RVOL, ORB_BASE_DAYS = 20, 1.0, 14
ORB_EXIT = (15, 15)


class Smart:
    def __init__(self, engine):
        self.e = engine
        self.lock = threading.RLock()
        self.mom_rows: List[dict] = []
        self.mom_at: Optional[pd.Timestamp] = None
        self.orb_base: Dict[str, float] = {}     # symbol -> average 09:15-candle volume, last 14 sessions
        self.orb_status = "waiting"
        self.orb: Dict[str, dict] = {}           # today's picks, by symbol
        self._orb_day: Optional[date] = None

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="smart").start()

    # ------------------------------------------------------------------ loop
    def _loop(self):
        base_day = None
        while True:
            try:
                today = self._now().date()
                if self.e.mode != "demo" and base_day != today and self.e.stocks:
                    self._load_orb_base(today)
                    base_day = today
                self._momentum()
                self._orb_update()
            except Exception as ex:
                self.e._err(f"Smart picks: {ex}")
            time.sleep(10)

    @staticmethod
    def _now() -> pd.Timestamp:
        from .engine import now_ist
        return now_ist()

    # ------------------------------------------------------------------ momentum leaders
    def _momentum(self):
        cash = self.e.cash
        if not cash.daily:
            return
        if self.mom_at is not None and (self._now() - self.mom_at).total_seconds() < 60:
            return
        fno = set(self.e.stocks)
        rows = []
        for s, df in cash.daily.items():
            c = df["Close"]
            if len(c) < MOM_LOOKBACK + 1:
                continue
            q = cash.quotes.get(s) or {}
            ltp = q.get("ltp") or float(c.iloc[-1])
            mom = (c.iloc[-1 - MOM_SKIP] / c.iloc[-1 - MOM_LOOKBACK] - 1) * 100
            sma200 = float(c.iloc[-200:].mean())
            hi52 = float(df["High"].iloc[-252:].max())
            rows.append({"symbol": s, "fno": s in fno, "mom": mom, "ltp": ltp,
                         "chg": (ltp / float(c.iloc[-1]) - 1) * 100,
                         "ret1m": (ltp / float(c.iloc[-22]) - 1) * 100,
                         "vs200": (ltp / sma200 - 1) * 100, "from_hi52": (ltp / max(hi52, ltp) - 1) * 100})
        if not rows:
            return
        rows.sort(key=lambda r: -r["mom"])
        n = len(rows)
        for i, r in enumerate(rows):
            r["rank"] = i + 1
            r["pctile"] = 100 * (1 - i / n)
        with self.lock:
            self.mom_rows = rows
            self.mom_at = self._now()

    def leaders(self, fno_only: bool = False, top: int = 20) -> List[dict]:
        with self.lock:
            rows = [r for r in self.mom_rows if r["fno"]] if fno_only else list(self.mom_rows)
        return rows[:top]

    # ------------------------------------------------------------------ opening-range breakout
    def _base_path(self, d: date) -> str:
        return os.path.join(CFG.data_dir, f"orb_base_{d.isoformat()}.json")

    def _orb_path(self, d: date) -> str:
        return os.path.join(CFG.data_dir, f"orb_{d.isoformat()}.json")

    def _load_orb_base(self, today: date):
        path = self._base_path(today)
        if os.path.exists(path):
            with open(path) as f:
                self.orb_base = json.load(f)
            self.orb_status = f"ready ({len(self.orb_base)} stocks)"
            return
        import yfinance as yf
        self.orb_status = "loading opening-candle volumes"
        names = list(self.e.stocks)
        base: Dict[str, float] = {}
        for i in range(0, len(names), 60):
            chunk = names[i:i + 60]
            try:
                raw = yf.download([f"{n}.NS" for n in chunk], period="30d", interval="15m", group_by="ticker",
                                  progress=False, threads=True, auto_adjust=False)
            except Exception as ex:
                self.e._err(f"Smart picks: opening volumes: {ex}")
                continue
            for n in chunk:
                try:
                    df = raw[f"{n}.NS"].dropna(subset=["Volume"])
                except KeyError:
                    continue
                idx = df.index.tz_convert("Asia/Kolkata")
                first = df[(idx.hour == 9) & (idx.minute == 15) & (idx.date < today)]["Volume"]
                first = first[first > 0].iloc[-ORB_BASE_DAYS:]
                if len(first) >= 8:
                    base[n] = float(first.mean())
        for old in glob.glob(os.path.join(CFG.data_dir, "orb_base_*.json")):
            os.remove(old)
        with open(path, "w") as f:
            json.dump(base, f)
        self.orb_base = base
        self.orb_status = f"ready ({len(base)} stocks)"

    def _orb_update(self):
        now = self._now()
        today = now.date()
        if self._orb_day != today:
            self._orb_day = today
            self.orb = {}
            p = self._orb_path(today)
            if os.path.exists(p):
                with open(p) as f:
                    self.orb = json.load(f)
        if now.weekday() >= 5 or self.e.mode == "demo":
            return
        first_start = now.normalize() + pd.Timedelta(hours=9, minutes=15)
        if not self.orb and now >= first_start + pd.Timedelta(minutes=15) and self.orb_base:
            self._orb_pick(first_start)
        if self.orb:
            self._orb_track(now, first_start)

    def _orb_pick(self, first_start: pd.Timestamp):
        cand = []
        for s, st in self.e.stocks.items():
            base = self.orb_base.get(s)
            bars = [b for b in st.bars if b[0] >= first_start]
            if not base or len(bars) < 2 or bars[0][0] != first_start:
                continue
            t, o, h, l, c, v = bars[0]
            if c == o or v <= 0:
                continue
            rvol = v / base
            if rvol < ORB_MIN_RVOL:
                continue
            side = "LONG" if c > o else "SHORT"
            cand.append({"symbol": s, "side": side, "rvol": rvol, "entry": float(bars[1][1]),
                         "stop": float(l if side == "LONG" else h), "or_high": float(h), "or_low": float(l),
                         "first_chg": (c / o - 1) * 100, "lot": st.u.lot,
                         "time": self._now().isoformat(), "status": "open", "exit_px": None, "exit_time": "",
                         "last": float(bars[-1][4]), "pnl": 0.0, "mfe": 0.0, "mae": 0.0})
        if len(cand) < 5:  # first candles not in yet (feed or candles still loading)
            return
        cand.sort(key=lambda r: -r["rvol"])
        with self.lock:
            self.orb = {r["symbol"]: r for r in cand[:ORB_TOP]}
        self._save()

    def _orb_track(self, now: pd.Timestamp, first_start: pd.Timestamp):
        entry_start = first_start + pd.Timedelta(minutes=15)
        exit_at = now.normalize() + pd.Timedelta(hours=ORB_EXIT[0], minutes=ORB_EXIT[1])
        changed = False
        with self.lock:
            for s, r in self.orb.items():
                if r["status"] != "open":
                    continue
                st = self.e.stocks.get(s)
                if st is None or st.ltp is None:
                    continue
                sign = 1 if r["side"] == "LONG" else -1
                bars = [b for b in st.bars if b[0] >= entry_start]
                hi = max([b[2] for b in bars] + [st.ltp])
                lo = min([b[3] for b in bars] + [st.ltp])
                r["last"] = float(st.ltp)
                r["mfe"] = max(r["mfe"], sign * ((hi if sign > 0 else lo) / r["entry"] - 1) * 100)
                r["mae"] = min(r["mae"], sign * ((lo if sign > 0 else hi) / r["entry"] - 1) * 100)
                if (sign > 0 and lo <= r["stop"]) or (sign < 0 and hi >= r["stop"]):
                    r.update(status="stopped", exit_px=r["stop"], exit_time=now.isoformat())
                elif now >= exit_at:
                    r.update(status="closed 15:15", exit_px=float(st.ltp), exit_time=now.isoformat())
                px = r["exit_px"] if r["exit_px"] is not None else r["last"]
                r["pnl"] = sign * (px / r["entry"] - 1) * 100
                changed = True
        if changed:
            self._save()

    def _save(self):
        with self.lock:
            data = dict(self.orb)
        try:
            with open(self._orb_path(self._orb_day), "w") as f:
                json.dump(data, f)
        except OSError as ex:
            log.warning("smart: save failed: %s", ex)

    def orb_today(self) -> List[dict]:
        with self.lock:
            return sorted(self.orb.values(), key=lambda r: -r["rvol"])

    @staticmethod
    def orb_record(cost: float = 0.10) -> pd.DataFrame:
        """One row per finished day: trades, average result after costs, winners."""
        out = []
        for p in sorted(glob.glob(os.path.join(CFG.data_dir, "orb_20*.json"))):
            with open(p) as f:
                rows = list(json.load(f).values())
            done = [r for r in rows if r["status"] != "open"]
            if not done:
                continue
            net = [r["pnl"] - cost for r in done]
            out.append({"Day": os.path.basename(p)[4:14], "Trades": len(done),
                        "Avg after costs %": sum(net) / len(net), "Winners %": 100 * sum(x > 0 for x in net) / len(net),
                        "Stopped": sum(r["status"] == "stopped" for r in done)})
        return pd.DataFrame(out)
