"""Official NSE F&O bhavcopy: previous trading day's open interest for every futures contract."""
import csv
import io
import zipfile
from datetime import date, timedelta
from typing import Dict, Optional, Tuple

import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Referer": "https://www.nseindia.com/",
}
URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"


def prev_futures_oi(before: Optional[date] = None) -> Tuple[Optional[date], Dict[Tuple[str, str], int]]:
    """Returns (trading_date, {(symbol, expiry_iso): open_interest_in_shares}) for the last
    trading day before `before` (default today). Stock futures only."""
    before = before or date.today()
    s = requests.Session()
    s.headers.update(HEADERS)
    for back in range(1, 10):
        d = before - timedelta(days=back)
        if d.weekday() >= 5:
            continue
        r = s.get(URL.format(d=d), timeout=30)
        if r.status_code != 200 or not r.content.startswith(b"PK"):
            continue
        z = zipfile.ZipFile(io.BytesIO(r.content))
        out = {}
        with z.open(z.namelist()[0]) as f:
            for row in csv.DictReader(io.TextIOWrapper(f)):
                if row["FinInstrmTp"] == "STF":
                    out[(row["TckrSymb"], row["XpryDt"])] = int(float(row["OpnIntrst"] or 0))
        return d, out
    return None, {}
