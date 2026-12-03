"""Stock Momentum page: daily momentum scan for index constituents (NIFTY 50/100/500, sectors...)."""
import pandas as pd
import streamlit as st

from live import chartview
from live.ui import AMBER, GREEN, MUTED, RED, card, click_df, color, engine, fmt, header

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


def show(df, key, height=None):
    click_df(style(df), key, hide_index=True, use_container_width=True, column_config=COLCFG,
             **({"height": height} if height else {}))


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
            show(frame([r for r in top if r["score"] > 0][:10])[["Symbol", "LTP", "Chg %", "Score", "View", "RVOL", "Signals"]], "stk_top")
        with s:
            st.markdown("#### 🔴 Weakest momentum")
            show(frame([r for r in top[::-1] if r["score"] < 0][:10])[["Symbol", "LTP", "Chg %", "Score", "View", "RVOL", "Signals"]], "stk_bottom")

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
        show(frame(sel), "stk_all", height=min(38 + 35 * max(len(sel), 1), 640))

    panel(idx, flt, q)

    st.markdown("#### 📈 Daily chart")
    members = cash.members.get(idx, [])
    if members:
        a, b = st.columns([3, 2])
        sym = a.selectbox("Stock", members, key="stk_chart_sym")
        rng = b.segmented_control("Range", list(chartview.DAILY_RANGES), default="6M", key="stk_rng") or "6M"

        @st.fragment(run_every=max(refresh, 10))
        def detail(sym, rng):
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
            fig, msg = chartview.figure(sym, "Daily", rng)
            if fig is None:
                st.caption(msg)
            else:
                st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})
                chartview.legend_note()
            chartview.news_list(sym, 4)

        detail(sym, rng)
