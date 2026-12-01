"""Stock Momentum page: daily momentum scan for index constituents (NIFTY 50/100/500, sectors...)."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from live.ui import AMBER, GREEN, MUTED, RED, card, color, engine, fmt, header

VIEW_COLOR = {"Strong bullish": GREEN, "Bullish": "#86efac", "Neutral": MUTED,
              "Bearish": "#fca5a5", "Strong bearish": RED, "Check": AMBER}
FILTERS = ["All", "Strong bullish", "Bullish", "Bearish", "Strong bearish", "Breakouts", "52W high", "Volume surge"]

EXPLAIN = """
**Momentum score** runs from **-100 to +100** and adds up seven parts, each capped:

| Part | Weight | Full marks at |
|---|---|---|
| Day change | 20 | ±3% |
| Relative strength vs NIFTY 50 today | 15 | ±2% better/worse than NIFTY |
| Price vs VWAP (today's average traded price) | 15 | ±1% |
| Trend: above 20 EMA, 50 DMA, 200 DMA | 20 | above all three / below all three |
| RSI(14), daily | 10 | RSI 70 / 30 |
| 1-month (20-day) return | 10 | ±10% |
| Where price sits in today's range | 10 | at day high / at day low |

**Views:** Bullish ≥ +25, Bearish ≤ -25. *Strong* also needs **RVOL ≥ 1.2**: today's volume compared with the
20-day average for this time of day. Moves on thin volume reverse more easily.

**Signal tags:** 🚀 20-day breakout (close above the 20-day high), 🔻 20-day breakdown (says "low vol" when RVOL < 1.5),
🏔 new 52-week high, 💪 uptrend (price > 20 EMA > 50 DMA > 200 DMA), 📉 downtrend, 🔥 volume ≥ 2× normal,
⬆/⬇ gap of 2%+ at the open, ⚠ RSI overbought (≥75) or oversold (≤25).

Daily history comes from Yahoo (completed sessions). Today's price, VWAP and volume come live from your broker feed (Angel One or Zerodha Kite).
"""

COLS = {"symbol": "Symbol", "ltp": "LTP", "chg_pct": "Chg %", "score": "Score", "view": "View",
        "rvol": "RVOL", "vwap_pct": "vs VWAP %", "rs_pct": "vs NIFTY %", "rsi": "RSI", "ret20": "1M %",
        "tags": "Signals"}
COLCFG = {
    "LTP": st.column_config.NumberColumn(format="%.2f"),
    "Chg %": st.column_config.NumberColumn(format="%+.2f%%"),
    "Score": st.column_config.NumberColumn(format="%+.0f", help="-100 to +100"),
    "RVOL": st.column_config.NumberColumn(format="%.2fx", help="Volume vs 20-day average, time-adjusted"),
    "vs VWAP %": st.column_config.NumberColumn(format="%+.2f%%"),
    "vs NIFTY %": st.column_config.NumberColumn(format="%+.2f%%"),
    "RSI": st.column_config.NumberColumn(format="%.0f"),
    "1M %": st.column_config.NumberColumn(format="%+.1f%%"),
    "Signals": st.column_config.TextColumn(width="large"),
}


def frame(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=list(COLS.values()))
    return df[list(COLS)].rename(columns=COLS)


def style(df: pd.DataFrame):
    sty = df.style
    fn = getattr(sty, "map", None) or sty.applymap

    def num(v):
        if isinstance(v, (int, float)) and not pd.isna(v):
            return f"color:{GREEN if v > 0 else RED if v < 0 else MUTED};font-weight:600"
        return ""

    cols = [c for c in ("Chg %", "Score", "vs VWAP %", "vs NIFTY %", "1M %") if c in df]
    sty = fn(num, subset=cols)
    if "View" in df:
        sty = fn(lambda v: f"color:{VIEW_COLOR.get(v, MUTED)};font-weight:700", subset=["View"])
    if "RVOL" in df:
        sty = fn(lambda v: "color:#f59e0b;font-weight:700" if isinstance(v, float) and v >= 1.5 else "",
                 subset=["RVOL"])
    return sty


def show(df, height=None):
    st.dataframe(style(df), hide_index=True, use_container_width=True, column_config=COLCFG,
                 **({"height": height} if height else {}))


def daily_chart(sym: str, row: dict) -> go.Figure:
    df = engine.cash.daily.get(sym)
    df = df.copy() if df is not None else pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    q = engine.cash.quotes.get(sym) or {}
    if q.get("ltp"):
        today = pd.Timestamp.now(tz="Asia/Kolkata").normalize()
        if df.index.tz is None and len(df):
            today = today.tz_localize(None)
        df.loc[today] = [q.get("open") or q["ltp"], q.get("high") or q["ltp"], q.get("low") or q["ltp"],
                         q["ltp"], q.get("volume") or 0]
    df.index = pd.to_datetime(df.index).tz_localize(None) if getattr(df.index, "tz", None) else pd.to_datetime(df.index)
    c = df["Close"]
    ema20, dma50, dma200 = c.ewm(span=20, adjust=False).mean(), c.rolling(50).mean(), c.rolling(200).mean()
    d = c.diff()
    rsi = 100 - 100 / (1 + d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
                       / (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean())
    view = df.index[-130:] if len(df) > 130 else df.index
    s = slice(view[0], None) if len(view) else slice(None)
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.62, 0.14, 0.24])
    fig.add_trace(go.Candlestick(x=df.loc[s].index, open=df.loc[s, "Open"], high=df.loc[s, "High"],
                                 low=df.loc[s, "Low"], close=df.loc[s, "Close"], name=sym,
                                 increasing_line_color=GREEN, decreasing_line_color=RED,
                                 increasing_fillcolor=GREEN, decreasing_fillcolor=RED), 1, 1)
    for ser, name, col in ((ema20, "20 EMA", "#38bdf8"), (dma50, "50 DMA", AMBER), (dma200, "200 DMA", "#a78bfa")):
        fig.add_trace(go.Scatter(x=ser.loc[s].index, y=ser.loc[s], name=name, line=dict(color=col, width=1.4)), 1, 1)
    fig.add_trace(go.Bar(x=df.loc[s].index, y=df.loc[s, "Volume"], name="Volume", opacity=0.55,
                         marker_color=[GREEN if cl >= op else RED for op, cl in
                                       zip(df.loc[s, "Open"], df.loc[s, "Close"])]), 2, 1)
    fig.add_trace(go.Scatter(x=rsi.loc[s].index, y=rsi.loc[s], name="RSI 14", line=dict(color="#e2e8f0", width=1.3)),
                  3, 1)
    for lvl in (70, 30):
        fig.add_hline(y=lvl, line=dict(color="rgba(148,163,184,.45)", dash="dot"), row=3, col=1)
    fig.update_layout(template="plotly_dark", height=640, margin=dict(l=10, r=10, t=10, b=10),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", hovermode="x unified",
                      xaxis_rangeslider_visible=False, legend=dict(orientation="h", y=1.03, x=0, font=dict(size=11)))
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])], gridcolor="rgba(148,163,184,.12)")
    fig.update_yaxes(gridcolor="rgba(148,163,184,.12)")
    return fig


def render(refresh: int):
    header("🚀 Stock Momentum", refresh)
    cash = engine.cash
    indices = [n for n in cash.members] or ["NIFTY 50"]
    c1, c2, c3 = st.columns([2, 4, 2])
    idx = c1.selectbox("Index", indices, key="stk_index")
    flt = c2.segmented_control("Show", FILTERS, default="All", key="stk_filter") or "All"
    q = c3.text_input("Search", placeholder="e.g. TATA", key="stk_q")
    with st.expander("ℹ️ How the momentum score and signals work"):
        st.markdown(EXPLAIN)

    @st.fragment(run_every=refresh)
    def panel(idx, flt, q):
        if not cash.members:
            st.info("Loading index constituents…")
            return
        rows = cash.rows(cash.members.get(idx, []))
        scored = [r for r in rows if r["score"] is not None]
        ir = cash.index_row(idx)
        adv = sum(1 for r in rows if (r["chg_pct"] or 0) > 0)
        dec = sum(1 for r in rows if (r["chg_pct"] or 0) < 0)
        n_sb = sum(1 for r in scored if r["view"] == "Strong bullish")
        n_sbr = sum(1 for r in scored if r["view"] == "Strong bearish")
        n_bo = sum(1 for r in scored if "breakout" in r["tags"] and "low vol" not in r["tags"])
        k = st.columns(5)
        k[0].markdown(card(idx, fmt(float(ir["last"])) if ir else "—",
                           fmt(float(ir["percentChange"]), pct=True, sign=True) + " today" if ir else "",
                           color(float(ir["percentChange"])) if ir else MUTED), unsafe_allow_html=True)
        k[1].markdown(card("Breadth", f'<span style="color:{GREEN}">{adv}</span> / <span style="color:{RED}">{dec}</span>',
                           f"advancing / declining of {len(rows)}"), unsafe_allow_html=True)
        k[2].markdown(card("Strong bullish", f'<span style="color:{GREEN}">{n_sb}</span>', "score ≥ 50, RVOL ≥ 1.2"),
                      unsafe_allow_html=True)
        k[3].markdown(card("Strong bearish", f'<span style="color:{RED}">{n_sbr}</span>', "score ≤ -50, RVOL ≥ 1.2"),
                      unsafe_allow_html=True)
        k[4].markdown(card("Volume breakouts", f'<span style="color:{AMBER}">{n_bo}</span>', "20-day high, RVOL ≥ 1.5"),
                      unsafe_allow_html=True)
        if not cash.feat:
            st.caption(f"Daily history: {cash.daily_status}. Trend, RSI and RVOL appear when it finishes (about 30s).")

        st.write("")
        top = sorted(scored, key=lambda r: -r["score"])
        b, s = st.columns(2)
        with b:
            st.markdown("#### 🟢 Strongest momentum")
            show(frame([r for r in top if r["score"] > 0][:10])[["Symbol", "LTP", "Chg %", "Score", "View", "RVOL", "Signals"]])
        with s:
            st.markdown("#### 🔴 Weakest momentum")
            show(frame([r for r in top[::-1] if r["score"] < 0][:10])[["Symbol", "LTP", "Chg %", "Score", "View", "RVOL", "Signals"]])

        sel = rows
        if flt in ("Strong bullish", "Bullish", "Bearish", "Strong bearish"):
            sel = [r for r in rows if r["view"] == flt]
        elif flt == "Breakouts":
            sel = [r for r in rows if "breakout" in r["tags"]]
        elif flt == "52W high":
            sel = [r for r in rows if "52W high" in r["tags"]]
        elif flt == "Volume surge":
            sel = [r for r in rows if (r["rvol"] or 0) >= 2]
        if q:
            sel = [r for r in sel if q.upper() in r["symbol"]]
        sel = sorted(sel, key=lambda r: -(r["score"] if r["score"] is not None else -999))
        st.markdown(f"#### 📋 {idx}: {flt.lower()} ({len(sel)} stocks)")
        show(frame(sel), height=min(38 + 35 * max(len(sel), 1), 640))

    panel(idx, flt, q)

    st.markdown("#### 📈 Daily chart")
    members = cash.members.get(idx, [])
    if members:
        sym = st.selectbox("Stock", members, key="stk_chart_sym")

        @st.fragment(run_every=max(refresh, 10))
        def detail(sym):
            row = next(iter(cash.rows([sym])), {})
            if row.get("score") is not None:
                cc = st.columns(5)
                cc[0].markdown(card("LTP", fmt(row["ltp"]), fmt(row["chg_pct"], pct=True, sign=True), color(row["chg_pct"])),
                               unsafe_allow_html=True)
                cc[1].markdown(card("Score", f'<span style="color:{VIEW_COLOR.get(row["view"], MUTED)}">{row["score"]:+.0f}</span>',
                                    row["view"]), unsafe_allow_html=True)
                cc[2].markdown(card("RVOL", fmt(row["rvol"]) + "x" if row["rvol"] else "—", "vs 20-day avg"),
                               unsafe_allow_html=True)
                cc[3].markdown(card("RSI 14", fmt(row["rsi"], 0), f'1M {fmt(row["ret20"], 1, pct=True, sign=True)}'),
                               unsafe_allow_html=True)
                cc[4].markdown(card("vs VWAP", fmt(row["vwap_pct"], pct=True, sign=True),
                                    f'vs NIFTY {fmt(row["rs_pct"], pct=True, sign=True)}', color(row["vwap_pct"])),
                               unsafe_allow_html=True)
                if row["tags"]:
                    st.markdown("".join(f'<span class="tag">{t}</span>' for t in row["tags"].split("  ")),
                                unsafe_allow_html=True)
            if sym in cash.daily:
                st.plotly_chart(daily_chart(sym, row), use_container_width=True, config={"displaylogo": False})
            else:
                st.caption("Daily history not loaded yet for this stock.")

        detail(sym)
