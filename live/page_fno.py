"""F&O Live page: futures signals (price + 15m MACD + OI)."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from live import tab_picks as tab_picks_mod
from live.config import CFG
from live.ui import (AMBER, COLCFG, GREEN, MUTED, RED, card, color, engine, fmt, header, qty, styled, table)


def build_chart(df: pd.DataFrame, name: str) -> go.Figure:
    df = df.copy()
    df.index = df.index.tz_localize(None)
    has_macd = "macd" in df
    hist = df["hist"] if has_macd else None
    fig = make_subplots(rows=3 if has_macd else 2, cols=1, shared_xaxes=True, vertical_spacing=0.03,
                        row_heights=[0.6, 0.14, 0.26] if has_macd else [0.8, 0.2])
    fig.add_trace(go.Candlestick(x=df.index, open=df.open, high=df.high, low=df.low, close=df.close, name=name,
                                 increasing_line_color=GREEN, decreasing_line_color=RED,
                                 increasing_fillcolor=GREEN, decreasing_fillcolor=RED), 1, 1)
    vol_colors = [GREEN if c >= o else RED for o, c in zip(df.open, df.close)]
    fig.add_trace(go.Bar(x=df.index, y=df.volume, marker_color=vol_colors, opacity=0.55, name="Volume"), 2, 1)
    if has_macd:
        fig.add_trace(go.Bar(x=df.index, y=hist, name="Histogram", opacity=0.6,
                             marker_color=[GREEN if h >= 0 else RED for h in hist]), 3, 1)
        fig.add_trace(go.Scatter(x=df.index, y=df["macd"], name="MACD", line=dict(color="#38bdf8", width=1.6)), 3, 1)
        fig.add_trace(go.Scatter(x=df.index, y=df["signal"], name="Signal", line=dict(color=AMBER, width=1.4)), 3, 1)
        h = hist
        up = df[(h.shift(1) <= 0) & (h > 0)]
        dn = df[(h.shift(1) >= 0) & (h < 0)]
        fig.add_trace(go.Scatter(x=up.index, y=up.low * 0.997, mode="markers", name="MACD bull cross",
                                 marker=dict(symbol="triangle-up", size=11, color=GREEN)), 1, 1)
        fig.add_trace(go.Scatter(x=dn.index, y=dn.high * 1.003, mode="markers", name="MACD bear cross",
                                 marker=dict(symbol="triangle-down", size=11, color=RED)), 1, 1)
    fig.update_layout(template="plotly_dark", height=720, margin=dict(l=10, r=10, t=10, b=10),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      xaxis_rangeslider_visible=False, showlegend=True, hovermode="x unified",
                      legend=dict(orientation="h", y=1.02, x=0, font=dict(size=11)))
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"]), dict(bounds=[15.5, 9.25], pattern="hour")],
                     gridcolor="rgba(148,163,184,.12)")
    fig.update_yaxes(gridcolor="rgba(148,163,184,.12)")
    return fig


def render(refresh: int):
    with st.sidebar:
        st.subheader("F&O signal rules")
        engine.settings["price_pct"] = st.number_input("Price change ≥ (%)", 0.1, 20.0,
                                                       float(engine.settings["price_pct"]), 0.1)
        engine.settings["oi_pct"] = st.number_input("Futures OI increase ≥ (%)", 0.1, 100.0,
                                                    float(engine.settings["oi_pct"]), 0.5)
        engine.settings["cross_within"] = st.slider("MACD crossed signal within last N candles (15m)", 1, 8,
                                                    int(engine.settings["cross_within"]))
        st.caption("BUY: price up ≥ X%, MACD crosses **above** signal, OI up ≥ Y%.  \n"
                   "SELL: price down ≥ X%, MACD crosses **below** signal, OI up ≥ Y% (short build-up).  \n"
                   "OI = near + next month futures combined, vs previous day.")
        st.caption("Signals only. No orders are placed.")

    header("⚡ F&O Live", refresh)
    tab_picks, tab_chart, tab_sig, tab_watch, tab_status = st.tabs(
        ["🎯 Trade Picks", "📊 Charts", "⚡ F&O Signals", "📋 Market Watch", "⚙️ Status"])
    with tab_picks:
        tab_picks_mod.render(refresh)


    # ---------------------------------------------------------------- charts


    with tab_chart:
        names = sorted(engine.stocks)
        if not names:
            st.info("Waiting for instruments to load…")
        else:
            signals = [r["symbol"] for r in engine.rows if r["signal"]]
            default = signals[0] if signals else ("RELIANCE" if "RELIANCE" in names else names[0])
            c1, c2 = st.columns([3, 2])
            sym = c1.selectbox("Stock", names, index=names.index(st.session_state.get("chart_sym", default))
                               if st.session_state.get("chart_sym", default) in names else 0, key="chart_sym")
            span = c2.segmented_control("Range", ["1D", "2D", "5D", "All"], default="2D", key="chart_span") \
                if hasattr(st, "segmented_control") else c2.radio("Range", ["1D", "2D", "5D", "All"], 1, horizontal=True)

            @st.fragment(run_every=refresh)
            def chart_panel(sym, span):
                row = next((r for r in engine.rows if r["symbol"] == sym), None)
                if row:
                    cols = st.columns(4)
                    cols[0].markdown(card("LTP", fmt(row["ltp"]), fmt(row["chg_pct"], pct=True, sign=True) + " today",
                                          color(row["chg_pct"])), unsafe_allow_html=True)
                    cols[1].markdown(card("Futures OI", qty(row["oi"]),
                                          fmt(row["oi_chg_pct"], pct=True, sign=True) + " vs prev day",
                                          color(row["oi_chg_pct"])), unsafe_allow_html=True)
                    ct = row["cross_time"]
                    cross_txt = f"{row['cross']} cross {ct:%H:%M}" if row["cross"] else "no recent cross"
                    cols[2].markdown(card("MACD (15m)", row["trend"] or "—", cross_txt,
                                          GREEN if row["trend"] == "BULL" else RED if row["trend"] == "BEAR" else MUTED),
                                     unsafe_allow_html=True)
                    sig = row["signal"] or "—"
                    cols[3].markdown(card("Signal", f'<span style="color:{GREEN if sig == "BUY" else RED if sig == "SELL" else MUTED}">{sig}</span>',
                                          f'{row["fut_symbol"]} · lot {row["lot"]}'), unsafe_allow_html=True)
                    p = engine.settings["price_pct"]
                    o = engine.settings["oi_pct"]
                    side = "sell" if (row["chg_pct"] or 0) < 0 else "buy"
                    conds = [(f"Price {'≤ -' if side == 'sell' else '≥ +'}{p:g}%", row[f"price_ok_{side}"]),
                             (f"MACD {'bear' if side == 'sell' else 'bull'} cross", row[f"macd_ok_{side}"]),
                             (f"OI ≥ +{o:g}%", row["oi_ok"])]
                    st.markdown("".join(f'<span class="cond {"ok" if ok else "no"}">{"✓" if ok else "✗"} {t}</span>'
                                        for t, ok in conds), unsafe_allow_html=True)
                df = engine.chart_frame(sym)
                if df.empty:
                    st.info("Candles are still loading for this stock…")
                    return
                days = {"1D": 1, "2D": 2, "5D": 5}.get(span or "2D")
                if days:
                    keep = sorted({t.date() for t in df.index})[-days:]
                    df = df[[t.date() in keep for t in df.index]]
                st.plotly_chart(build_chart(df, sym), use_container_width=True, config={"displaylogo": False})

            chart_panel(sym, span)


    # ---------------------------------------------------------------- signals
    with tab_sig:
        @st.fragment(run_every=refresh)
        def signals_panel():
            rows = engine.rows
            buys = sorted([r for r in rows if r["signal"] == "BUY"], key=lambda r: -(r["chg_pct"] or 0))
            sells = sorted([r for r in rows if r["signal"] == "SELL"], key=lambda r: r["chg_pct"] or 0)
            near = [r for r in rows if not r["signal"] and max(r["buy_score"], r["sell_score"]) == 2]
            k = st.columns(4)
            k[0].markdown(card("BUY signals", f'<span style="color:{GREEN}">{len(buys)}</span>'), unsafe_allow_html=True)
            k[1].markdown(card("SELL signals", f'<span style="color:{RED}">{len(sells)}</span>'), unsafe_allow_html=True)
            k[2].markdown(card("2 of 3 conditions", f'<span style="color:{AMBER}">{len(near)}</span>'),
                          unsafe_allow_html=True)
            k[3].markdown(card("Signals today", len(engine.events)), unsafe_allow_html=True)
            st.write("")
            b, s = st.columns(2)
            with b:
                st.markdown(f"#### 🟢 BUY now")
                df = table(buys)
                if df.empty:
                    st.caption("No stock meets all three BUY conditions right now.")
                else:
                    st.dataframe(styled(df), hide_index=True, use_container_width=True, column_config=COLCFG)
            with s:
                st.markdown(f"#### 🔴 SELL now")
                df = table(sells)
                if df.empty:
                    st.caption("No stock meets all three SELL conditions right now.")
                else:
                    st.dataframe(styled(df), hide_index=True, use_container_width=True, column_config=COLCFG)

            st.markdown("#### 🕒 Signal log (today)")
            if engine.events:
                ev = pd.DataFrame(engine.events[::-1]).rename(columns={
                    "time": "Time", "symbol": "Symbol", "side": "Side", "ltp": "LTP", "chg_pct": "Chg %",
                    "oi_chg_pct": "OI Chg %", "cross_time": "MACD cross", "fut_symbol": "Future", "lot": "Lot"})
                for c in ("LTP", "Chg %", "OI Chg %"):
                    ev[c] = pd.to_numeric(ev[c], errors="coerce")
                ev["MACD cross"] = ev["MACD cross"].astype(str).str[5:16]
                st.dataframe(styled(ev), hide_index=True, use_container_width=True, column_config=COLCFG)
            else:
                st.caption("No signals fired yet today. Each one is logged here once, and saved to data/signals_<date>.csv.")

            st.markdown("#### 👀 Close to triggering (2 of 3)")
            if near:
                def mark(r, side):
                    return pd.Series({"Side": side.upper(), "Price": "✅" if r[f"price_ok_{side}"] else "❌",
                                      "MACD": "✅" if r[f"macd_ok_{side}"] else "❌", "OI": "✅" if r["oi_ok"] else "❌"})
                out = []
                for r in near:
                    side = "buy" if r["buy_score"] >= r["sell_score"] else "sell"
                    d = {"Symbol": r["symbol"], "LTP": r["ltp"], "Chg %": r["chg_pct"], "OI Chg %": r["oi_chg_pct"]}
                    d.update(mark(r, side).to_dict())
                    out.append(d)
                ndf = pd.DataFrame(out).sort_values("Chg %", key=lambda x: -x.abs())
                st.dataframe(styled(ndf), hide_index=True, use_container_width=True, column_config=COLCFG)
            else:
                st.caption("Nothing is two conditions in yet.")

        signals_panel()


    # ---------------------------------------------------------------- market watch
    with tab_watch:
        c1, c2 = st.columns([2, 3])
        q = c1.text_input("Search", placeholder="e.g. BANK, TATA", key="watch_q")
        only = c2.segmented_control("Show", ["All", "Gainers", "Losers", "OI up"], default="All", key="watch_only") \
            if hasattr(st, "segmented_control") else c2.radio("Show", ["All", "Gainers", "Losers", "OI up"], horizontal=True)

        @st.fragment(run_every=refresh)
        def watch_panel(q, only):
            rows = engine.rows
            if q:
                rows = [r for r in rows if q.upper() in r["symbol"]]
            if only == "Gainers":
                rows = [r for r in rows if (r["chg_pct"] or 0) > 0]
            elif only == "Losers":
                rows = [r for r in rows if (r["chg_pct"] or 0) < 0]
            elif only == "OI up":
                rows = [r for r in rows if (r["oi_chg_pct"] or 0) > 0]
            rows = sorted(rows, key=lambda r: -abs(r["chg_pct"] or 0))
            df = table(rows, extra=[("volume", "Volume"), ("oi", "Fut OI"), ("trend", "Trend"), ("signal", "Signal"),
                                      ("note", "Note")])
            st.caption(f"{len(df)} stocks · sorted by size of today's move")
            st.dataframe(styled(df), hide_index=True, use_container_width=True, height=640, column_config=COLCFG)

        watch_panel(q, only)


    # ---------------------------------------------------------------- status
    with tab_status:
        @st.fragment(run_every=refresh)
        def status_panel():
            c = st.columns(4)
            c[0].markdown(card("Engine", engine.status), unsafe_allow_html=True)
            c[1].markdown(card("Data source", engine.source_label), unsafe_allow_html=True)
            c[2].markdown(card("Live feed", engine.ws_status), unsafe_allow_html=True)
            c[3].markdown(card("Ticks received", f"{engine.ticks:,}"), unsafe_allow_html=True)
            p = engine.progress
            if p["total"]:
                st.progress(p["done"] / p["total"], text=f'{p["step"]}: {p["done"]}/{p["total"]}')
            if engine.mode != "demo" and CFG.missing_credentials:
                st.warning("Add these to your .env file, then restart: " + ", ".join(CFG.missing_credentials))
            with_oi = sum(1 for r in engine.rows if r["oi_chg_pct"] is not None)
            with_macd = sum(1 for r in engine.rows if r["trend"])
            src = pd.Series([s.candle_src or "none" for s in engine.stocks.values()]).value_counts().to_dict()
            st.markdown(f"- Stocks with OI change: **{with_oi}/{len(engine.rows)}**  \n"
                        f"- Stocks with MACD ready: **{with_macd}/{len(engine.rows)}**  \n"
                        f"- Candle source: **{', '.join(f'{k} {v}' for k, v in src.items())}**  \n"
                        f"- Previous-day OI source: **{engine.prev_oi_source or '—'}**  \n"
                        f"- Data folder: `{CFG.data_dir}`")
            st.markdown("#### Recent errors")
            if engine.errors:
                st.code("\n".join(list(engine.errors)[:20]), language=None)
            else:
                st.caption("None")

        status_panel()
