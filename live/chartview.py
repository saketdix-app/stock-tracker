"""Render one stock's chart (daily or 15m) with SMA 20/50, RSI 60 and MACD zero-cross markers, plus its news."""
import pandas as pd
import streamlit as st

from live.charts import add_indicators, chart, daily_frame, daily_sma_steps
from live.ui import GREEN, MUTED, RED, engine

DAILY_RANGES = {"3M": 63, "6M": 126, "1Y": 252, "All": None}
INTRADAY_RANGES = {"1D": 1, "2D": 2, "5D": 5, "All": None}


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
