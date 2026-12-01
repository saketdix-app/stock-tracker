"""Thin wrapper over Angel One SmartAPI: login, quotes, 15m candles, OI history, websocket."""
import logging
import threading
import time
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional

import logzero
import pyotp
from SmartApi import SmartConnect
from SmartApi.smartWebSocketV2 import SmartWebSocketV2

from .config import CFG

log = logging.getLogger("angel")
EXCH_TYPE = {"NSE": 1, "NFO": 2}


class RateLimiter:
    """Spaces calls out. Adaptive: slows down when Angel says 'exceeding access rate'
    and speeds back up slowly after successful calls."""

    def __init__(self, per_sec: float, slowest: float = 6.0):
        self.gap = self.fastest = 1.0 / per_sec
        self.slowest = slowest
        self.next = 0.0
        self.lock = threading.Lock()

    def throttled(self):
        with self.lock:
            self.gap = min(self.gap * 1.6, self.slowest)

    def ok(self):
        with self.lock:
            self.gap = max(self.gap * 0.97, self.fastest)

    def wait(self):
        with self.lock:
            now = time.monotonic()
            if self.next > now:
                time.sleep(self.next - now)
            self.next = max(now, self.next) + self.gap


def _quiet_sdk():
    """The SmartAPI SDK logs failed requests with full headers (including the API key) to the console and to
    logs/<date>/app.log, and both SmartConnect and SmartWebSocketV2 turn that file log back on when created.
    Call this after creating either. Errors still reach the app through return values and exceptions."""
    logzero.logfile(None)
    logzero.loglevel(logging.CRITICAL)


class Angel:
    key, label = "angel", "Angel One"
    ws_limit = 1000  # Angel allows 1000 tokens per websocket session

    def __init__(self, on_wait=None):
        self.api: Optional[SmartConnect] = None
        self.jwt = self.feed_token = None
        self.hist_limit = RateLimiter(1.0)   # adapts down to ~1 call / 6s if Angel throttles
        self.quote_limit = RateLimiter(1.0)

    def login(self):
        if CFG.missing_credentials:
            raise RuntimeError("Missing in .env: " + ", ".join(CFG.missing_credentials))
        self.api = SmartConnect(api_key=CFG.api_key)
        _quiet_sdk()
        r = self.api.generateSession(CFG.client_code, CFG.mpin, pyotp.TOTP(CFG.totp_secret).now())
        if not r or not r.get("status"):
            raise RuntimeError(f"Angel login failed: {(r or {}).get('message', 'no response')}")
        self.jwt = r["data"]["jwtToken"]
        self.feed_token = self.api.getfeedToken()

    def _call(self, fn: Callable, arg, limiter: RateLimiter, tries: int = 4):
        err = ""
        for i in range(tries):
            limiter.wait()
            try:
                r = fn(*arg) if isinstance(arg, tuple) else fn(arg)
            except Exception as e:  # SDK raises on HTTP errors
                err = str(e)
            else:
                if r and r.get("status"):
                    limiter.ok()
                    return r.get("data")
                err = (r or {}).get("message") or str(r)
            if "rate" in err.lower() or "access denied" in err.lower():
                limiter.throttled()
            else:
                time.sleep(0.5)
        raise RuntimeError(err or "request failed")

    # --- snapshot quotes (FULL mode, 50 tokens per request)
    def quotes(self, exchange: str, tokens: List[str]) -> List[dict]:
        out = []
        for i in range(0, len(tokens), 50):
            data = self._call(self.api.getMarketData, ("FULL", {exchange: tokens[i:i + 50]}), self.quote_limit)
            out.extend((data or {}).get("fetched") or [])
        return out

    # --- history
    @staticmethod
    def _fmt(d: datetime) -> str:
        return d.strftime("%Y-%m-%d %H:%M")

    def candles_15m(self, exchange: str, token: str, days: int) -> List[list]:
        now = datetime.now()
        p = {"exchange": exchange, "symboltoken": token, "interval": "FIFTEEN_MINUTE",
             "fromdate": self._fmt(now - timedelta(days=days)), "todate": self._fmt(now)}
        return self._call(self.api.getCandleData, p, self.hist_limit) or []

    def prev_day_oi(self, token: str) -> Optional[int]:
        """Open interest at the end of the last session before today."""
        now = datetime.now()
        today = date.today().isoformat()
        for interval, days in (("ONE_DAY", 12), ("FIFTEEN_MINUTE", 6)):
            p = {"exchange": "NFO", "symboltoken": token, "interval": interval,
                 "fromdate": self._fmt(now - timedelta(days=days)), "todate": self._fmt(now)}
            try:
                rows = self._call(self.api.getOIData, p, self.hist_limit, tries=2) or []
            except RuntimeError:
                continue
            prev = [r for r in rows if str(r.get("time", ""))[:10] < today]
            if prev:
                return int(prev[-1].get("oi") or prev[-1].get("openInterest") or 0) or None
        return None

    # --- live websocket
    def stream(self, tokens: Dict[str, List[str]], on_tick: Callable[[dict], None],
               on_status: Callable[[str], None]) -> SmartWebSocketV2:
        ws = SmartWebSocketV2(self.jwt, CFG.api_key, CFG.client_code, self.feed_token,
                              max_retry_attempt=50, retry_strategy=1, retry_delay=5, retry_duration=60)
        _quiet_sdk()
        token_list = [{"exchangeType": EXCH_TYPE[ex], "tokens": tl} for ex, tl in tokens.items() if tl]

        def on_open(_):
            on_status("connected")
            ws.subscribe("fnolive", ws.SNAP_QUOTE, token_list)

        ws.on_open = on_open
        ws.on_data = lambda _, msg: on_tick(msg)
        ws.on_error = lambda *a: on_status(f"error: {a[-1] if a else ''}")
        ws.on_close = lambda *_: on_status("closed")
        threading.Thread(target=ws.connect, daemon=True, name="angel-ws").start()
        return ws
