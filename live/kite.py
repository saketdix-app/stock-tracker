"""
Zerodha Kite Connect data client with the same interface as live/angel.py, so the engine can run on either.

Needs the paid Kite Connect plan (quotes, websocket and historical candles are not in the free Personal plan).
Kite has no automatic login: run `kite_login.py` once each trading day (tokens expire around 6 AM IST).
The token is saved to KITE_TOKEN_FILE; this client waits for a valid token if none is there yet.

Quotes and ticks are converted to the field names and units the Angel client produces
(prices in paise inside ticks, exchange_type 1 = NSE, 2 = NFO).
"""
import json
import logging
import time
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional

import pandas as pd

from .angel import RateLimiter
from .config import CFG

log = logging.getLogger("kite")
EXCH_TYPE = {"NSE": 1, "NFO": 2}
TZ = "Asia/Kolkata"


def _ms(ts) -> int:
    """Kite timestamps are naive IST datetimes -> epoch milliseconds."""
    if ts is None:
        return int(time.time() * 1000)
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        t = t.tz_localize(TZ)
    return int(t.timestamp() * 1000)


def read_token() -> Optional[dict]:
    try:
        with open(CFG.kite_token_file) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    return d if d.get("access_token") else None


class Kite:
    key, label = "kite", "Zerodha Kite"
    ws_limit = 3000  # Kite allows 3000 instruments per websocket connection

    def __init__(self, on_wait: Optional[Callable[[str], None]] = None):
        from kiteconnect import KiteConnect

        self.api = KiteConnect(api_key=CFG.kite_api_key) if CFG.kite_api_key else None
        self.access_token = None
        self.hist_limit = RateLimiter(3.0)   # Kite: 3 historical requests / second
        self.quote_limit = RateLimiter(1.0)  # Kite: 1 quote request / second
        self.on_wait = on_wait or (lambda m: None)
        self._nfo: set = set()

    def login(self):
        if not CFG.kite_api_key:
            raise RuntimeError("Missing in .env: KITE_API_KEY")
        last_err = ""
        while True:  # wait until kite_login.py has saved a token that works
            tok = read_token()
            if tok:
                self.api.set_access_token(tok["access_token"])
                try:
                    self.api.profile()
                    self.access_token = tok["access_token"]
                    return
                except Exception as e:
                    last_err = str(e)
            msg = ("Waiting for Kite login: run  ./.venv/bin/python kite_login.py  on your Mac"
                   + (f" (saved token rejected: {last_err[:80]})" if last_err else ""))
            self.on_wait(msg)
            time.sleep(15)

    def _call(self, fn: Callable, *args, limiter: RateLimiter, tries: int = 4, **kw):
        err = ""
        for _ in range(tries):
            limiter.wait()
            try:
                r = fn(*args, **kw)
                limiter.ok()
                return r
            except Exception as e:
                err = str(e)
                if "too many" in err.lower() or "rate" in err.lower():
                    limiter.throttled()
                else:
                    time.sleep(0.5)
        raise RuntimeError(err or "request failed")

    # --- snapshot quotes, in Angel's FULL-mode field names
    def quotes(self, exchange: str, tokens: List[str]) -> List[dict]:
        out = []
        for i in range(0, len(tokens), 500):
            data = self._call(self.api.quote, [int(t) for t in tokens[i:i + 500]], limiter=self.quote_limit) or {}
            for q in data.values():
                o = q.get("ohlc") or {}
                out.append({"symbolToken": str(q.get("instrument_token")), "ltp": q.get("last_price") or 0,
                            "open": o.get("open") or 0, "high": o.get("high") or 0, "low": o.get("low") or 0,
                            "close": o.get("close") or 0, "tradeVolume": q.get("volume") or 0,
                            "avgPrice": q.get("average_price") or 0, "opnInterest": q.get("oi") or 0})
        return out

    # --- history
    def candles_15m(self, exchange: str, token: str, days: int) -> List[list]:
        now = datetime.now()
        rows = self._call(self.api.historical_data, int(token), now - timedelta(days=days), now, "15minute",
                          limiter=self.hist_limit) or []
        return [[pd.Timestamp(r["date"]).isoformat(), r["open"], r["high"], r["low"], r["close"], r["volume"]]
                for r in rows]

    def prev_day_oi(self, token: str) -> Optional[int]:
        now = datetime.now()
        rows = self._call(self.api.historical_data, int(token), now - timedelta(days=12), now, "day", oi=True,
                          limiter=self.hist_limit, tries=2) or []
        prev = [r for r in rows if pd.Timestamp(r["date"]).date() < date.today()]
        return (int(prev[-1].get("oi") or 0) or None) if prev else None

    # --- live websocket, ticks converted to Angel's SNAP_QUOTE message shape
    def _to_angel(self, t: dict) -> dict:
        o = t.get("ohlc") or {}
        p = lambda v: int(round((v or 0) * 100))  # noqa: E731
        tok = str(t.get("instrument_token"))
        return {"token": tok, "exchange_type": 2 if tok in self._nfo else 1,
                "exchange_timestamp": _ms(t.get("exchange_timestamp") or t.get("last_trade_time")),
                "last_traded_price": p(t.get("last_price")),
                "open_price_of_the_day": p(o.get("open")), "high_price_of_the_day": p(o.get("high")),
                "low_price_of_the_day": p(o.get("low")), "closed_price": p(o.get("close")),
                "average_traded_price": p(t.get("average_traded_price")),
                "volume_trade_for_the_day": t.get("volume_traded"), "open_interest": t.get("oi")}

    def stream(self, tokens: Dict[str, List[str]], on_tick: Callable[[dict], None],
               on_status: Callable[[str], None]):
        from kiteconnect import KiteTicker

        self._nfo = set(tokens.get("NFO") or [])
        subs = [int(t) for tl in tokens.values() for t in tl]
        kws = KiteTicker(CFG.kite_api_key, self.access_token, reconnect=True, reconnect_max_tries=300)

        def on_connect(ws, _):
            on_status("connected")
            ws.subscribe(subs)
            ws.set_mode(ws.MODE_FULL, subs)

        def on_ticks(_, ticks):
            for t in ticks:
                try:
                    on_tick(self._to_angel(t))
                except Exception as e:  # one bad tick must not kill the feed
                    log.warning("tick: %s", e)

        kws.on_connect = on_connect
        kws.on_ticks = on_ticks
        kws.on_error = lambda ws, code, reason: on_status(f"error: {code} {reason}")
        kws.on_close = lambda ws, code, reason: on_status("closed")
        kws.on_reconnect = lambda ws, n: on_status(f"reconnecting ({n})")
        kws.connect(threaded=True)  # runs the twisted reactor in its own thread
        return kws
