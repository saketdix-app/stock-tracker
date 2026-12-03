"""Render one stock's chart (daily or 15m) with SMA 20/50, RSI 60 and MACD zero-cross markers, plus its news."""
from urllib.parse import quote

import pandas as pd
import streamlit as st

from live.charts import add_indicators, chart, daily_frame, daily_sma_steps
from live.ui import GREEN, MUTED, RED, engine

DAILY_RANGES = {"3M": 63, "6M": 126, "1Y": 252, "All": None}
INTRADAY_RANGES = {"1D": 1, "2D": 2, "5D": 5, "All": None}
NSE_CHART = "https://charting.nseindia.in/"
NSE_INTERVAL = {"1m": "1", "5m": "5", "15m": "15", "30m": "30", "1h": "60", "1D": "1D", "1W": "1W", "1M": "1M"}


def nse_chart_url(sym: str, tf: str = "15m") -> str:
    """NSE's own TradingView chart (opens in a new tab; NSE does not allow it inside other apps).
    Stocks need the -EQ series suffix; index names (NIFTY 50, NIFTY BANK...) are used as they are."""
    name = sym if (" " in sym or sym.startswith("NIFTY") or sym.endswith("-EQ")) else f"{sym}-EQ"
    return f"{NSE_CHART}?symbol={quote(name, safe='')}&interval={NSE_INTERVAL.get(tf, '15')}"


def ranges(tf: str):
    return DAILY_RANGES if tf == "Daily" else INTRADAY_RANGES


def figure(sym: str, tf: str, rng: str):
    """Returns (figure, message). Message is set when there is nothing to draw yet."""
    if tf == "Daily":
        df = daily_frame(engine.cash, sym)
        if len(df) < 30:
            return None, "Daily history is still loading for this stock…"
        d = add_indicators(df)
        n = DAILY_RANGES.get(rng)
        return chart(d.tail(n) if n else d, sym, daily=True), ""
    s = engine.stocks.get(sym)
    if s is None:
        return None, "15-minute candles are kept for F&O stocks only. Switch to Daily for this stock."
    with engine.lock:
        df = s.frame()
    if len(df) < 35:
        return None, "Candles are still loading for this stock…"
    d = add_indicators(df)
    days = INTRADAY_RANGES.get(rng)
    if days:
        keep = sorted({t.date() for t in d.index})[-days:]
        d = d[[t.date() in keep for t in d.index]]
    daily = daily_frame(engine.cash, sym)
    steps = daily_sma_steps(daily, d.index) if len(daily) >= 20 else None
    return chart(d, sym, daily=False, sma_steps=steps), ""


def legend_note():
    st.caption("Lines: **SMA 20D** (blue) and **SMA 50D** (amber); on 15m charts they're the daily SMAs, one level "
               "per day. Markers: ▲▼ MACD/signal cross · ◆ RSI crosses above 60 · ★ MACD signal line crosses 0 "
               "(amber = up, pink = down). Click a legend item to hide it.")


def news_list(sym: str, n: int = 5):
    news = getattr(engine.cash, "news", None)
    df = news.for_symbol(sym, n) if news else pd.DataFrame()
    st.markdown(f"**📰 News mentioning {sym}**")
    if df.empty:
        st.caption("No recent headlines mention this stock.")
        return
    for _, r in df.iterrows():
        c = GREEN if r["label"] == "Positive" else RED if r["label"] == "Negative" else MUTED
        st.markdown(f"<div style='margin:4px 0;font-size:.88rem'><span style='color:{c};font-weight:700'>"
                    f"{r['label']}</span> · <span style='color:{MUTED}'>{r['time']:%d %b %H:%M} · {r['source']}</span>"
                    f"<br><a href='{r['link']}' target='_blank'>{r['title']}</a></div>", unsafe_allow_html=True)


def details_strip(sym: str):
    """Price details above the chart: LTP, day range, previous close, VWAP, volume, 52-week range, F&O futures data."""
    q = engine.cash.quotes.get(sym) or {}
    f = engine.cash.feat.get(sym) or {}
    row = next((r for r in engine.rows if r["symbol"] == sym), None) if sym in engine.stocks else None
    ltp = (row or {}).get("ltp") or q.get("ltp")
    prev = (row or {}).get("prev_close") or q.get("close")
    chg = (ltp / prev - 1) * 100 if ltp and prev else None
    c = GREEN if (chg or 0) > 0 else RED if (chg or 0) < 0 else MUTED

    def n(v, d=2):
        return "—" if v is None or (isinstance(v, float) and pd.isna(v)) or v == 0 else f"{v:,.{d}f}"

    def vol(v):
        return "—" if not v else f"{v / 1e7:.2f} Cr" if v >= 1e7 else f"{v / 1e5:.2f} L" if v >= 1e5 else f"{v:,.0f}"

    items = [("Open", n(q.get("open"))), ("High", n(q.get("high"))), ("Low", n(q.get("low"))),
             ("Prev close", n(prev)), ("VWAP", n(q.get("vwap"))), ("Volume", vol(q.get("volume"))),
             ("52W high", n(f.get("hi52"))), ("52W low", n(f.get("lo52")))]
    if row:
        items += [("Fut LTP", n(row.get("fut_ltp"))), ("Fut OI", vol(row.get("oi"))),
                  ("OI chg", f"{row['oi_chg_pct']:+.2f}%" if row.get("oi_chg_pct") is not None else "—"),
                  ("Lot", f"{row.get('lot') or '—'}")]
    head = (f"<span style='font-size:1.5rem;font-weight:700'>{sym}</span> "
            + (f"<span style='font-size:1.25rem;font-weight:700;color:{c};margin-left:8px'>₹{ltp:,.2f}</span>"
               f"<span style='color:{c};margin-left:8px;font-weight:600'>{ltp - prev:+,.2f} ({chg:+.2f}%)</span>"
               if ltp and prev else "")
            + (" <span class='chip wait' style='margin-left:8px'>F&amp;O</span>" if row else ""))
    grid = "".join(f"<div><div style='font-size:.72rem;opacity:.65'>{k}</div><div style='font-weight:600'>{v}</div></div>"
                   for k, v in items)
    st.markdown(f"<div style='margin:2px 0 8px'>{head}</div>"
                f"<div style='display:grid;grid-template-columns:repeat(auto-fill,minmax(92px,1fr));gap:8px 14px;"
                f"padding:10px 12px;border:1px solid rgba(148,163,184,.2);border-radius:12px;margin-bottom:8px'>{grid}</div>",
                unsafe_allow_html=True)


def chart_block(sym: str, key: str, height: int = 600, tf_default: str = None, details: bool = True,
                news: bool = True):
    """Interactive TradingView-style chart with a timeframe bar. Not auto-refreshed (keeps zoom and drawings);
    press Refresh for the latest candles."""
    from live import ohlc, tvchart
    if details:
        details_strip(sym)
    tfs = list(ohlc.TIMEFRAMES)
    dflt = tf_default or ("15m" if sym in engine.stocks else "1D")
    a, b, c = st.columns([5, 1, 1.2])
    tf = a.segmented_control("Timeframe", tfs, default=dflt, key=f"{key}_tf", label_visibility="collapsed") or dflt
    if b.button("↻", key=f"{key}_refresh", help="Refresh: load the latest candles", use_container_width=True):
        ohlc._cache.pop((sym, tf), None)
    c.link_button("NSE ↗", nse_chart_url(sym, tf), use_container_width=True,
                  help="Open this stock and timeframe on NSE's official chart (charting.nseindia.in) in a new tab")
    with st.spinner("Loading candles…"):
        df = ohlc.candles(engine, sym, tf)
    if df.empty:
        st.info(f"No {tf} candles for {sym} right now. Try another timeframe.")
    else:
        tvchart.render(df, sym, tf, height)
        st.caption("Scroll to zoom, drag to move. Use ƒx Indicators for SMA, EMA, Bollinger, VWAP, Supertrend, RSI "
                   "and MACD. Draw with ╱ Trend and ― H-line. Markers: M0 = MACD line crosses 0, R60 = RSI crosses "
                   "above 60, S0 = signal line crosses 0.")
    if news:
        news_list(sym, 4)


def _close_dialog():
    st.session_state.pop("_dlg_sym", None)


@st.dialog("📈 Chart", width="large", on_dismiss=_close_dialog)
def chart_dialog(sym: str):
    chart_block(sym, "dlg", height=520)
    st.markdown(f"<a href='chart?sym={sym}' target='_self'>Open full-page chart ↗</a>", unsafe_allow_html=True)
