"""F&O stock universe from Angel One's public instrument master (cached daily)."""
import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List

import requests

from .config import CFG

MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
KITE_URL = "https://api.kite.trade/instruments/{}"  # public CSV dump, no login needed
# Tokens differ per broker, so each source keeps its own cache
SRC = "kite" if CFG.data_source == "kite" else "angel"
CACHE = os.path.join(CFG.data_dir, f"universe_{SRC}.json")


@dataclass
class Future:
    token: str
    symbol: str
    expiry: str  # ISO date
    lot: int


@dataclass
class Underlying:
    name: str
    eq_token: str
    futures: List[Future] = field(default_factory=list)

    @property
    def lot(self) -> int:
        return self.futures[0].lot if self.futures else 0


def _kite_rows(exchange: str) -> List[dict]:
    import csv
    import io
    r = requests.get(KITE_URL.format(exchange), timeout=60)
    r.raise_for_status()
    return list(csv.DictReader(io.StringIO(r.text)))


def _kite_eq() -> dict:
    return {r["tradingsymbol"]: r["instrument_token"] for r in _kite_rows("NSE")
            if r["segment"] == "NSE" and r["instrument_type"] == "EQ"}


def _build_kite(expiries: int) -> List[dict]:
    today = date.today()
    eq = _kite_eq()
    futs = {}
    for r in _kite_rows("NFO"):
        if r["segment"] != "NFO-FUT":
            continue
        exp = date.fromisoformat(r["expiry"])
        if exp < today:
            continue
        futs.setdefault(r["name"], []).append({"token": r["instrument_token"], "symbol": r["tradingsymbol"],
                                               "expiry": exp.isoformat(), "lot": int(float(r["lot_size"]))})
    out = []
    for name, fl in sorted(futs.items()):
        if name not in eq or "NSETEST" in name:  # index futures and dummies have no NSE equity
            continue
        fl.sort(key=lambda f: f["expiry"])
        out.append({"name": name, "eq_token": eq[name], "futures": fl[:expiries]})
    return out


def _build(expiries: int) -> List[dict]:
    if SRC == "kite":
        return _build_kite(expiries)
    rows = requests.get(MASTER_URL, timeout=60).json()
    today = date.today()
    eq = {r["symbol"][:-3]: r["token"] for r in rows
          if r["exch_seg"] == "NSE" and r["symbol"].endswith("-EQ")}
    futs = {}
    for r in rows:
        if r["exch_seg"] != "NFO" or r["instrumenttype"] != "FUTSTK":
            continue
        exp = datetime.strptime(r["expiry"], "%d%b%Y").date()
        if exp < today:
            continue
        futs.setdefault(r["name"], []).append(
            {"token": r["token"], "symbol": r["symbol"], "expiry": exp.isoformat(), "lot": int(float(r["lotsize"]))})
    out = []
    for name, fl in sorted(futs.items()):
        if name not in eq or "NSETEST" in name:  # skip exchange dummy instruments
            continue
        fl.sort(key=lambda f: f["expiry"])
        out.append({"name": name, "eq_token": eq[name], "futures": fl[:expiries]})
    return out


def load_universe(expiries: int = CFG.oi_expiries) -> List[Underlying]:
    data = None
    if os.path.exists(CACHE):
        with open(CACHE) as f:
            cached = json.load(f)
        if cached.get("date") == date.today().isoformat() and cached.get("expiries") == expiries:
            data = cached["stocks"]
    if data is None:
        data = _build(expiries)
        with open(CACHE, "w") as f:
            json.dump({"date": date.today().isoformat(), "expiries": expiries, "stocks": data}, f)
    return [Underlying(d["name"], d["eq_token"], [Future(**x) for x in d["futures"]]) for d in data]


EQ_CACHE = os.path.join(CFG.data_dir, f"eq_tokens_{SRC}.json")


def load_eq_tokens() -> dict:
    """{SYMBOL: NSE equity token of the active broker} for every NSE EQ stock. Cached daily."""
    if os.path.exists(EQ_CACHE):
        with open(EQ_CACHE) as f:
            cached = json.load(f)
        if cached.get("date") == date.today().isoformat():
            return cached["tokens"]
    if SRC == "kite":
        tokens = _kite_eq()
    else:
        rows = requests.get(MASTER_URL, timeout=60).json()
        tokens = {r["symbol"][:-3]: r["token"] for r in rows
                  if r["exch_seg"] == "NSE" and r["symbol"].endswith("-EQ")}
    with open(EQ_CACHE, "w") as f:
        json.dump({"date": date.today().isoformat(), "tokens": tokens}, f)
    return tokens
