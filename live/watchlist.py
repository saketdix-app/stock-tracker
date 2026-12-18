"""Watchlist shared by every browser tab: data/watchlist.json (symbols only)."""
import json
import os
import threading

from .config import CFG

PATH = os.path.join(CFG.data_dir, "watchlist.json")
DEFAULT = ["RELIANCE", "HDFCBANK", "INFY", "TCS", "ICICIBANK"]
_lock = threading.Lock()


def load() -> list:
    try:
        with open(PATH) as f:
            return [s for s in json.load(f) if isinstance(s, str)]
    except (OSError, ValueError):
        return list(DEFAULT)


def save(items: list):
    with _lock, open(PATH, "w") as f:
        json.dump(items, f)


def toggle(sym: str) -> bool:
    items = load()
    if sym in items:
        items.remove(sym)
    else:
        items.insert(0, sym)
    save(items)
    return sym in items
