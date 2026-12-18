"""
Live engine: keeps every F&O stock's price, futures OI and 15-minute candles up to date,
and evaluates the signal rules every few seconds.

MACD rule (setting "macd_rule", SIGNAL_MACD_RULE in .env):
    "today0" (default)   the MACD line (12 EMA - 26 EMA) or the signal line (its 9 EMA) crossed 0 today (or within
                         the last N candles, whichever is longer) and both are still on that side:
                         above = bull (BUY), below = bear (SELL)
    the rules below need the cross within the last N candles (SIGNAL_CROSS_WITHIN):
    "macd0"              the MACD line crossed 0
    "signal0"            the signal line (9-period EMA of the MACD line) crossed 0
    "cross"              the MACD line crossed its signal line
BUY  = day change >= +price_pct  AND  MACD bull cross (15m)  AND  futures OI change >= +oi_pct
       AND  RSI(14, 15m) >= rsi_level (60)  AND  LTP above the daily SMA 20
SELL = day change <= -price_pct  AND  MACD bear cross (15m)  AND  futures OI change >= +oi_pct
       AND  RSI(14, 15m) <= 100 - rsi_level (40)  AND  LTP below the daily SMA 20
(Rising OI with falling price is a short build-up, so both sides need OI to rise.)
The RSI and SMA 20 conditions can each be switched off in the sidebar settings.
"""
import csv
import json
import logging
import os
import random
import threading
import time
from collections import deque
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

import pandas as pd

from .config import CFG
from .charts import rsi
from .indicators import last_cross, macd, rule_col, zero_cross_today
from .cash import CashMarket
from .universe import Underlying, load_eq_tokens, load_universe

log = logging.getLogger("engine")
TZ = "Asia/Kolkata"
BAR = timedelta(minutes=15)

# Feed watchdog (live modes): broker sessions can go quiet while still saying "connected"
STALL_SECS = 120          # no tick for this long during market hours = stalled feed
RECONNECT_GAP = 180       # wait at least this long between reconnect attempts
MAX_RECONNECTS = 3        # then restart the whole app (Docker restarts it: restart: unless-stopped)
FRESH_START = (9, 0)      # weekdays: an app running since an earlier day restarts at 09:00 IST
IN_DOCKER = os.path.exists("/.dockerenv")
RETRY_FILE = os.path.join(CFG.data_dir, "startup_retry.json")  # failed startups today, kept across restarts
RETRY_MAX_WAIT = 15 * 60  # a failed startup retries after 1, 2, 4, 8 then every 15 minutes


def startup_failures(today: date) -> int:
    """Failed startups so far today (the count survives the restarts between tries)."""
    try:
        with open(RETRY_FILE) as f:
            d = json.load(f)
        return int(d.get("count", 0)) if d.get("date") == today.isoformat() else 0
    except (OSError, ValueError):
        return 0


def retry_wait(failures: int) -> int:
    """Seconds before retrying after the n-th failed startup today: 1, 2, 4, 8, then 15 minutes."""
    return min(60 * 2 ** max(failures - 1, 0), RETRY_MAX_WAIT)


def market_open(t: pd.Timestamp) -> bool:
    """NSE cash/F&O session: Mon-Fri 09:15-15:30 IST (exchange holidays are not known here)."""
    m = t.hour * 60 + t.minute
    return t.weekday() < 5 and 9 * 60 + 15 <= m < 15 * 60 + 30


def now_ist() -> pd.Timestamp:
    return pd.Timestamp.now(tz=TZ)


def bucket_start(ts: pd.Timestamp) -> pd.Timestamp:
    """Start of the 15m NSE candle (09:15, 09:30, ... 15:15) containing ts."""
    base = ts.normalize() + timedelta(hours=9, minutes=15)
    last = ts.normalize() + timedelta(hours=15, minutes=15)
    if ts < base:
        return base
    k = int((ts - base).total_seconds() // 900)
    return min(base + k * BAR, last)


class StockState:
    def __init__(self, u: Underlying):
        self.u = u
        self.name = u.name
        self.ltp: Optional[float] = None
        self.prev_close: Optional[float] = None
        self.day_volume = 0
        self._cum_vol: Optional[int] = None
        self.fut_ltp: Optional[float] = None
        self.fut_volume = 0                  # front-month futures volume today (shares)
        self.oi_hist: deque = deque(maxlen=480)  # (time, total OI) sampled once a minute
        self.oi: Dict[str, Optional[int]] = {f.token: None for f in u.futures}
        self.prev_oi: Dict[str, Optional[int]] = {f.token: None for f in u.futures}
        self.fut_px: Dict[str, Optional[float]] = {f.token: None for f in u.futures}  # LTP of every expiry
        self.bars: List[list] = []           # [start, open, high, low, close, volume]
        self.bars_ready = False
        self.candle_src = ""
        self.last_update: Optional[pd.Timestamp] = None
        self._macd_cache: Tuple = (None, None)

    # ---- live updates
    def on_price(self, ltp: float, ts: pd.Timestamp, cum_vol: Optional[int]):
        self.ltp = ltp
        self.last_update = ts
        dv = 0
        if cum_vol is not None:
            if self._cum_vol is not None and cum_vol >= self._cum_vol:
                dv = cum_vol - self._cum_vol
            self._cum_vol = cum_vol
            self.day_volume = cum_vol
        if not self.bars_ready:
            return
        b = bucket_start(ts)
        if self.bars and self.bars[-1][0] == b:
            bar = self.bars[-1]
            bar[2] = max(bar[2], ltp)
            bar[3] = min(bar[3], ltp)
            bar[4] = ltp
            bar[5] += dv
        elif not self.bars or b > self.bars[-1][0]:
            self.bars.append([b, ltp, ltp, ltp, ltp, dv])
            del self.bars[:-600]

    # ---- derived values
    def frame(self) -> pd.DataFrame:
        if not self.bars:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        df = pd.DataFrame(list(self.bars), columns=["time", "open", "high", "low", "close", "volume"])
        return df.set_index("time")

    def completed_count(self, now: pd.Timestamp) -> int:
        n = len(self.bars)
        while n and self.bars[n - 1][0] + BAR > now:
            n -= 1
        return n

    def macd_state(self, now: pd.Timestamp, within: int, rule: str = "today0") -> dict:
        """cross = the rule's zero cross (see MACD_RULES); trend = that column above/below 0 now."""
        n = self.completed_count(now)
        key = (n, within, rule, self.bars[n - 1][4] if n else None)
        if self._macd_cache[0] == key:
            return self._macd_cache[1]
        res = {"cross": None, "cross_time": None, "cross_ago": None, "macd": None, "signal": None, "trend": None,
               "rsi": None}
        if n >= 35:
            closes = pd.Series([b[4] for b in self.bars[:n]], index=[b[0] for b in self.bars[:n]])
            m = macd(closes)
            if rule == "today0":
                side, t, ago = zero_cross_today(m, within)
                mv, sv = m["macd"].iloc[-1], m["signal"].iloc[-1]
                trend = "BULL" if mv > 0 and sv > 0 else "BEAR" if mv < 0 and sv < 0 else None
            else:
                col = rule_col(rule)
                side, t, ago = last_cross(m, within, col)
                trend = "BULL" if m[col].iloc[-1] > 0 else "BEAR"
            res.update(cross=side, cross_time=t, cross_ago=ago, macd=float(m["macd"].iloc[-1]),
                       signal=float(m["signal"].iloc[-1]), trend=trend)
            r = rsi(closes).iloc[-1]
            res["rsi"] = None if pd.isna(r) else float(r)
        self._macd_cache = (key, res)
        return res

    def oi_change(self) -> Tuple[Optional[int], Optional[float]]:
        pairs = [(self.oi[t], self.prev_oi[t]) for t in self.oi
                 if self.oi[t] is not None and self.prev_oi[t]]
        if not pairs:
            total = sum(v for v in self.oi.values() if v) or None
            return total, None
        now_oi, prev = sum(p[0] for p in pairs), sum(p[1] for p in pairs)
        return now_oi, (now_oi - prev) / prev * 100

    def oi_change_since(self, minutes: int) -> Optional[float]:
        """% change of total futures OI over the last `minutes` (intraday, fresh positions)."""
        if len(self.oi_hist) < 2:
            return None
        t_now, oi_now = self.oi_hist[-1]
        past = [(t, v) for t, v in self.oi_hist if t <= t_now - timedelta(minutes=minutes)]
        if not past or not past[-1][1]:
            return None
        return (oi_now - past[-1][1]) / past[-1][1] * 100


class Engine:
    def __init__(self):
        self.mode = CFG.data_source
        self.status = "starting"
        self.progress = {"step": "", "done": 0, "total": 0}
        self.ws_status = "not started"
        self.prev_oi_source = ""
        self.errors: deque = deque(maxlen=50)
        self.ticks = 0
        self.last_tick: Optional[pd.Timestamp] = None
        self.started_on = now_ist().date()
        self._last_rx: Optional[float] = None   # wall-clock time the last tick arrived
        self._ws_gen = 0                        # status callbacks from a replaced socket are ignored
        self._last_fix = time.time()
        self._fails = 0                         # reconnects in a row that brought no ticks back
        self.feed_reconnects = 0
        self.watchdog = {"state": "off", "note": "", "last": ""}
        self.stocks: Dict[str, StockState] = {}
        self._tokens: Dict[Tuple[int, str], Tuple[StockState, str]] = {}
        self.rows: List[dict] = []
        self.events: List[dict] = []
        self._event_keys = set()
        self.settings = {"price_pct": CFG.price_pct, "oi_pct": CFG.oi_pct, "cross_within": CFG.cross_within,
                         "use_rsi": True, "rsi_level": 60.0, "use_sma": True, "macd_rule": CFG.macd_rule}
        self._sma_base: Dict[str, tuple] = {}  # symbol -> (date, last 19 completed daily closes)
        self.lock = threading.RLock()
        self.cash = CashMarket(self)
        from .smart import Smart
        self.smart = Smart(self)  # momentum leaders + opening-range breakout (live/smart.py)
        from .scan import Scanner
        self.scanner = Scanner(self)  # RSI 60 / MACD signal-zero scanner (live/scan.py)
        self._load_events()

    # ------------------------------------------------------------------ lifecycle
    def start(self):
        threading.Thread(target=self._seed, daemon=True, name="seed").start()
        threading.Thread(target=self._eval_loop, daemon=True, name="eval").start()
        self.smart.start()
        if self.mode != "demo":
            threading.Thread(target=self._watchdog, daemon=True, name="watchdog").start()

    def _err(self, msg: str):
        log.warning(msg)
        self.errors.appendleft(f"{now_ist():%H:%M:%S}  {msg}")

    def _step(self, step: str, total: int = 0):
        self.progress = {"step": step, "done": 0, "total": total}
        self.status = step

    def _seed(self):
        try:
            if self.mode == "demo":
                self._seed_demo()
            else:
                self._seed_live()
            self.status = "live" if self.mode != "demo" else "demo"
            self.progress = {"step": "", "done": 0, "total": 0}
            if os.path.exists(RETRY_FILE):
                os.remove(RETRY_FILE)
        except Exception as e:
            self.status = "error"
            self._failed_at = time.time()
            self._fail_count = startup_failures(now_ist().date()) + 1
            try:
                with open(RETRY_FILE, "w") as f:
                    json.dump({"date": now_ist().date().isoformat(), "count": self._fail_count}, f)
            except OSError:
                pass
            self._err(f"Startup failed: {e}")

    # ------------------------------------------------------------------ live broker feed
    @property
    def source_label(self) -> str:
        return {"angel": "Angel One", "kite": "Zerodha Kite", "demo": "Demo"}.get(self.mode, self.mode)

    def _seed_live(self):
        """Same flow for Angel One and Zerodha Kite: both clients return Angel-shaped quotes and ticks."""
        if self.mode == "kite":
            from .kite import EXCH_TYPE, Kite as Client
        else:
            from .angel import EXCH_TYPE, Angel as Client

        self._step(f"Logging in to {Client.label}")
        self.client = a = Client(on_wait=self._step)
        a.login()
        self._step(f"Logged in to {Client.label}")

        self._step("Loading F&O instruments")
        for u in load_universe():
            s = StockState(u)
            self.stocks[u.name] = s
            self._tokens[(EXCH_TYPE["NSE"], u.eq_token)] = (s, "EQ")
            for f in u.futures:
                self._tokens[(EXCH_TYPE["NFO"], f.token)] = (s, f.token)
        eq_tokens = [s.u.eq_token for s in self.stocks.values()]
        fut_tokens = [f.token for s in self.stocks.values() for f in s.u.futures]

        self._step("Loading index constituents")
        try:
            self.cash.load_universe(load_eq_tokens(), extra=list(self.stocks))
        except Exception as e:
            self._err(f"Index constituents: {e}")
        self.cash.start()
        fno_eq = set(eq_tokens)
        extra = [t for t in self.cash.token_sym if t not in fno_eq]
        room = a.ws_limit - len(eq_tokens) - len(fut_tokens)
        if len(extra) > room:
            self._err(f"Live feed limit: {len(extra) - room} index stocks left without live prices")
            extra = extra[:max(room, 0)]
        all_eq = eq_tokens + extra

        self._step("Fetching snapshot quotes")
        for q in a.quotes("NSE", all_eq):
            self.cash.on_snapshot(q)
            item = self._tokens.get((1, str(q.get("symbolToken"))))
            if item:
                s = item[0]
                s.ltp, s.prev_close = float(q["ltp"]), float(q["close"])
                s.day_volume = int(q.get("tradeVolume") or 0)
        for q in a.quotes("NFO", fut_tokens):
            item = self._tokens.get((2, str(q.get("symbolToken"))))
            if item:
                s, tok = item
                s.oi[tok] = int(q.get("opnInterest") or 0)
                if q.get("ltp"):
                    s.fut_px[tok] = float(q["ltp"])
                if tok == s.u.futures[0].token:
                    s.fut_ltp = float(q["ltp"])
                    s.fut_volume = int(q.get("tradeVolume") or 0)

        self._step("Connecting live feed")
        self._stream_tokens = {"NSE": all_eq, "NFO": fut_tokens}
        self._connect_feed()

        self._load_prev_oi(a, fut_tokens)

        names = list(self.stocks)
        self._step("Quick-loading candles from Yahoo")
        try:
            self._seed_yahoo(names)
        except Exception as e:
            self._err(f"Yahoo seed: {e}")
        self.status = "live"
        # Broker history APIs are rate limited (Angel: ~1 request / 3s), so upgrade candles in the background
        self.progress = {"step": "Loading live 15m candles", "done": 0, "total": len(names)}
        todo = list(names)
        for attempt in range(3):  # stocks Angel rate-limits are retried in a later pass
            failed = []
            for name in todo:
                s = self.stocks[name]
                try:
                    rows = a.candles_15m("NSE", s.u.eq_token, CFG.history_days)
                except Exception:
                    failed.append(name)
                    continue
                bars = [[pd.Timestamp(r[0]).tz_convert(TZ), float(r[1]), float(r[2]), float(r[3]),
                         float(r[4]), int(r[5])] for r in rows]
                if bars:
                    with self.lock:
                        # keep any bar that live ticks already started after the history ends
                        live = [b for b in s.bars if b[0] > bars[-1][0]]
                        s.bars = bars + live
                        s.bars_ready = True
                        s.candle_src = a.key
                        s._macd_cache = (None, None)
                self.progress["done"] += 1
            todo = failed
            if not todo:
                break
            time.sleep(30)
        if todo:
            self._err(f"{a.label} candles unavailable for {len(todo)} stocks (they keep Yahoo candles): "
                      + ", ".join(todo[:15]) + (" ..." if len(todo) > 15 else ""))
        self.progress = {"step": "", "done": 0, "total": 0}

    def _seed_yahoo(self, names: List[str]):
        import yfinance as yf
        raw = yf.download([f"{n}.NS" for n in names], period=f"{max(CFG.history_days, 5)}d", interval="15m",
                          group_by="ticker", progress=False, threads=True, auto_adjust=False)
        for n in names:
            try:
                df = raw[f"{n}.NS"].dropna(subset=["Close"])
            except KeyError:
                continue
            if df.empty:
                continue
            df.index = df.index.tz_convert(TZ)
            bars = [[t, float(r.Open), float(r.High), float(r.Low), float(r.Close), int(r.Volume)]
                    for t, r in df.iterrows()]
            s = self.stocks[n]
            with self.lock:
                live = [b for b in s.bars if b[0] > bars[-1][0]]
                s.bars = bars + live
                s.bars_ready = True
                s.candle_src = "yahoo"

    def _load_prev_oi(self, a, fut_tokens: List[str]):
        """Previous-day futures OI: NSE's official bhavcopy (one file), the broker's API as fallback."""
        path = os.path.join(CFG.data_dir, f"prev_oi_{a.key}_{date.today().isoformat()}.json")
        cache = {}
        if os.path.exists(path):
            with open(path) as f:
                cache = json.load(f)
        if not any(v for v in cache.values()):
            self._step("Loading previous-day OI (NSE bhavcopy)")
            try:
                from .nse_data import prev_futures_oi
                d, oi = prev_futures_oi()
                for s in self.stocks.values():
                    for fut in s.u.futures:
                        if (s.name, fut.expiry) in oi:
                            cache[fut.token] = oi[(s.name, fut.expiry)]
                self.prev_oi_source = f"NSE bhavcopy {d}" if d else ""
            except Exception as e:
                self._err(f"NSE bhavcopy: {e}")
        else:
            self.prev_oi_source = "cached"
        todo = [t for t in fut_tokens if t not in cache]
        self._step(f"Loading previous-day OI ({a.label} fallback)", len(fut_tokens))
        self.progress["done"] = len(fut_tokens) - len(todo)
        for i, tok in enumerate(todo):
            try:
                cache[tok] = a.prev_day_oi(tok)
            except Exception as e:
                self._err(f"OI history {tok}: {e}")
                cache[tok] = None
            self.progress["done"] += 1
            if i % 25 == 0 or i == len(todo) - 1:
                with open(path, "w") as f:
                    json.dump(cache, f)
        with open(path, "w") as f:
            json.dump(cache, f)
        for tok, v in cache.items():
            item = self._tokens.get((2, tok))
            if item:
                item[0].prev_oi[tok] = v

    def _connect_feed(self):
        self._ws_gen += 1
        gen = self._ws_gen
        self.ws = self.client.stream(self._stream_tokens, self._on_tick,
                                     lambda st: self._on_ws(st) if gen == self._ws_gen else None)

    # ------------------------------------------------------------------ feed watchdog
    def _watchdog(self):
        """Every 20 s: fresh start once a day, and log in again + reconnect when ticks stop in market hours."""
        while True:
            time.sleep(20)
            try:
                self._watch_once(now_ist())
            except Exception as e:
                self._err(f"Watchdog: {e}")

    def restart_later(self, why: str, delay: float = 1.5):
        """Restart from the UI: exit shortly after the click has been answered; Docker starts the app again."""
        threading.Timer(delay, self._restart_app, args=(why,)).start()

    def _restart_app(self, why: str):
        self._err(f"Restarting the app ({why})")
        log.warning("watchdog exit: %s", why)
        os._exit(3)  # Docker brings the container back with a fresh login and today's data

    def _watch_once(self, now: pd.Timestamp):
        if self.status == "error" and IN_DOCKER and hasattr(self, "_failed_at"):
            # startup failed (e.g. no network at 09:00): restart and try again, waiting longer after each failure
            wait = retry_wait(self._fail_count)
            left = wait - (time.time() - self._failed_at)
            if left <= 0:
                return self._restart_app(f"startup failed {self._fail_count}x today, trying again")
            self.watchdog["state"] = f"startup failed, retrying in {int(left // 60)}m {int(left % 60)}s"
            return
        if self.status != "live" or not hasattr(self, "_stream_tokens"):
            self.watchdog["state"] = "waiting for startup"
            return
        if (IN_DOCKER and self.started_on < now.date() and now.weekday() < 5
                and (now.hour, now.minute) >= FRESH_START):
            return self._restart_app(f"running since {self.started_on:%d %b}, fresh start for today")
        if not market_open(now):
            self.watchdog["state"] = "idle (market closed)"
            return
        if self.last_tick is None or self.last_tick.date() != now.date():
            # nothing traded today yet: a holiday, or the open is still settling. Not a stalled feed.
            self.watchdog["state"] = "no trades seen today yet"
            return
        quiet = time.time() - max(self._last_rx or 0, self._last_fix)
        if (self._last_rx or 0) > self._last_fix:
            self._fails = 0  # ticks came back after the last reconnect
        if quiet < STALL_SECS:
            self.watchdog["state"] = "watching" if self._fails == 0 else "reconnected, waiting for ticks"
            return
        if time.time() - self._last_fix < RECONNECT_GAP:
            self.watchdog["state"] = f"no ticks for {quiet:.0f}s, waiting after reconnect"
            return
        if self._fails >= MAX_RECONNECTS:
            if IN_DOCKER:
                return self._restart_app(f"no ticks after {self._fails} reconnects")
            self.watchdog["state"] = f"no ticks after {self._fails} reconnects: restart the app"
            return
        self._reconnect(f"no ticks for {quiet:.0f}s")

    def _reconnect(self, why: str):
        self._fails += 1
        self._last_fix = time.time()
        self.watchdog["state"] = f"reconnecting ({why})"
        self._err(f"Watchdog: {why}, logging in again and reconnecting the feed (try {self._fails})")
        if self.mode == "kite":  # KiteTicker's reactor cannot be restarted in-process
            if IN_DOCKER:
                return self._restart_app(why)
            return
        old = getattr(self, "ws", None)
        self._ws_gen += 1  # silence the old socket's close/error callbacks
        try:
            if old is not None:
                old.close_connection()
        except Exception as e:
            log.warning("closing old feed: %s", e)
        self.client.login()
        self._connect_feed()
        self.feed_reconnects += 1
        self.watchdog["last"] = f"{now_ist():%H:%M:%S} {why}"

    def _on_ws(self, status: str):
        self.ws_status = status
        if status.startswith("error"):
            self._err(f"Feed {status}")

    def _on_tick(self, m: dict):
        ts = pd.Timestamp(m.get("exchange_timestamp", time.time() * 1000), unit="ms", tz="UTC").tz_convert(TZ)
        self.ticks += 1
        self.last_tick = ts
        self._last_rx = time.time()
        token = str(m.get("token"))
        if m.get("exchange_type") == 1:
            self.cash.on_tick(token, m, ts)
        item = self._tokens.get((m.get("exchange_type"), token))
        if not item:
            return
        s, kind = item
        ltp = m.get("last_traded_price", 0) / 100
        with self.lock:
            if kind == "EQ":
                if m.get("closed_price"):
                    s.prev_close = m["closed_price"] / 100
                if ltp:
                    s.on_price(ltp, ts, m.get("volume_trade_for_the_day"))
            else:
                if m.get("open_interest") is not None:
                    s.oi[kind] = int(m["open_interest"])
                if ltp:
                    s.fut_px[kind] = ltp
                if kind == s.u.futures[0].token and ltp:
                    s.fut_ltp = ltp
                    if m.get("volume_trade_for_the_day") is not None:
                        s.fut_volume = int(m["volume_trade_for_the_day"])

    # ------------------------------------------------------------------ demo
    def _seed_demo(self):
        import yfinance as yf

        self._step("DEMO: loading instruments")
        wanted = ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "AXISBANK", "KOTAKBANK", "LT",
                  "ITC", "BHARTIARTL", "TATAMOTORS", "TATASTEEL", "MARUTI", "SUNPHARMA", "BAJFINANCE", "HCLTECH",
                  "WIPRO", "ADANIENT", "ONGC", "NTPC", "POWERGRID", "COALINDIA", "JSWSTEEL", "HINDALCO", "DLF",
                  "M&M", "TITAN", "ASIANPAINT", "ULTRACEMCO"]
        uni = {u.name: u for u in load_universe()}
        names = [n for n in wanted if n in uni]
        for n in names:
            self.stocks[n] = StockState(uni[n])
        self._step("DEMO: loading Yahoo 15m candles", len(names))
        raw = yf.download([f"{n}.NS" for n in names], period="10d", interval="15m",
                          group_by="ticker", progress=False, threads=True, auto_adjust=False)
        rnd = random.Random(42)
        for n in names:
            s = self.stocks[n]
            try:
                df = raw[f"{n}.NS"].dropna(subset=["Close"])
            except KeyError:
                continue
            df.index = df.index.tz_convert(TZ)
            s.bars = [[t, float(r.Open), float(r.High), float(r.Low), float(r.Close), int(r.Volume)]
                      for t, r in df.iterrows()]
            s.bars_ready = True
            if s.bars:
                last_day = s.bars[-1][0].date()
                prev = [b for b in s.bars if b[0].date() < last_day]
                s.ltp = s.bars[-1][4]
                s.prev_close = prev[-1][4] if prev else s.bars[0][1]
                s.day_volume = sum(b[5] for b in s.bars if b[0].date() == last_day)
                s.last_update = s.bars[-1][0]
            for f in s.u.futures:
                base = rnd.randint(2_000_000, 20_000_000)
                s.prev_oi[f.token] = base
                s.oi[f.token] = int(base * (1 + rnd.uniform(-0.06, 0.12)))
            self.progress["done"] += 1
        self.ws_status = "none (demo)"
        try:
            self.cash.load_universe(load_eq_tokens(), extra=list(self.stocks))
        except Exception as e:
            self._err(f"Index constituents: {e}")
        self.cash.start()

        def demo_cash():
            while not self.cash.daily:
                time.sleep(2)
            self.cash.demo_quotes()
        threading.Thread(target=demo_cash, daemon=True).start()

    def _demo_drift(self):
        for s in self.stocks.values():
            for t, v in s.oi.items():
                if v:
                    s.oi[t] = int(v * (1 + random.uniform(-0.002, 0.0025)))

    # ------------------------------------------------------------------ evaluation
    def _sample_oi(self):
        now = now_ist()
        for s in self.stocks.values():
            tot = sum(v for v in s.oi.values() if v)
            if tot and (not s.oi_hist or now - s.oi_hist[-1][0] >= timedelta(seconds=60)):
                s.oi_hist.append((now, tot))

    def _eval_loop(self):
        from .picks import Picks
        self.picks = Picks(self)
        while True:
            try:
                if self.mode == "demo" and self.status == "demo":
                    self._demo_drift()
                self._sample_oi()
                self.rows = self.compute_rows()
                self._record_events()
                self.picks.update()
            except Exception as e:
                self._err(f"Eval: {e}")
            time.sleep(3)

    def sma20d(self, sym: str, ltp: Optional[float]) -> Optional[float]:
        """Daily SMA 20 with today's LTP as the 20th close (same as the charts)."""
        today = now_ist().date()
        hit = self._sma_base.get(sym)
        if not hit or hit[0] != today:
            df = self.cash.daily.get(sym)
            base = None
            if df is not None and len(df):
                c = df.rename(columns=str.lower)["close"]
                c = c[[pd.Timestamp(x).date() < today for x in c.index]].dropna()
                base = list(c.iloc[-19:]) if len(c) >= 19 else None
            hit = self._sma_base[sym] = (today, base)
        if not hit[1] or not ltp:
            return None
        return (sum(hit[1]) + ltp) / 20

    def compute_rows(self) -> List[dict]:
        st = dict(self.settings)
        now = now_ist()
        rows = []
        lvl = float(st.get("rsi_level", 60))
        use_rsi, use_sma = bool(st.get("use_rsi", True)), bool(st.get("use_sma", True))
        need = 3 + use_rsi + use_sma
        with self.lock:
            for s in self.stocks.values():
                chg = ((s.ltp - s.prev_close) / s.prev_close * 100) if s.ltp and s.prev_close else None
                oi_now, oi_chg = s.oi_change()
                m = s.macd_state(now, int(st["cross_within"]), st.get("macd_rule", "today0")) if s.bars_ready else {}
                # A >20% day move in an F&O stock means a split/bonus/demerger, not a real move:
                # previous close and previous OI are unadjusted, so keep it out of signals.
                corp = chg is not None and abs(chg) > 20
                p_up = chg is not None and chg >= st["price_pct"]
                p_dn = chg is not None and chg <= -st["price_pct"]
                oi_up = oi_chg is not None and oi_chg >= st["oi_pct"]
                bull, bear = m.get("cross") == "BULL", m.get("cross") == "BEAR"
                r = m.get("rsi")
                rsi_buy, rsi_sell = r is not None and r >= lvl, r is not None and r <= 100 - lvl
                sma = self.sma20d(s.name, s.ltp)
                sma_buy, sma_sell = sma is not None and s.ltp > sma, sma is not None and s.ltp < sma
                buy_score = p_up + bull + oi_up + (use_rsi and rsi_buy) + (use_sma and sma_buy)
                sell_score = p_dn + bear + oi_up + (use_rsi and rsi_sell) + (use_sma and sma_sell)
                if corp:
                    buy_score = sell_score = 0
                rows.append({
                    "symbol": s.name, "ltp": s.ltp, "chg_pct": chg, "prev_close": s.prev_close,
                    "volume": s.day_volume, "fut_ltp": s.fut_ltp, "oi": oi_now, "oi_chg_pct": oi_chg,
                    "trend": m.get("trend"), "cross": m.get("cross"), "cross_time": m.get("cross_time"),
                    "cross_ago": m.get("cross_ago"), "lot": s.u.lot,
                    "fut_symbol": s.u.futures[0].symbol if s.u.futures else "",
                    "expiry": s.u.futures[0].expiry if s.u.futures else "",
                    "price_ok_buy": p_up, "price_ok_sell": p_dn, "oi_ok": oi_up,
                    "macd_ok_buy": bull, "macd_ok_sell": bear,
                    "rsi": r, "rsi_ok_buy": rsi_buy, "rsi_ok_sell": rsi_sell,
                    "sma20d": sma, "sma_ok_buy": sma_buy, "sma_ok_sell": sma_sell,
                    "buy_score": int(buy_score), "sell_score": int(sell_score), "need": need,
                    "signal": "BUY" if buy_score == need else "SELL" if sell_score == need else "",
                    "updated": s.last_update,
                    "note": "corporate action? (split/bonus)" if corp else "",
                })
        return rows

    # ------------------------------------------------------------------ signal log
    def _events_path(self) -> str:
        prefix = "signals_demo" if self.mode == "demo" else "signals"
        return os.path.join(CFG.data_dir, f"{prefix}_{date.today().isoformat()}.csv")

    def _load_events(self):
        p = self._events_path()
        if not os.path.exists(p):
            return
        with open(p) as f:
            for r in csv.DictReader(f):
                self.events.append(r)
                self._event_keys.add((r["symbol"], r["side"], r["cross_time"]))

    def _record_events(self):
        new = []
        for r in self.rows:
            if not r["signal"]:
                continue
            key = (r["symbol"], r["signal"], str(r["cross_time"]))
            if key in self._event_keys:
                continue
            self._event_keys.add(key)
            new.append({"time": f"{now_ist():%H:%M:%S}", "symbol": r["symbol"], "side": r["signal"],
                        "ltp": f"{r['ltp']:.2f}", "chg_pct": f"{r['chg_pct']:.2f}",
                        "oi_chg_pct": f"{r['oi_chg_pct']:.2f}", "cross_time": str(r["cross_time"]),
                        "fut_symbol": r["fut_symbol"], "lot": r["lot"]})
        if not new:
            return
        p = self._events_path()
        exists = os.path.exists(p)
        with open(p, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(new[0]))
            if not exists:
                w.writeheader()
            w.writerows(new)
        self.events.extend(new)

    # ------------------------------------------------------------------ chart data
    def chart_frame(self, name: str) -> pd.DataFrame:
        with self.lock:
            s = self.stocks.get(name)
            df = s.frame() if s else pd.DataFrame()
        if len(df) >= 35:
            df = df.join(macd(df["close"]))
        return df
