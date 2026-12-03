"""
Market news: collected every 5 minutes from public RSS feeds and NSE company announcements, tagged with the
stocks it mentions, and labelled Positive / Negative / Neutral.

Sentiment is a transparent keyword count on the headline (and summary), using a finance word list:
    score = positive words - negative words; headline words count 1, summary words 0.5
    ("not"/"no" right before a word flips it; words after "despite" in the same clause are ignored)
    Positive if score > 0, Negative if score < 0, otherwise Neutral
It reads headlines, not articles, so it can be wrong (sarcasm, "falls less than feared", mixed headlines).
The matched words are shown next to each item so you can judge.
"""
import html
import io
import re
import threading
import time
import xml.etree.ElementTree as ET
from datetime import timedelta
from email.utils import parsedate_to_datetime
from typing import Dict, List, Optional

import pandas as pd
import requests

from .nse_data import HEADERS

TZ = "Asia/Kolkata"
FEEDS = {
    "ET Markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "ET Stocks": "https://economictimes.indiatimes.com/markets/stocks/news/rssfeeds/2146842.cms",
    "Livemint": "https://www.livemint.com/rss/markets",
    # business-standard.com refuses automated RSS readers (HTTP 403), so its market stories come via Google News
    "Business Standard": "https://news.google.com/rss/search?q=site:business-standard.com+markets+when:2d"
                         "&hl=en-IN&gl=IN&ceid=IN:en",
    "NDTV Profit": "https://feeds.feedburner.com/ndtvprofit-latest",
    "Google News": "https://news.google.com/rss/search?q=NSE+OR+Sensex+OR+Nifty+stocks+when:2d&hl=en-IN&gl=IN&ceid=IN:en",
}
GENERAL_FEEDS = {"NDTV Profit"}
NSE_ANN = "https://www.nseindia.com/api/corporate-announcements?index=equities"
# NSE's official announcements RSS: used when the JSON API above is blocked (it often returns an HTML page instead)
NSE_ANN_RSS = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
EQUITY_LIST = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
KEEP_DAYS = 3
POLL = 300

POS = """surge surges surged soar soars soared jump jumps jumped rally rallies rallied gain gains gained rise rises rose
climb climbs climbed advance advances rebound rebounds rebounded recover recovers recovered recovery upbeat
beat beats outperform outperforms outperformed upgrade upgrades upgraded buy accumulate overweight bullish
record high highs peak strong stronger robust boost boosts boosted growth grows grew expand expands expansion profit
profits profitable approval approves approved launch launches
dividend bonus buyback raise raises raised hike hikes hiked positive optimism optimistic upside top-gainer gainers
breakout multibagger inflow inflows rerating re-rating turnaround beats-estimates""".split()
NEG = """fall falls fell drop drops dropped slump slumps slumped plunge plunges plunged crash crashes crashed decline
declines declined slide slides slid tumble tumbles tumbled sink sinks sank slip slips slipped tank tanks tanked
loss losses lose loses lost miss misses missed underperform underperforms downgrade downgrades downgraded sell
underweight reduce bearish lows weak weaker weakness cut cuts slash slashes probe probes raid raids fraud penalty
fined ban banned resign resigns resigned default defaults bankruptcy insolvency lawsuit litigation warning warns
concern concerns worry worries fear fears pressure outflow outflows selloff sell-off rout volatile negative pessimism
downside top-loser losers layoffs halt halted suspend suspended delay delayed pledge downturn crisis""".split()
NEGATORS = {"not", "no", "never", "without", "despite"}
POS_SET, NEG_SET = set(POS), set(NEG)
SUFFIX = re.compile(r"\b(limited|ltd\.?|corporation|corp\.?|company|co\.|india|industries|enterprises|"
                    r"\(india\)|and|&)\b", re.I)


def _count(text: str, weight: float, hits: List[str]) -> float:
    score = 0.0
    for clause in re.split(r"[;:|?!]|\. | - |\u2013|\u2014", text.lower()):  # sentences; commas stay inside
        words = re.findall(r"[a-z][a-z\-]+", clause)
        for i, w in enumerate(words):
            if w == "despite":  # "X jumps despite Sensex, Nifty crash": ignore the rest of the sentence
                break
            v = 1 if w in POS_SET else -1 if w in NEG_SET else 0
            if not v:
                continue
            if i and words[i - 1] in NEGATORS:
                v = -v
            score += v * weight
            hits.append(("+" if v > 0 else "−") + w)
    return score


ORDER_WIN = re.compile(r"\b(bag\w*|wins?|won|receiv\w*|secur\w*|bagging)\b[^.;]{0,30}\b(orders?|contracts?|deals?)\b", re.I)
MARKET = re.compile(r"\b(stocks?|shares?|sensex|nifty|markets?|ipo|rbi|fii|dii|q[1-4]|results?|profit|earnings|"
                    r"revenue|rupee|bonds?|crude|gold|funds?|banks?|rates?|inflation|gdp|econom\w*|tariffs?|"
                    r"brokerage|target|rating|investors?|sebi|nse|bse|dividend|buyback|merger|acquisition|"
                    r"order|contract|deal|listing|valuation|sector|exports?|imports?)\b", re.I)


def sentiment(title: str, summary: str = "") -> (str, float, List[str]):
    """Headline words count 1, summary words 0.5. Order/contract wins in the headline count +1."""
    hits: List[str] = []
    score = _count(title, 1.0, hits) + _count(summary, 0.5, hits)
    if ORDER_WIN.search(title):
        score += 1
        hits.append("+order win")
    label = "Positive" if score > 0 else "Negative" if score < 0 else "Neutral"
    return label, score, list(dict.fromkeys(hits))


def _clean(s: Optional[str]) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


class News:
    def __init__(self, cash):
        self.cash = cash
        self.items: Dict[str, dict] = {}
        self.status: Dict[str, str] = {}
        self.updated: Optional[pd.Timestamp] = None
        self._names: List[tuple] = []  # (compiled regex, symbol)
        self._started = False
        self._lock = threading.Lock()

    def start(self):
        if not self._started:
            self._started = True
            threading.Thread(target=self._loop, daemon=True, name="news").start()

    # ------------------------------------------------------------ stock tagging
    def _build_names(self, s: requests.Session):
        universe = set(self.cash.symbols) | set(getattr(self.cash.e, "stocks", {}) or {})
        pats = []
        try:
            df = pd.read_csv(io.StringIO(s.get(EQUITY_LIST, timeout=20).text))
            df.columns = [c.strip() for c in df.columns]
            for sym, name in zip(df["SYMBOL"], df["NAME OF COMPANY"]):
                if sym not in universe:
                    continue
                short = re.sub(r"\s+", " ", SUFFIX.sub(" ", name)).strip(" .,")
                if len(short) >= 4:
                    pats.append((re.compile(r"\b" + re.escape(short) + r"\b", re.I), sym))
        except Exception as ex:
            self.status["NSE company names"] = f"error: {ex}"[:120]
        for sym in universe:  # symbols written in capitals, e.g. "RVNL", "HDFCBANK"
            if len(sym) >= 4 and sym.isalpha():
                pats.append((re.compile(r"\b" + re.escape(sym) + r"\b"), sym))
        self._names = pats

    def _tag(self, text: str) -> List[str]:
        return sorted({sym for rx, sym in self._names if rx.search(text)})

    # ------------------------------------------------------------ collection
    def _add(self, source: str, title: str, link: str, ts: pd.Timestamp, summary: str = "", symbols=None):
        title = _clean(title)
        if not title:
            return
        key = re.sub(r"\W+", "", title.lower())[:120]
        if key in self.items:
            if source not in self.items[key]["sources"]:
                self.items[key]["sources"].append(source)
            return
        tags = sorted(set(symbols or []) | set(self._tag(title)))
        if source in GENERAL_FEEDS or source.endswith("(Google News)"):
            if not tags and not MARKET.search(title):  # general news feeds also carry non-market stories
                return
        label, score, hits = sentiment(title, _clean(summary)[:400])
        self.items[key] = {"time": ts, "title": title, "link": link, "summary": _clean(summary)[:300],
                           "source": source, "sources": [source], "label": label, "score": score, "words": hits,
                           "symbols": tags}

    def _rss(self, s: requests.Session, name: str, url: str):
        r = s.get(url, timeout=20)
        r.raise_for_status()
        n = 0
        for it in ET.fromstring(r.content).findall(".//item"):
            try:
                ts = pd.Timestamp(parsedate_to_datetime(it.findtext("pubDate"))).tz_convert(TZ)
            except Exception:
                ts = pd.Timestamp.now(tz=TZ)
            title = it.findtext("title") or ""
            src = name
            if "news.google.com" in url and " - " in title:  # "Headline - Publisher"
                title, pub = title.rsplit(" - ", 1)
                src = pub.strip() if name != "Google News" else f"{pub.strip()} (Google News)"
            self._add(src, title, it.findtext("link") or "", ts, it.findtext("description") or "")
            n += 1
        return n

    def _nse(self, s: requests.Session) -> str:
        """NSE company announcements: the JSON API when NSE allows it, otherwise the official RSS feed."""
        try:
            s.get("https://www.nseindia.com/", timeout=20)
            r = s.get(NSE_ANN, timeout=20, headers={"Accept": "application/json, text/plain, */*"})
            data = r.json()
        except Exception:
            return f"{self._nse_rss(s)} items (RSS)"
        n = 0
        for a in data if isinstance(data, list) else []:
            try:
                ts = pd.Timestamp(pd.to_datetime(a.get("an_dt"), format="%d-%b-%Y %H:%M:%S")).tz_localize(TZ)
            except Exception:
                ts = pd.Timestamp.now(tz=TZ)
            sym = a.get("symbol") or ""
            title = f"{a.get('sm_name') or sym}: {a.get('desc') or ''}"
            self._add("NSE announcement", title, a.get("attchmntFile") or "", ts, a.get("attchmntText") or "",
                      symbols=[sym] if sym else [])
            n += 1
        return f"{n} items"

    def _nse_rss(self, s: requests.Session) -> int:
        """Latest announcements only (a rolling few), so items build up over the day at each 5-minute poll."""
        r = s.get(NSE_ANN_RSS, timeout=20)
        r.raise_for_status()
        n = 0
        for it in ET.fromstring(r.content).findall(".//item"):
            try:
                ts = pd.Timestamp(pd.to_datetime(it.findtext("pubDate").strip(), format="%d-%b-%Y %H:%M:%S")).tz_localize(TZ)
            except Exception:
                ts = pd.Timestamp.now(tz=TZ)
            company = (it.findtext("title") or "").strip()
            desc = (it.findtext("description") or "").strip()
            what = desc.split(" about ", 1)[1].strip() if " about " in desc else desc
            # stock symbols are tagged from the company name by _add, like any headline
            self._add("NSE announcement", f"{company}: {what}"[:300], (it.findtext("link") or "").strip(), ts, desc)
            n += 1
        return n

    def _loop(self):
        while not self.cash.symbols:
            time.sleep(2)
        while True:
            s = requests.Session()
            s.headers.update(HEADERS)
            if not self._names:
                self._build_names(s)
            with self._lock:
                for name, url in FEEDS.items():
                    try:
                        self.status[name] = f"{self._rss(s, name, url)} items"
                    except Exception as ex:
                        self.status[name] = f"error: {ex}"[:120]
                try:
                    self.status["NSE announcements"] = self._nse(s)
                except Exception as ex:
                    self.status["NSE announcements"] = f"error: {ex}"[:120]
                cutoff = pd.Timestamp.now(tz=TZ) - timedelta(days=KEEP_DAYS)
                self.items = {k: v for k, v in self.items.items() if v["time"] >= cutoff}
            self.updated = pd.Timestamp.now(tz=TZ)
            time.sleep(POLL)

    # ------------------------------------------------------------ queries
    def frame(self) -> pd.DataFrame:
        with self._lock:
            rows = list(self.items.values())
        if not rows:
            return pd.DataFrame(columns=["time", "title", "link", "source", "label", "score", "words", "symbols"])
        return pd.DataFrame(rows).sort_values("time", ascending=False).reset_index(drop=True)

    def for_symbol(self, sym: str, n: int = 6) -> pd.DataFrame:
        df = self.frame()
        if df.empty:
            return df
        return df[df["symbols"].map(lambda x: sym in x)].head(n)
