"""F&O stock universe from Angel One's public instrument master (cached daily)."""
import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List

import requests

from .config import CFG

MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
CACHE = os.path.join(CFG.data_dir, "universe.json")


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


def _build(expiries: int) -> List[dict]:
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


EQ_CACHE = os.path.join(CFG.data_dir, "eq_tokens.json")


def load_eq_tokens() -> dict:
    """{SYMBOL: Angel NSE token} for every NSE -EQ stock. Cached daily."""
    if os.path.exists(EQ_CACHE):
        with open(EQ_CACHE) as f:
            cached = json.load(f)
        if cached.get("date") == date.today().isoformat():
            return cached["tokens"]
    rows = requests.get(MASTER_URL, timeout=60).json()
    tokens = {r["symbol"][:-3]: r["token"] for r in rows
              if r["exch_seg"] == "NSE" and r["symbol"].endswith("-EQ")}
    with open(EQ_CACHE, "w") as f:
        json.dump({"date": date.today().isoformat(), "tokens": tokens}, f)
    return tokens
