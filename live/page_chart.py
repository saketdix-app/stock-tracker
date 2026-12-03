"""Full-page chart for any stock (F&O or not), any timeframe."""
import streamlit as st

from live import chartview
from live.ui import engine, header


def render(refresh: int):
    header("📈 Chart", refresh)
    names = sorted(set(engine.cash.symbols) | set(engine.stocks))
    if not names:
        st.info("Waiting for the stock list to load…")
        return
    qp = (st.query_params.get("sym") or "").upper()
    if qp in names and st.session_state.get("_chart_page_qp") != qp:
        st.session_state["chart_page_sym"] = qp
    st.session_state["_chart_page_qp"] = qp
    if st.session_state.get("chart_page_sym") not in names:
        st.session_state["chart_page_sym"] = "RELIANCE" if "RELIANCE" in names else names[0]
    sym = st.selectbox("Stock", names, key="chart_page_sym")
    st.query_params["sym"] = sym
    chartview.chart_block(sym, "page", height=760, fit=True)
