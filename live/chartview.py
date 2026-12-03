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


def _close_dialog():
    st.session_state.pop("_dlg_sym", None)


@st.dialog("📈 Chart", width="large", on_dismiss=_close_dialog)
def chart_dialog(sym: str):
    fno = sym in engine.stocks
    row = next((r for r in engine.rows if r["symbol"] == sym), None) if fno else None
    q = engine.cash.quotes.get(sym) or {}
    ltp = (row or {}).get("ltp") or q.get("ltp")
    chg = (row or {}).get("chg_pct")
    if chg is None and q.get("ltp") and q.get("close"):
        chg = (q["ltp"] / q["close"] - 1) * 100
    c = GREEN if (chg or 0) > 0 else RED if (chg or 0) < 0 else MUTED
    st.markdown(f"### {sym} " + (f"<span style='font-size:1rem;color:{c}'>₹{ltp:,.2f} · {chg:+.2f}%</span>"
                                 if ltp and chg is not None else ""), unsafe_allow_html=True)
    tfs = ["15m", "Daily"] if fno else ["Daily"]
    a, b = st.columns([2, 3])
    tf = a.segmented_control("Timeframe", tfs, default=tfs[0], key="dlg_tf") or tfs[0]
    if tf not in tfs:
        tf = tfs[0]
    dflt = "2D" if tf == "15m" else "6M"
    rng = b.segmented_control("Range", list(ranges(tf)), default=dflt, key=f"dlg_rng_{tf}") or dflt
    fig, msg = figure(sym, tf, rng)
    if fig is None:
        st.info(msg)
    else:
        st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})
        legend_note()
    if not fno:
        st.caption("15-minute candles are kept for F&O stocks only.")
    news_list(sym, 4)
