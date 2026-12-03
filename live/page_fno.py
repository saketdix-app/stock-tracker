"""F&O Live page: futures signals (price + 15m MACD + OI)."""
import pandas as pd
import streamlit as st

from live import chartview
from live import tab_picks as tab_picks_mod
from live.indicators import cross_chip, cross_phrase
from live.config import CFG
from live.ui import (AMBER, COLCFG, GREEN, MUTED, RED, card, color, engine, fmt, header, qty, styled, table)


def render(refresh: int):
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
            c1, c2, c3 = st.columns([3, 2, 3])
            sym = c1.selectbox("Stock", names, index=names.index(st.session_state.get("chart_sym", default))
                               if st.session_state.get("chart_sym", default) in names else 0, key="chart_sym")
            ctf = c2.segmented_control("Timeframe", ["15m", "Daily"], default="15m", key="chart_tf") or "15m"
            span = c3.segmented_control("Range", list(chartview.ranges(ctf)), default="2D" if ctf == "15m" else "6M",
                                        key=f"chart_span_{ctf}") or ("2D" if ctf == "15m" else "6M")

            @st.fragment(run_every=refresh)
            def chart_panel(sym, span, ctf):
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
                    cols[2].markdown(card("Signal line (15m)" if engine.settings.get("macd_rule", "today0") == "signal0"
                                          else "MACD (15m)", row["trend"] or "—", cross_txt,
                                          GREEN if row["trend"] == "BULL" else RED if row["trend"] == "BEAR" else MUTED),
                                     unsafe_allow_html=True)
                    sig = row["signal"] or "—"
                    cols[3].markdown(card("Signal", f'<span style="color:{GREEN if sig == "BUY" else RED if sig == "SELL" else MUTED}">{sig}</span>',
                                          f'{row["fut_symbol"]} · lot {row["lot"]}'), unsafe_allow_html=True)
                    p = engine.settings["price_pct"]
                    o = engine.settings["oi_pct"]
                    side = "sell" if (row["chg_pct"] or 0) < 0 else "buy"
                    conds = [(f"Price {'≤ -' if side == 'sell' else '≥ +'}{p:g}%", row[f"price_ok_{side}"]),
                             (cross_chip(engine.settings.get("macd_rule", "today0"), side == "buy"), row[f"macd_ok_{side}"]),
                             (f"OI ≥ +{o:g}%", row["oi_ok"])]
                    lv = float(engine.settings.get("rsi_level", 60))
                    rv = f" ({row['rsi']:.0f})" if row.get("rsi") is not None else ""
                    if engine.settings.get("use_rsi", True):
                        conds.append((f"RSI {'≤' if side == 'sell' else '≥'} {100 - lv if side == 'sell' else lv:g}{rv}",
                                      row.get(f"rsi_ok_{side}")))
                    if engine.settings.get("use_sma", True):
                        conds.append((f"{'Below' if side == 'sell' else 'Above'} SMA 20D"
                                      + (f" ({row['sma20d']:,.1f})" if row.get("sma20d") else ""), row.get(f"sma_ok_{side}")))
                    st.markdown("".join(f'<span class="cond {"ok" if ok else "no"}">{"✓" if ok else "✗"} {t}</span>'
                                        for t, ok in conds), unsafe_allow_html=True)
                fig, msg = chartview.figure(sym, ctf, span)
                if fig is None:
                    st.info(msg)
                    return
                st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})
                chartview.legend_note()
                chartview.news_list(sym, 4)

            chart_panel(sym, span, ctf)


    # ---------------------------------------------------------------- signals
    with tab_sig:
        _st = engine.settings
        _lv = float(_st.get("rsi_level", 60))
        _rsi_b = f", 15m RSI ≥ {_lv:g}" if _st.get("use_rsi", True) else ""
        _rsi_s = f", RSI ≤ {100 - _lv:g}" if _st.get("use_rsi", True) else ""
        _sma_b = ", LTP above SMA 20D" if _st.get("use_sma", True) else ""
        _sma_s = ", LTP below SMA 20D" if _st.get("use_sma", True) else ""
        _rule = _st.get("macd_rule", "today0")
        _mb = "15m " + cross_phrase(_rule, True)
        _ms = cross_phrase(_rule, False)
        st.caption(f"**BUY**: day move ≥ +{_st['price_pct']:g}%, {_mb}" + ("" if _rule == "today0" else f" (within {_st['cross_within']} candles)")
                   + (" and both still above 0" if _rule == "today0" else "") + ", "
                   f"futures OI up ≥ {_st['oi_pct']:g}%{_rsi_b}{_sma_b}.  **SELL**: day move ≤ −{_st['price_pct']:g}%, "
                   f"{_ms}" + (" and both still below 0" if _rule == "today0" else "") + f", OI up ≥ {_st['oi_pct']:g}% (short build-up){_rsi_s}{_sma_s}. "
                   "MACD line = 12 EMA − 26 EMA; signal line = its 9-period EMA. OI = near + next month futures vs previous day. SMA 20D uses today's LTP as the 20th close. "
                   "Change the thresholds or switch RSI / SMA off in the sidebar under ⚙️ Settings.")
        @st.fragment(run_every=refresh)
        def signals_panel():
            rows = engine.rows
            buys = sorted([r for r in rows if r["signal"] == "BUY"], key=lambda r: -(r["chg_pct"] or 0))
            sells = sorted([r for r in rows if r["signal"] == "SELL"], key=lambda r: r["chg_pct"] or 0)
            need = rows[0]["need"] if rows else 3
            near = [r for r in rows if not r["signal"] and max(r["buy_score"], r["sell_score"]) == need - 1]
            k = st.columns(4)
            k[0].markdown(card("BUY signals", f'<span style="color:{GREEN}">{len(buys)}</span>'), unsafe_allow_html=True)
            k[1].markdown(card("SELL signals", f'<span style="color:{RED}">{len(sells)}</span>'), unsafe_allow_html=True)
            k[2].markdown(card(f"{need - 1} of {need} conditions", f'<span style="color:{AMBER}">{len(near)}</span>'),
                          unsafe_allow_html=True)
            k[3].markdown(card("Signals today", len(engine.events)), unsafe_allow_html=True)
            st.write("")
            b, s = st.columns(2)
            with b:
                st.markdown(f"#### 🟢 BUY now")
                df = table(buys, extra=[("rsi", "RSI 15m"), ("sma20d", "SMA 20D")])
                if df.empty:
                    st.caption("No stock meets all BUY conditions right now.")
                else:
                    st.dataframe(styled(df), hide_index=True, use_container_width=True, column_config=COLCFG)
            with s:
                st.markdown(f"#### 🔴 SELL now")
                df = table(sells, extra=[("rsi", "RSI 15m"), ("sma20d", "SMA 20D")])
                if df.empty:
                    st.caption("No stock meets all SELL conditions right now.")
                else:
                    st.dataframe(styled(df), hide_index=True, use_container_width=True, column_config=COLCFG)

            st.markdown("#### 🕒 Signal log (today)")
            if engine.events:
                ev = pd.DataFrame(engine.events[::-1]).rename(columns={
                    "time": "Time", "symbol": "Symbol", "side": "Side", "ltp": "LTP", "chg_pct": "Chg %",
                    "oi_chg_pct": "OI Chg %", "cross_time": "MACD cross", "fut_symbol": "Future", "lot": "Lot"})
                for c in ("LTP", "Chg %", "OI Chg %", "Lot"):
                    ev[c] = pd.to_numeric(ev[c], errors="coerce")
                ev["MACD cross"] = ev["MACD cross"].astype(str).str[5:16]
                st.dataframe(styled(ev), hide_index=True, use_container_width=True, column_config=COLCFG)
            else:
                st.caption("No signals fired yet today. Each one is logged here once, and saved to data/signals_<date>.csv.")

            st.markdown(f"#### 👀 Close to triggering ({need - 1} of {need})")
            if near:
                def mark(r, side):
                    return pd.Series({"Side": side.upper(), "Price": "✅" if r[f"price_ok_{side}"] else "❌",
                                      "MACD": "✅" if r[f"macd_ok_{side}"] else "❌", "OI": "✅" if r["oi_ok"] else "❌",
                                      **({"RSI": "✅" if r.get(f"rsi_ok_{side}") else "❌"} if engine.settings.get("use_rsi", True) else {}),
                                      **({"SMA 20D": "✅" if r.get(f"sma_ok_{side}") else "❌"} if engine.settings.get("use_sma", True) else {})})
                out = []
                for r in near:
                    side = "buy" if r["buy_score"] >= r["sell_score"] else "sell"
                    d = {"Symbol": r["symbol"], "LTP": r["ltp"], "Chg %": r["chg_pct"], "OI Chg %": r["oi_chg_pct"],
                         "RSI 15m": round(r["rsi"], 1) if r.get("rsi") is not None else None}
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
