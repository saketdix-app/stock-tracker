"""
Trade Picks: ranks F&O stocks with a 0-100 trade score instead of the all-or-nothing 3-rule signal.

For each stock both sides are scored and the stronger side is kept. Parts (each 0..1, weighted):
    OI build-up        20   Long build-up (price up, OI up) for longs / short build-up for shorts, scaled by
                            day OI change vs SIGNAL_OI_PCT (70%) and OI change in the last 45 min (30%, +1% = full).
                            Short covering / long unwinding count 0.35.
    15m MACD           15   fresh cross in that direction within N candles = 1, on that side only = 0.4
                            (cross = MACD or signal line crossed 0 today and still on that side, by default;
                            see the MACD rule under Settings)
    15m RSI(14)        10   longs: 0 at RSI 50, full at the RSI level (60); shorts: 0 at 50, full at 100 - level (40)
    SMA 20D            10   LTP vs the daily SMA 20 (today's LTP as the 20th close): right side = 0.6, full at 2% beyond;
                            wrong side = 0
    VWAP side           5   right side of VWAP: 0.5 at VWAP, 1 at 0.5% beyond; wrong side = 0
    Relative volume    10   volume of the cross candle (or last candle) vs the same 15m slot on earlier days;
                            0 at 0.8x, full at 1.5x
    Displacement       10   move from today's open divided by the stock's normal daily range
                            (average of (high - low) / close over the last 20 sessions): 0 at the open,
                            full at 0.75x the normal range in that direction. A 2% move counts more on a stock
                            that usually moves 1% a day than on one that moves 4%. Falls back to the day change
                            vs SIGNAL_PRICE_PCT until daily history has loaded.
    Daily trend         5   the stock's daily momentum score (Stock Momentum page), full at +-50
    Sector             10   sector's rotation quadrant vs NIFTY 50 (weekly): longs like Leading/Improving,
                            shorts like Weakening/Lagging
    Market              5   NIFTY 50 direction today; halved when India VIX > 20

Risk levels (on the stock price, 15m chart):
    stop    swing low (long) / swing high (short) of the last 6 completed candles, kept between 0.75 and 2.5 ATR(14)
    target  nearest of day high, previous-day high, 20-day high, 52-week high at least 1 ATR away (mirror for shorts),
            otherwise 3 ATR
    2R      entry + 2 x the stop distance (minus for shorts): a fixed reward of twice the risk
    R:R     reward / risk to the level target.  Risk per lot = stop distance x lot size.

PDH / PDL tag (previous day's high / low):
    above PDH / below PDL       price is beyond yesterday's high / low now (breakout / breakdown)
    swept PDH / swept PDL       today's high / low went beyond it but price came back (failed break, a trap)

Status
    Avoid   in the F&O ban list, results/board meeting/corporate event today or within 2 days, >20% move
            (split/bonus), thin futures (< Rs 25 cr turnover pace), or R:R below 1.5
    Ready   score >= 65, fresh MACD cross and matching build-up, RSI past the level (>= 60 long, <= 40 short) and
            LTP on the right side of SMA 20D, between 09:30 and 14:45 IST
            (the RSI and SMA checks follow the switches under Settings, shared with F&O Signals)
    Watch   score >= 45 (or Ready outside the entry window)
Buy zone / sell zone and exits (sidebar): a stock enters the buy zone (LONG) or sell zone (SHORT) when it first
reaches Ready. The entry is the LTP at that moment. From then on it is followed with these exit rules, first one wins:
    Stop        LTP reaches the stop. The stop starts at the pick's stop, moves to the entry (breakeven) once the
                trade is 1R in profit, and to entry + 1R once it is 2R in profit (R = entry - first stop)
    Target      LTP reaches the pick's target (nearest day / previous-day / 20-day / 52-week level)
    Reversal    the 15m MACD line closes back on the other side of 0 (below 0 for a long, above 0 for a short),
                the opposite of the cross that put it in the zone
    Time        15:15 IST: F&O intraday positions are closed before the 15:30 close
Until then it shows Hold with the current stop. Exits are signals for you to act on; the app never places orders.

Screening only: not a recommendation to buy or sell. The weights are not backtested; the track record shows how
Ready and Watch picks actually moved (1 hour later, at the close, and whether target or stop was hit first).
"""
import glob
import json
import os
import threading
import time
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

import pandas as pd
import requests

from .cash import TZ, _clip
from .config import CFG
from .indicators import cross_phrase
from .nse_data import HEADERS

BAN_URL = "https://nsearchives.nseindia.com/content/fo/fo_secban.csv"
EVENTS_URL = "https://www.nseindia.com/api/event-calendar"
# Most specific sector first, so a private bank maps to BANK rather than FINANCIAL SERVICES
SECTOR_ORDER = ["NIFTY PSU BANK", "NIFTY BANK", "NIFTY IT", "NIFTY PHARMA", "NIFTY AUTO", "NIFTY FMCG", "NIFTY METAL",
                "NIFTY REALTY", "NIFTY OIL & GAS", "NIFTY ENERGY", "NIFTY MEDIA", "NIFTY CONSUMER DURABLES",
                "NIFTY HEALTHCARE INDEX", "NIFTY FINANCIAL SERVICES", "NIFTY INFRASTRUCTURE", "NIFTY CPSE", "NIFTY PSE"]
QUAD_SCORE = {1: {"Leading": 1.0, "Improving": 0.8, "Weakening": 0.3, "Lagging": 0.0},
              -1: {"Lagging": 1.0, "Weakening": 0.8, "Improving": 0.3, "Leading": 0.0}}
WEIGHTS = {"buildup": 20, "macd": 15, "rsi": 10, "sma": 10, "vwap": 5, "rvol": 10, "disp": 10, "trend": 5,
           "sector": 10, "market": 5}
READY, WATCH = 65, 45
MIN_RR = 1.5
MIN_TURNOVER_CR = 25


def _atr(bars: List[list], n: int = 14) -> Optional[float]:
    if len(bars) < n + 1:
        return None
    tr = [max(b[2] - b[3], abs(b[2] - p[4]), abs(b[3] - p[4])) for p, b in zip(bars[:-1], bars[1:])]
    return sum(tr[-n:]) / n


def _slot_rvol(bars: List[list], i: int) -> Optional[float]:
    """Volume of bars[i] vs the average of the same 15m slot on earlier days."""
    t = bars[i][0]
    same = [b[5] for b in bars[:i] if b[0].time() == t.time() and b[0].date() < t.date() and b[5]]
    if len(same) >= 2:
        return bars[i][5] / (sum(same[-5:]) / len(same[-5:]))
    prior = sorted(b[5] for b in bars[max(0, i - 50):i] if b[5])
    return bars[i][5] / prior[len(prior) // 2] if len(prior) >= 10 else None


class Picks:
    def __init__(self, engine):
        self.e = engine
        self.rows: List[dict] = []
        self.ban: set = set()
        self.ban_date = ""
        self.events: Dict[str, str] = {}   # symbol -> "Financial Results 03-Dec"
        self.ext_status = "not loaded"
        self.updated: Optional[pd.Timestamp] = None
        self._sector_of: Dict[str, str] = {}
        self._quads: Dict[str, str] = {}
        self._quads_at = 0.0
        self._last_save = 0.0
        self.track: Dict[str, dict] = {}
        self.exits = []   # exit signals of buy/sell zone stocks, oldest first
        self.alerts: List[dict] = []  # stocks that reached Ready today, oldest first (one per symbol + side)
        self._track_path = os.path.join(CFG.data_dir, f"picks_{'demo_' if engine.mode == 'demo' else ''}"
                                                      f"{date.today().isoformat()}.json")
        if os.path.exists(self._track_path):
            try:
                with open(self._track_path) as f:
                    self.track = json.load(f)
            except (OSError, ValueError):
                self.track = {}
        self.alerts = sorted((self._alert(t) for t in self.track.values() if t["status"] == "Ready"),
                             key=lambda a: a["time"])
        threading.Thread(target=self._external_loop, daemon=True, name="picks-ext").start()

    # ------------------------------------------------------------ NSE ban list + event calendar
    def _external_loop(self):
        while True:
            s = requests.Session()
            s.headers.update(HEADERS)
            errs = []
            try:
                r = s.get(BAN_URL, timeout=20)
                r.raise_for_status()
                lines = [x.strip() for x in r.text.splitlines() if x.strip()]
                self.ban_date = lines[0].split(":")[0].replace("Securities in Ban For Trade Date", "").strip() \
                    if lines else ""
                self.ban = {x.split(",", 1)[1].strip() for x in lines[1:] if "," in x}
            except Exception as ex:
                errs.append(f"ban list: {ex}")
            try:
                s.get("https://www.nseindia.com/", timeout=20)
                data = s.get(EVENTS_URL, timeout=20).json()
                today = date.today()
                ev = {}
                for x in data if isinstance(data, list) else []:
                    try:
                        d = datetime.strptime(x.get("date", ""), "%d-%b-%Y").date()
                    except ValueError:
                        continue
                    if today <= d <= today + timedelta(days=2):
                        ev.setdefault(x["symbol"], f"{x.get('purpose', 'event')} {d:%d-%b}")
                self.events = ev
            except Exception as ex:
                errs.append(f"event calendar: {ex}")
            self.ext_status = "; ".join(errs)[:200] if errs else f"ok {pd.Timestamp.now(tz=TZ):%H:%M}"
            time.sleep(1800)

    # ------------------------------------------------------------ context
    def _sector_quads(self) -> Dict[str, str]:
        if time.time() - self._quads_at < 60:
            return self._quads
        rot = getattr(self.e.cash, "rotation", None)
        if rot is not None and rot.hist:
            try:
                df, _ = rot.table("Weekly", 4)
                self._quads = dict(zip(df["sector"], df["quadrant"])) if not df.empty else {}
            except Exception as ex:
                self.e._err(f"Picks sector rotation: {ex}")
        if not self._sector_of and self.e.cash.members:
            for sec in reversed(SECTOR_ORDER):  # later (more specific) assignments win
                for sym in self.e.cash.members.get(sec, []):
                    self._sector_of[sym] = sec
        self._quads_at = time.time()
        return self._quads

    def market(self) -> dict:
        c = self.e.cash
        n50, vix, n500 = c.index_row("NIFTY 50") or {}, c.index_row("INDIA VIX") or {}, c.index_row("NIFTY 500") or {}
        num = lambda v: pd.to_numeric(v, errors="coerce")  # noqa: E731
        return {"nifty_chg": num(n50.get("percentChange")), "nifty": num(n50.get("last")), "vix": num(vix.get("last")),
                "adv": num(n500.get("advances")), "dec": num(n500.get("declines"))}

    # ------------------------------------------------------------ scoring
    def _score_side(self, d: int, ctx: dict) -> (float, dict):
        st = self.e.settings
        chg, oi_chg, oi45 = ctx["chg"], ctx["oi_chg"], ctx["oi45"]
        price_dir = 1 if (chg or 0) > 0 else -1 if (chg or 0) < 0 else 0
        oi_up = oi_chg is not None and oi_chg > 0
        if oi_up and price_dir == d:
            build = 0.7 * _clip(oi_chg / st["oi_pct"], 0, 1) + 0.3 * _clip((oi45 or 0) / 1.0, 0, 1)
        elif oi_chg is not None and oi_chg < 0 and price_dir == d:
            build = 0.35
        else:
            build = 0.0
        m = ctx["macd"]
        fresh = m.get("cross") == ("BULL" if d == 1 else "BEAR")
        macd = 1.0 if fresh else 0.4 if m.get("trend") == ("BULL" if d == 1 else "BEAR") else 0.0
        vw = ctx["vwap_pct"]
        vwap = 0.5 if vw is None else (0.5 + 0.5 * _clip(d * vw / 0.5, 0, 1) if d * vw > 0 else 0.0)
        rvol = 0.5 if ctx["rvol"] is None else _clip((ctx["rvol"] - 0.8) / 0.7, 0, 1)
        dp = ctx["disp"]
        disp = _clip(d * dp / 0.75, 0, 1) if dp is not None else _clip(d * (chg or 0) / st["price_pct"], 0, 1)
        trend = 0.5 if ctx["mom"] is None else _clip(d * ctx["mom"] / 50, 0, 1)
        sector = QUAD_SCORE[d].get(ctx["quad"], 0.5)
        nc, vix = ctx["mkt"]["nifty_chg"], ctx["mkt"]["vix"]
        market = 0.5 if pd.isna(nc) else (1.0 if d * nc > 0.3 else 0.5 if abs(nc) <= 0.3 else 0.0)
        if not pd.isna(vix) and vix > 20:
            market *= 0.5
        lvl = float(st.get("rsi_level", 60))
        r = m.get("rsi")
        rsi = 0.5 if r is None else _clip(d * (r - 50) / (lvl - 50), 0, 1)
        rsi_ok = r is not None and (r >= lvl if d == 1 else r <= 100 - lvl)
        sp = ctx["sma_pct"]
        sma = 0.5 if sp is None else (0.6 + 0.4 * _clip(d * sp / 2, 0, 1) if d * sp > 0 else 0.0)
        sma_ok = sp is not None and d * sp > 0
        parts = {"buildup": build, "macd": macd, "rsi": rsi, "sma": sma, "vwap": vwap, "rvol": rvol, "disp": disp, "trend": trend,
                 "sector": sector, "market": market}
        score = sum(WEIGHTS[k] * v for k, v in parts.items())
        return score, {**parts, "fresh": fresh, "rsi_ok": rsi_ok, "sma_ok": sma_ok}

    def _levels(self, d: int, ltp: float, bars: List[list], atr: Optional[float], q: dict, f: dict):
        if not atr or not bars:
            return None, None, None
        recent = bars[-6:]
        swing = min(b[3] for b in recent) if d == 1 else max(b[2] for b in recent)
        dist = d * (ltp - swing) + 0.1 * atr
        dist = min(max(dist, 0.75 * atr), 2.5 * atr)
        stop = ltp - d * dist
        cands = [q.get("high") if d == 1 else q.get("low"), f.get("ph" if d == 1 else "pl"),
                 f.get("high20" if d == 1 else "low20"), f.get("hi52" if d == 1 else "lo52")]
        ahead = [c for c in cands if c and d * (c - ltp) >= atr]
        target = (min(ahead) if d == 1 else max(ahead)) if ahead else ltp + d * 3 * atr
        return stop, target, abs(target - ltp) / dist

    def compute(self) -> List[dict]:
        e = self.e
        now = pd.Timestamp.now(tz=TZ)
        within = int(e.settings["cross_within"])
        quads = self._sector_quads()
        mkt = self.market()
        cash_rows = {r["symbol"]: r for r in e.cash.rows(list(e.stocks))} if e.cash.symbols else {}
        frac = e.cash._session_fraction(now) if now.weekday() < 5 else 1.0
        in_window = now.weekday() < 5 and now.time() >= datetime.strptime("09:30", "%H:%M").time() \
            and now.time() <= datetime.strptime("14:45", "%H:%M").time()
        out = []
        with e.lock:
            items = list(e.stocks.values())
        for s in items:
            if not s.ltp or not s.prev_close:
                continue
            chg = (s.ltp / s.prev_close - 1) * 100
            oi_now, oi_chg = s.oi_change()
            n = s.completed_count(now)
            bars = s.bars[:n]
            m = s.macd_state(now, within, e.settings.get("macd_rule", "today0")) if s.bars_ready else {}
            idx = n - 1
            if m.get("cross_time") is not None:
                hit = [i for i, b in enumerate(bars) if b[0] == m["cross_time"]]
                idx = hit[0] if hit else idx
            cr = cash_rows.get(s.name) or {}
            q = e.cash.quotes.get(s.name) or {}
            f = e.cash.feat.get(s.name) or {}
            sec = self._sector_of.get(s.name)
            sma20 = e.sma20d(s.name, s.ltp)
            opn, rng = q.get("open"), f.get("rng20")
            from_open = (s.ltp / opn - 1) * 100 if opn else None
            disp = from_open / rng if from_open is not None and rng else None
            lv = []
            hi, lo = max(q.get("high") or s.ltp, s.ltp), min(q.get("low") or s.ltp, s.ltp)
            if f.get("ph"):
                lv.append("above PDH" if s.ltp > f["ph"] else "swept PDH" if hi > f["ph"] else "")
            if f.get("pl"):
                lv.append("below PDL" if s.ltp < f["pl"] else "swept PDL" if lo < f["pl"] else "")
            levels = ", ".join(x for x in lv if x)
            ctx = {"sma_pct": (s.ltp / sma20 - 1) * 100 if sma20 else None, "sma20": sma20, "chg": chg, "oi_chg": oi_chg, "oi45": s.oi_change_since(45), "macd": m,
                   "vwap_pct": cr.get("vwap_pct"), "rvol": _slot_rvol(bars, idx) if idx >= 0 and bars else None,
                   "mom": cr.get("score"), "quad": quads.get(sec), "mkt": mkt, "disp": disp}
            (sl, pl), (ss, ps) = self._score_side(1, ctx), self._score_side(-1, ctx)
            d, score, parts = (1, sl, pl) if sl >= ss else (-1, ss, ps)
            atr = _atr(bars)
            stop, target, rr = self._levels(d, s.ltp, bars, atr, q, f)
            lot = s.u.lot
            risk_lot = abs(s.ltp - stop) * lot if stop else None
            target2r = s.ltp + 2 * (s.ltp - stop) if stop else None

            if oi_chg is None:
                build = "—"
            elif chg >= 0:
                build = "Long build-up" if oi_chg > 0 else "Short covering"
            else:
                build = "Short build-up" if oi_chg > 0 else "Long unwinding"

            avoid = []
            if s.name in self.ban:
                avoid.append("F&O ban")
            if s.name in self.events:
                avoid.append(self.events[s.name])
            if abs(chg) > 20:
                avoid.append("split/bonus?")
            turnover = s.fut_volume * (s.fut_ltp or s.ltp) / 1e7 / max(frac, 0.05) if s.fut_volume else None
            if turnover is not None and turnover < MIN_TURNOVER_CR:
                avoid.append(f"thin futures (₹{turnover:.0f} cr pace)")
            if rr is not None and rr < MIN_RR:
                avoid.append(f"R:R {rr:.1f}")
            if not bars or len(bars) < 35:
                avoid.append("not enough candles")

            strong_build = build == ("Long build-up" if d == 1 else "Short build-up")
            use_rsi, use_sma = e.settings.get("use_rsi", True), e.settings.get("use_sma", True)
            gates = (not use_rsi or parts["rsi_ok"]) and (not use_sma or parts["sma_ok"])
            if avoid:
                status = "Avoid"
            elif score >= READY and parts["fresh"] and strong_build and gates:
                status = "Ready" if in_window else "Watch"
            elif score >= WATCH:
                status = "Watch"
            else:
                status = ""

            why = []
            if oi_chg is not None:
                why.append(f"{build} {oi_chg:+.1f}% OI")
            if ctx["oi45"] is not None and abs(ctx["oi45"]) >= 0.3:
                why.append(f"OI {ctx['oi45']:+.1f}% in 45m")
            if parts["fresh"]:
                why.append(f"{cross_phrase(e.settings.get('macd_rule', 'today0'), d == 1)} {m.get('cross_ago')} bar(s) ago")
            if m.get("rsi") is not None:
                why.append(f"RSI {m['rsi']:.0f}")
            if ctx["sma_pct"] is not None:
                why.append(f"{'above' if ctx['sma_pct'] > 0 else 'below'} SMA 20D {ctx['sma_pct']:+.1f}%")
            if disp is not None and abs(disp) >= 0.3:
                why.append(f"displacement {disp:+.1f}x range ({from_open:+.1f}% from open)")
            if levels:
                why.append(levels)
            if ctx["vwap_pct"] is not None:
                why.append(f"{'above' if ctx['vwap_pct'] > 0 else 'below'} VWAP {ctx['vwap_pct']:+.2f}%")
            if ctx["rvol"] is not None:
                why.append(f"RVOL {ctx['rvol']:.1f}x")
            if ctx["quad"]:
                why.append(f"sector {ctx['quad']}")
            if status == "Watch" and parts["fresh"] and strong_build and score >= READY and not gates:
                miss = [x for x, ok in ((f"RSI past {e.settings.get('rsi_level', 60):g}", parts["rsi_ok"] or not use_rsi),
                                        ("right side of SMA 20D", parts["sma_ok"] or not use_sma)) if not ok]
                why.append("Ready needs " + " and ".join(miss))
            if status in ("Ready", "Watch") and not in_window and parts["fresh"] and strong_build \
                    and score >= READY and gates:
                why.append("outside 09:30-14:45 entry window")
            out.append({
                "symbol": s.name, "side": "LONG" if d == 1 else "SHORT", "status": status, "score": round(score, 1),
                "ltp": s.ltp, "chg_pct": chg, "fut_ltp": s.fut_ltp, "oi_chg_pct": oi_chg, "oi45": ctx["oi45"],
                "buildup": build, "macd": m.get("cross") if parts["fresh"] else (m.get("trend") or "").lower(),
                "rsi": m.get("rsi"), "sma20": ctx["sma20"], "sma_pct": ctx["sma_pct"],
                "vwap_pct": ctx["vwap_pct"], "rvol": ctx["rvol"], "mom": ctx["mom"],
                "sector": (sec or "").replace("NIFTY ", "").replace(" INDEX", ""), "quad": ctx["quad"] or "",
                "from_open": from_open, "disp": disp, "rng20": rng, "levels": levels,
                "atr": atr, "stop": stop, "target": target, "target2r": target2r, "rr": rr, "macd_line": m.get("macd"), "lot": lot, "risk_lot": risk_lot,
                "turnover_cr": turnover, "avoid": ", ".join(avoid), "why": "; ".join(why),
                **{f"p_{k}": WEIGHTS[k] * parts[k] for k in WEIGHTS},
            })
        out.sort(key=lambda r: ({"Ready": 0, "Watch": 1, "": 2, "Avoid": 3}[r["status"]], -r["score"]))
        return out

    # ------------------------------------------------------------ alerts
    @staticmethod
    def _alert(t: dict) -> dict:
        return {"id": f"{t['symbol']}|{t['side']}", "key": f"{t['symbol']}|{t['side']}|{t['status']}",
                "time": t["time"], "symbol": t["symbol"], "side": t["side"],
                "score": t["score"], "entry": t["entry"], "stop": t["stop"], "target": t["target"], "rr": t["rr"]}

    # ------------------------------------------------------------ exits (buy / sell zone)
    def _exit_check(self, t: dict, px: float, d: int, mline: Optional[float], now: pd.Timestamp):
        """Exit rules for a zone stock (see the module doc). Sets exit / exit_px / exit_time once."""
        t.setdefault("trail", t["stop"])
        t.setdefault("exit", "")
        if t["exit"]:
            return
        risk = abs(t["entry"] - t["stop"]) or None
        gain = d * (px - t["entry"])
        if risk:
            if gain >= 2 * risk:
                t["trail"] = t["entry"] + d * risk if d * (t["entry"] + d * risk - t["trail"]) > 0 else t["trail"]
            elif gain >= risk and d * (t["entry"] - t["trail"]) > 0:
                t["trail"] = t["entry"]
        t["pnl"] = gain / t["entry"] * 100
        reason = ""
        if d * (px - t["trail"]) <= 0:
            reason = "stop" if t["trail"] == t["stop"] else ("breakeven stop" if t["trail"] == t["entry"] else "trailing stop")
        elif d * (px - t["target"]) >= 0:
            reason = "target"
        elif mline is not None and d * mline < 0 and now - pd.Timestamp(t["time"]) >= timedelta(minutes=15):
            reason = "MACD reversed"
        elif now.time() >= datetime.strptime("15:15", "%H:%M").time() or \
                pd.Timestamp(t["time"]).date() < now.date():
            reason = "15:15 time exit"
        if reason:
            t["exit"], t["exit_px"], t["exit_time"] = reason, px, now.isoformat()
            if t["status"] == "Ready":
                self.exits.append({"id": f"{t['symbol']}|{t['side']}|exit", "symbol": t["symbol"], "side": t["side"],
                                   "reason": reason, "px": px, "pnl": t["pnl"]})

    # ------------------------------------------------------------ track record
    def _track_update(self, rows: List[dict]):
        now = pd.Timestamp.now(tz=TZ)
        price = {r["symbol"]: r["ltp"] for r in rows}
        macd_line = {r["symbol"]: r.get("macd_line") for r in rows}
        for r in rows:
            if r["status"] not in ("Ready", "Watch") or r["stop"] is None:
                continue
            key = f"{r['symbol']}|{r['side']}|{r['status']}"
            if key not in self.track:
                self.track[key] = {"time": now.isoformat(), "symbol": r["symbol"], "side": r["side"],
                                   "status": r["status"], "score": r["score"], "entry": r["ltp"], "stop": r["stop"],
                                   "target": r["target"], "rr": r["rr"], "lot": r["lot"], "mfe": 0.0, "mae": 0.0,
                                   "hit": "", "hit_time": "", "move_1h": None, "move_close": None, "last": r["ltp"],
                                   "why": r["why"], "trail": r["stop"], "exit": "", "exit_px": None, "exit_time": "",
                                   "pnl": 0.0}
                if r["status"] == "Ready":
                    self.alerts.append({**self._alert(self.track[key]), "why": r["why"]})
        for t in self.track.values():
            px = price.get(t["symbol"])
            if not px:
                continue
            d = 1 if t["side"] == "LONG" else -1
            mv = d * (px / t["entry"] - 1) * 100
            t["last"] = px
            t["mfe"], t["mae"] = max(t["mfe"], mv), min(t["mae"], mv)
            if not t["hit"]:
                if d * (px - t["target"]) >= 0:
                    t["hit"], t["hit_time"] = "target", now.isoformat()
                elif d * (px - t["stop"]) <= 0:
                    t["hit"], t["hit_time"] = "stop", now.isoformat()
            if t["move_1h"] is None and now - pd.Timestamp(t["time"]) >= timedelta(hours=1):
                t["move_1h"] = mv
            if now.time() >= datetime.strptime("15:25", "%H:%M").time():
                t["move_close"] = mv
            self._exit_check(t, px, d, macd_line.get(t["symbol"]), now)
        if time.time() - self._last_save > 60 and self.track:
            with open(self._track_path, "w") as f:
                json.dump(self.track, f)
            self._last_save = time.time()

    @staticmethod
    def history(demo: bool = False) -> pd.DataFrame:
        """All logged picks across days (this copy's data folder)."""
        pat = "picks_demo_*.json" if demo else "picks_2*.json"
        recs = []
        for p in sorted(glob.glob(os.path.join(CFG.data_dir, pat))):
            day = os.path.basename(p)[-15:-5]
            try:
                with open(p) as f:
                    for t in json.load(f).values():
                        recs.append({"date": day, **t})
            except (OSError, ValueError):
                continue
        return pd.DataFrame(recs)

    # ------------------------------------------------------------ loop hook
    def update(self):
        if not self.e.stocks:
            return
        rows = self.compute()
        self.rows = rows
        self.updated = pd.Timestamp.now(tz=TZ)
        if self.e.status in ("live", "demo"):
            self._track_update(rows)
