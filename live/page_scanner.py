"""RSI & MACD Scanner page: RSI crossing above 60 and the MACD signal line crossing 0, F&O and other stocks."""
import pandas as pd
import streamlit as st

from live import chartview
from live.scan import __doc__ as SCAN_DOC
from live.ui import AMBER, GREEN, MUTED, RED, card, click_df, engine, header

SETUP_COLOR = {"Both": GREEN, "RSI 60": "#a78bfa", "MACD 0": AMBER, "": MUTED}


def render(refresh: int):
    header("📈 RSI & MACD Scanner", refresh)
    cash = engine.cash
    c1, c2, c3, c4 = st.columns([2, 3, 2, 2])
    tf = c1.segmented_control("Timeframe", ["Daily", "15m"], default="Daily", key="sc_tf") or "Daily"
    unis = ["All stocks", "F&O stocks", "Non-F&O stocks"] + list(cash.members)
    uni = c2.selectbox("Universe", unis, key="sc_uni", disabled=tf == "15m",
                       help="15m candles exist for F&O stocks only")
    within = c3.slider("Cross within last N candles", 1, 10, 3, key="sc_within")
    trend = c4.toggle("Only above SMA 20D & 50D", value=False, key="sc_trend")
    show = st.segmented_control("Show", ["Both", "RSI 60", "MACD 0", "Any signal", "Everything"],
                                default="Any signal", key="sc_show") or "Any signal"
    with st.expander("How the scanner works"):
        st.code(SCAN_DOC.strip(), language=None)

    @st.fragment(run_every=max(refresh, 30))
    def body(tf, uni, within, trend, show):
        if not cash.daily and tf == "Daily":
            st.info(f"Loading daily history… ({cash.daily_status})")
            return
        rows, at = engine.scanner.get(tf, within)
        if tf == "Daily":
            if uni == "F&O stocks":
                rows = [r for r in rows if r["fno"]]
            elif uni == "Non-F&O stocks":
                rows = [r for r in rows if not r["fno"]]
            elif uni in cash.members:
                m = set(cash.members[uni])
                rows = [r for r in rows if r["symbol"] in m]
        if trend:
            rows = [r for r in rows if r["above_smas"]]
        counts = {k: sum(r["setup"] == k for r in rows) for k in ("Both", "RSI 60", "MACD 0")}
        k = st.columns(4)
        k[0].markdown(card("Both signals", f"<span style='color:{GREEN}'>{counts['Both']}</span>",
                           "RSI ↑ 60 and Signal ↑ 0"), unsafe_allow_html=True)
        k[1].markdown(card("RSI ↑ 60 only", f"<span style='color:#a78bfa'>{counts['RSI 60']}</span>"),
                      unsafe_allow_html=True)
        k[2].markdown(card("Signal ↑ 0 only", f"<span style='color:{AMBER}'>{counts['MACD 0']}</span>"),
                      unsafe_allow_html=True)
        k[3].markdown(card("Scanned", f"{len(rows)}", f"{tf} · {pd.Timestamp(at, unit='s', tz='UTC').tz_convert('Asia/Kolkata'):%H:%M:%S}"),
                      unsafe_allow_html=True)
        if show == "Any signal":
            rows = [r for r in rows if r["setup"]]
        elif show != "Everything":
            rows = [r for r in rows if r["setup"] == show]
        if not rows:
            st.info("No stock matches right now. Try a wider window (N candles) or **Everything**.")
            return
        df = pd.DataFrame(rows)
        t = pd.DataFrame({
            "Setup": df["setup"].replace("", "—"), "Symbol": df["symbol"], "F&O": df["fno"].map({True: "✓", False: ""}),
            "LTP": df["ltp"], "Chg %": df["chg_pct"], "RSI": df["rsi"], "RSI↑60 ago": df["rsi_ago"],
            "Signal": df["signal"], "Signal↑0 ago": df["sig_ago"], "MACD↑0 ago": df["macd0_ago"],
            "SMA 20D": df["sma20"], "SMA 50D": df["sma50"],
            "Above SMAs": df["above_smas"].map({True: "✓", False: ""}),
            "20>50": df["sma_trend"].map({True: "✓", False: ""}),
        })
        sty = t.style
        fn = getattr(sty, "map", None) or sty.applymap
        sty = fn(lambda v: f"color:{SETUP_COLOR.get(v if v != '—' else '', MUTED)};font-weight:700", subset=["Setup"])
        sty = fn(lambda v: f"color:{GREEN if v > 0 else RED if v < 0 else MUTED};font-weight:600"
                 if isinstance(v, float) and not pd.isna(v) else "", subset=["Chg %"])
        click_df(sty, "sc_table", hide_index=True, use_container_width=True, height=min(38 + 35 * len(t), 520), column_config={
            "LTP": st.column_config.NumberColumn(format="%.2f"),
            "Chg %": st.column_config.NumberColumn(format="%+.2f%%"),
            "RSI": st.column_config.ProgressColumn(format="%.0f", min_value=0, max_value=100),
            "RSI↑60 ago": st.column_config.NumberColumn(format="%d", help="Candles since RSI crossed above 60 (0 = this candle)"),
            "Signal": st.column_config.NumberColumn(format="%.2f", help="MACD signal line value"),
            "Signal↑0 ago": st.column_config.NumberColumn(format="%d", help="Candles since the signal line crossed above 0"),
            "MACD↑0 ago": st.column_config.NumberColumn(format="%d", help="Candles since the MACD line crossed above 0"),
            "SMA 20D": st.column_config.NumberColumn(format="%.2f"),
            "SMA 50D": st.column_config.NumberColumn(format="%.2f"),
        })
        st.caption("Screening only, not a recommendation to buy or sell. Daily candles include today's live bar, "
                   "so a cross can still undo itself before the close.")

    body(tf, uni, within, trend, show)

    st.markdown("#### 📊 Chart")

    @st.fragment(run_every=max(refresh, 15))
    def chart_section(tf, within):
        # A fragment of its own, so it appears as soon as the data has loaded and keeps refreshing.
        rows, _ = engine.scanner.get(tf, within)
        names = [r["symbol"] for r in rows if r["setup"]] or [r["symbol"] for r in rows]
        if not names:
            st.info("The chart appears here once the scan has data.")
            return
        a, b, c = st.columns([3, 2, 2])
        sym = a.selectbox("Stock", names, key="sc_sym")
        ctf = b.segmented_control("Chart", ["Daily", "15m"], default=tf, key="sc_ctf") or tf
        rng = c.segmented_control("Range", list(chartview.ranges(ctf)), default="6M" if ctf == "Daily" else "2D",
                                  key=f"sc_rng_{ctf}") or ("6M" if ctf == "Daily" else "2D")
        fig, msg = chartview.figure(sym, ctf, rng)
        if fig is None:
            st.info(msg)
        else:
            st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})
            chartview.legend_note()
        chartview.news_list(sym)

    chart_section(tf, within)
