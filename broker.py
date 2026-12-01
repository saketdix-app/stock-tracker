"""
Broker layer: one interface, two implementations.

    PaperBroker  - simulated fills at the current price, journal in paper_trades.csv
    KiteBroker   - real orders through Zerodha Kite Connect

Your strategy code calls get_broker() and never needs to know which one it has.
Mode is chosen by BROKER_MODE in .env ("paper" is the default).

Kite plans: the free Personal API covers orders, positions and the instrument list,
which is all KiteBroker needs. Only KiteBroker.candles() needs the paid Connect plan.
Signals keep using Yahoo candles either way.

Safety rails on KiteBroker (all configurable in .env):
    LIVE_TRADING=1        required, otherwise every real order is refused
    MAX_LOTS_PER_ORDER    hard cap per order (default 1)
    MAX_DAILY_LOSS        refuse new entries once day's P&L is below -this (default 2000)
Every Kite order carries the tag "macdscan" so you can spot it in Kite.
"""
import csv
import os
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

from dotenv import load_dotenv

load_dotenv()

HERE = os.path.dirname(os.path.abspath(__file__))
PAPER_JOURNAL = os.path.join(HERE, "paper_trades.csv")
ORDER_TAG = "macdscan"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Position:
    symbol: str          # tradingsymbol, e.g. RELIANCE25DECFUT
    quantity: int        # +long / -short, in shares
    avg_price: float
    ltp: float = 0.0
    realised: float = 0.0
    product: str = "MIS"

    @property
    def pnl(self) -> float:
        return self.realised + (self.ltp - self.avg_price) * self.quantity


class Broker:
    name = "base"

    def place_order(self, symbol: str, side: str, lots: int = 1, order_type: str = "MARKET",
                    price: Optional[float] = None, trigger_price: Optional[float] = None,
                    product: str = "MIS") -> str:
        """side: BUY or SELL. symbol: underlying (e.g. RELIANCE); trades its nearest future."""
        raise NotImplementedError

    def positions(self) -> List[Position]:
        raise NotImplementedError

    def day_pnl(self) -> float:
        return sum(p.pnl for p in self.positions())

    def square_off_all(self) -> List[str]:
        ids = []
        for p in self.positions():
            if p.quantity:
                ids.append(self._close(p))
        return ids

    def _close(self, p: Position) -> str:
        raise NotImplementedError


# --------------------------------------------------------------------------- paper

def _yahoo_ltp(underlying: str) -> float:
    import yfinance as yf
    return float(yf.Ticker(f"{underlying}.NS").fast_info["last_price"])


@dataclass
class PaperBroker(Broker):
    """Fills instantly at the underlying's last price (Yahoo) plus slippage. Lot sizes come
    from NSE's fo_mktlots.csv. Needs no Kite account or plan."""
    slippage_pct: float = 0.05
    lot_sizes: Dict[str, int] = field(default_factory=dict)
    name: str = "paper"
    _pos: Dict[str, Position] = field(default_factory=dict)
    _seq: int = 0

    def _lot_size(self, underlying: str) -> int:
        if underlying not in self.lot_sizes:
            from nse import get_lot_sizes
            self.lot_sizes.update(get_lot_sizes())
        if underlying not in self.lot_sizes:
            raise ValueError(f"{underlying} is not in NSE's F&O lot-size list.")
        return self.lot_sizes[underlying]

    def place_order(self, symbol, side, lots=1, order_type="MARKET", price=None,
                    trigger_price=None, product="MIS"):
        side = side.upper()
        qty = lots * self._lot_size(symbol)
        ltp = _yahoo_ltp(symbol)
        slip = ltp * self.slippage_pct / 100
        fill = price if order_type == "LIMIT" and price else (ltp + slip if side == "BUY" else ltp - slip)
        return self._fill(symbol, side, qty, fill)

    def _fill(self, symbol, side, qty, fill) -> str:
        signed = qty if side == "BUY" else -qty
        p = self._pos.get(symbol) or Position(symbol, 0, 0.0)
        if p.quantity == 0 or (p.quantity > 0) == (signed > 0):
            total = p.quantity + signed
            p.avg_price = (p.avg_price * abs(p.quantity) + fill * qty) / abs(total)
            p.quantity = total
        else:
            closing = min(abs(signed), abs(p.quantity))
            direction = 1 if p.quantity > 0 else -1
            p.realised += (fill - p.avg_price) * closing * direction
            p.quantity += signed
            if p.quantity and (p.quantity > 0) != (direction > 0):
                p.avg_price = fill  # flipped side
        p.ltp = fill
        self._pos[symbol] = p
        self._seq += 1
        oid = f"PAPER-{self._seq}"
        new = not os.path.exists(PAPER_JOURNAL)
        with open(PAPER_JOURNAL, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "order_id", "symbol", "side", "qty", "price"])
            w.writerow([datetime.now().isoformat(timespec="seconds"), oid, symbol, side, qty, round(fill, 2)])
        return oid

    def positions(self):
        for p in self._pos.values():
            if p.quantity:
                try:
                    p.ltp = _yahoo_ltp(p.symbol)
                except Exception:
                    pass
        return list(self._pos.values())

    def _close(self, p):
        side = "SELL" if p.quantity > 0 else "BUY"
        ltp = _yahoo_ltp(p.symbol)
        return self._fill(p.symbol, side, abs(p.quantity), ltp)


# --------------------------------------------------------------------------- kite

class KiteBroker(Broker):
    name = "kite"
    _instruments_cache: Dict[str, List[dict]] = {}

    def __init__(self):
        from kiteconnect import KiteConnect
        from kite_login import load_token

        api_key = os.environ.get("KITE_API_KEY")
        token = load_token()
        if not api_key:
            raise RuntimeError("KITE_API_KEY missing in .env")
        if not token:
            raise RuntimeError("No Kite session for today. Run: ./.venv/bin/python kite_login.py")
        self.kite = KiteConnect(api_key=api_key)
        self.kite.set_access_token(token)
        self.max_lots = _env_int("MAX_LOTS_PER_ORDER", 1)
        self.max_daily_loss = _env_int("MAX_DAILY_LOSS", 2000)

    # ---- instruments
    def _instruments(self, exchange: str) -> List[dict]:
        key = f"{exchange}:{date.today()}"
        if key not in self._instruments_cache:
            self._instruments_cache[key] = self.kite.instruments(exchange)
        return self._instruments_cache[key]

    def nearest_future(self, underlying: str) -> Tuple[str, int]:
        """(tradingsymbol, lot_size) of the nearest unexpired stock/index future."""
        today = date.today()
        futs = [i for i in self._instruments("NFO")
                if i["name"] == underlying and i["instrument_type"] == "FUT" and i["expiry"] >= today]
        if not futs:
            raise ValueError(f"No NFO future found for {underlying}")
        f = min(futs, key=lambda i: i["expiry"])
        return f["tradingsymbol"], int(f["lot_size"])

    # ---- orders
    def place_order(self, symbol, side, lots=1, order_type="MARKET", price=None,
                    trigger_price=None, product="MIS"):
        if os.environ.get("LIVE_TRADING") != "1":
            raise PermissionError("LIVE_TRADING is not 1 in .env; real order refused.")
        if lots > self.max_lots:
            raise PermissionError(f"{lots} lots exceeds MAX_LOTS_PER_ORDER={self.max_lots}.")
        if self.day_pnl() <= -self.max_daily_loss:
            raise PermissionError(f"Daily loss limit {self.max_daily_loss} hit; no new orders today.")
        tsym, lot = self.nearest_future(symbol)
        return self._send(tsym, side.upper(), lots * lot, order_type, price, trigger_price, product)

    def _send(self, tsym, side, qty, order_type, price, trigger_price, product):
        k = self.kite
        return k.place_order(
            variety=k.VARIETY_REGULAR, exchange=k.EXCHANGE_NFO, tradingsymbol=tsym,
            transaction_type=side, quantity=qty, product=product, order_type=order_type,
            price=price, trigger_price=trigger_price, validity=k.VALIDITY_DAY, tag=ORDER_TAG,
        )

    def positions(self):
        out = []
        for p in self.kite.positions()["net"]:
            if p["exchange"] != "NFO":
                continue
            out.append(Position(p["tradingsymbol"], int(p["quantity"]), float(p["average_price"]),
                                float(p["last_price"]), float(p["pnl"]) - float(p["unrealised"]),
                                p["product"]))
        return out

    def day_pnl(self):
        return sum(float(p["pnl"]) for p in self.kite.positions()["net"])

    def _close(self, p):
        side = "SELL" if p.quantity > 0 else "BUY"
        return self._send(p.symbol, side, abs(p.quantity), "MARKET", None, None, p.product)

    def orders(self) -> List[dict]:
        return self.kite.orders()

    def candles(self, underlying: str, interval: str = "15minute", days: int = 5) -> List[dict]:
        """Historical candles for the NSE cash symbol.
        PAID PLAN ONLY: the free Kite Personal API has no historical or live market data."""
        from datetime import timedelta
        inst = next(i for i in self._instruments("NSE") if i["tradingsymbol"] == underlying)
        to = datetime.now()
        return self.kite.historical_data(inst["instrument_token"], to - timedelta(days=days), to, interval)


def get_broker() -> Broker:
    mode = os.environ.get("BROKER_MODE", "paper").lower()
    return KiteBroker() if mode == "kite" else PaperBroker()
