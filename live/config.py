"""Settings, read from environment variables (.env locally, env_file in Docker)."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Config:
    # Angel One SmartAPI credentials (you put these in .env yourself)
    api_key: str = os.environ.get("ANGEL_API_KEY", "")
    client_code: str = os.environ.get("ANGEL_CLIENT_CODE", "")
    mpin: str = os.environ.get("ANGEL_MPIN", "")
    totp_secret: str = os.environ.get("ANGEL_TOTP_SECRET", "")

    # "angel" = live data, "demo" = Yahoo candles + SIMULATED OI (UI testing only)
    data_source: str = os.environ.get("DATA_SOURCE", "angel").lower()
    data_dir: str = os.environ.get("DATA_DIR", os.path.join(ROOT, "data"))

    # How many futures expiries to add up for OI (2 = near + next month, handles rollover)
    oi_expiries: int = int(_f("OI_EXPIRIES", 2))
    history_days: int = int(_f("HISTORY_DAYS", 7))

    # Default signal thresholds (changeable live in the sidebar)
    price_pct: float = _f("SIGNAL_PRICE_PCT", 2.0)
    oi_pct: float = _f("SIGNAL_OI_PCT", 5.0)
    cross_within: int = int(_f("SIGNAL_CROSS_WITHIN", 2))

    @property
    def missing_credentials(self):
        names = {"ANGEL_API_KEY": self.api_key, "ANGEL_CLIENT_CODE": self.client_code,
                 "ANGEL_MPIN": self.mpin, "ANGEL_TOTP_SECRET": self.totp_secret}
        return [k for k, v in names.items() if not v]


CFG = Config()
os.makedirs(CFG.data_dir, exist_ok=True)
