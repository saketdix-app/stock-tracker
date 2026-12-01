"""
NSE helpers: fetch the live list of stocks eligible for F&O trading.

Sources, in order:
  1. https://www.nseindia.com/api/underlying-information   (NSE JSON API)
  2. https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv  (NSE archives)
  3. Last successful list cached in fno_symbols.json

NSE does not offer an open intraday-candle API (its quote/chart endpoints are
bot-protected), so 15m OHLCV candles come from Yahoo Finance using SYMBOL.NS.
"""
import csv
import io
import json
import os
from datetime import date
from typing import Dict, List

import requests

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fno_symbols.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}
INDEX_SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYIT", "NIFTYFPI"}


def _from_api(session: requests.Session) -> List[str]:
    r = session.get("https://www.nseindia.com/api/underlying-information", timeout=15)
    r.raise_for_status()
    return [u["symbol"].strip() for u in r.json()["data"]["UnderlyingList"]]


def _from_archive(session: requests.Session) -> List[str]:
    r = session.get("https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv", timeout=15)
    r.raise_for_status()
    rows = list(csv.reader(io.StringIO(r.text)))
    syms = []
    for row in rows[1:]:
        if len(row) > 1:
            s = row[1].strip()
            if s and s.upper() != "SYMBOL" and s not in INDEX_SYMBOLS:
                syms.append(s)
    return syms


def get_fno_symbols(force: bool = False) -> List[str]:
    """Return NSE F&O stock symbols (e.g. 'RELIANCE', 'M&M'). Cached once per day."""
    cached = None
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE) as f:
                cached = json.load(f)
            if not force and cached.get("date") == date.today().isoformat() and cached.get("symbols"):
                return cached["symbols"]
        except Exception:
            cached = None

    session = requests.Session()
    session.headers.update(HEADERS)
    for fetch in (_from_api, _from_archive):
        try:
            syms = sorted(set(fetch(session)))
            if len(syms) > 50:  # sanity check
                with open(CACHE_FILE, "w") as f:
                    json.dump({"date": date.today().isoformat(), "symbols": syms}, f)
                return syms
        except Exception:
            continue

    if cached and cached.get("symbols"):
        return cached["symbols"]
    raise RuntimeError("Could not load the NSE F&O list (NSE unreachable and no cached copy).")


LOTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lot_sizes.json")


def get_lot_sizes(force: bool = False) -> Dict[str, int]:
    """Nearest-month F&O lot size per symbol, from NSE's fo_mktlots.csv. Cached once per day."""
    cached = None
    if os.path.exists(LOTS_FILE):
        try:
            with open(LOTS_FILE) as f:
                cached = json.load(f)
            if not force and cached.get("date") == date.today().isoformat():
                return cached["lots"]
        except Exception:
            cached = None
    try:
        session = requests.Session()
        session.headers.update(HEADERS)
        r = session.get("https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv", timeout=15)
        r.raise_for_status()
        lots = {}
        for row in list(csv.reader(io.StringIO(r.text)))[1:]:
            if len(row) > 2 and row[2].strip().isdigit():
                lots[row[1].strip()] = int(row[2].strip())
        if len(lots) > 50:
            with open(LOTS_FILE, "w") as f:
                json.dump({"date": date.today().isoformat(), "lots": lots}, f)
            return lots
    except Exception:
        pass
    if cached and cached.get("lots"):
        return cached["lots"]
    raise RuntimeError("Could not load NSE lot sizes (NSE unreachable and no cached copy).")


def to_yahoo(symbols: List[str]) -> List[str]:
    return [f"{s}.NS" for s in symbols]
