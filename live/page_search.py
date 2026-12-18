"""Search: any NSE stock (F&O or not): price, ranges, Smart Picks status, watchlist star and the chart."""
import streamlit as st

from live import chartview, watchlist
from live.ui import GREEN, MUTED, RED, all_symbols, card, engine, header, quote


def render(refresh: int):
    header("🔎 Search", refresh)
    names = all_symbols()
    if not names:
        st.info("Waiting for the stock list to load…")
        return
    qp = (st.query_params.get("sym") or "").upper()
    if qp in names and st.session_state.get("_search_qp") != qp:
        st.session_state["search_sym"] = qp
    st.session_state["_search_qp"] = qp
    if st.session_state.get("search_sym") not in names:
        st.session_state["search_sym"] = "RELIANCE" if "RELIANCE" in names else names[0]
    c1, c2 = st.columns([5, 1])
    sym = c1.selectbox("Stock", names, key="search_sym", label_visibility="collapsed",
                       help="Type a symbol, e.g. TATA, INFY, HDFC")
    st.query_params["sym"] = sym
    starred = sym in watchlist.load()
    if c2.button("★ Watching" if starred else "☆ Watch", use_container_width=True, key="search_star"):
        watchlist.toggle(sym)
        st.rerun()

    @st.fragment(run_every=max(refresh, 10))
    def info(sym):
        q = quote(sym)
        d = engine.cash.daily.get(sym)
        cq = engine.cash.quotes.get(sym) or {}
        cols = st.columns(5)
        chg = q["chg"]
        cols[0].markdown(card(sym + (" · F&O" if sym in engine.stocks else ""),
                              "—" if not q["ltp"] else f"{q['ltp']:,.2f}",
                              "" if chg is None else f"{chg:+.2f}%", MUTED if chg is None else GREEN if chg >= 0 else RED),
                         unsafe_allow_html=True)
        lo, hi = cq.get("low"), cq.get("high")
        cols[1].markdown(card("Day range", f"{lo:,.2f} – {hi:,.2f}" if lo and hi else "—"), unsafe_allow_html=True)
        if d is not None and len(d) > 20:
            h52, l52 = float(d["High"].iloc[-252:].max()), float(d["Low"].iloc[-252:].min())
            cols[2].markdown(card("52-week range", f"{l52:,.0f} – {h52:,.0f}"), unsafe_allow_html=True)
            av = float(d["Volume"].iloc[-20:].mean())
            vol = cq.get("volume")
            cols[3].markdown(card("Volume vs 20D avg", f"{vol / av:.1f}x" if vol and av else "—"), unsafe_allow_html=True)
        lead = next((r for r in engine.smart.mom_rows if r["symbol"] == sym), None)
        orb = next((r for r in engine.smart.orb_today() if r["symbol"] == sym), None)
        if orb:
            sm = card("Smart Picks", f"Opening-range {'BUY' if orb['side'] == 'LONG' else 'SELL'}",
                      f"{orb['pnl']:+.2f}% · {orb['status']}", GREEN if orb["pnl"] > 0 else RED)
        elif lead:
            sm = card("Momentum rank", f"#{lead['rank']} of {len(engine.smart.mom_rows)}",
                      f"12-1M {lead['mom']:+.0f}% · top {max(1, round(lead['rank'] / len(engine.smart.mom_rows) * 100))}%")
        else:
            sm = card("Smart Picks", "—", "not enough history")
        cols[4].markdown(sm, unsafe_allow_html=True)

    info(sym)
    chartview.chart_block(sym, "search", height=640, fit=True)
