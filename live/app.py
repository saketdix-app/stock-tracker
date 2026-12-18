"""Stock Market (created by Saket): F&O and stock dashboard (live broker feed + NSE). Run: streamlit run live/app.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st

from live.config import CFG  # noqa: E402  (loads .env; makes no Streamlit calls)

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
st.set_page_config(page_title="Stock Market", page_icon=os.path.join(ASSETS, "icon.svg"), layout="wide")
st.logo(os.path.join(ASSETS, "logo.svg"), icon_image=os.path.join(ASSETS, "icon.svg"), size="large")

from live import page_chart, page_fno, page_indices, page_news, page_scanner, page_smart, page_stocks  # noqa: E402
from live import chartview, sidebar  # noqa: E402
from live.ui import PAGES, inject_css  # noqa: E402

inject_css()


def refresh() -> int:
    return st.session_state.get("refresh", 10)


def fno():
    page_fno.render(refresh())


def smart():
    page_smart.render(refresh())


def stocks():
    page_stocks.render(refresh())


def indices():
    page_indices.render(refresh())


def scanner():
    page_scanner.render(refresh())


def news():
    page_news.render(refresh())


def chart():
    page_chart.render(refresh())


PAGES["smart"] = st.Page(smart, title="Smart Picks", icon="🧠", url_path="smart", default=True)
PAGES["fno"] = st.Page(fno, title="F&O Live", icon="⚡", url_path="fno")
PAGES["stocks"] = st.Page(stocks, title="Stock Momentum", icon="🚀", url_path="stocks")
PAGES["indices"] = st.Page(indices, title="Index Movers", icon="🧭", url_path="indices")
PAGES["scanner"] = st.Page(scanner, title="RSI & MACD Scanner", icon="📈", url_path="scanner")
PAGES["news"] = st.Page(news, title="News", icon="📰", url_path="news")
PAGES["chart"] = st.Page(chart, title="Chart", icon="📈", url_path="chart")

nav = st.navigation({"Futures & Options": [PAGES["smart"], PAGES["fno"]],
                     "Stocks": [PAGES["stocks"], PAGES["scanner"], PAGES["indices"]],
                     "Market": [PAGES["chart"], PAGES["news"]]}, position="sidebar")
sidebar.render(refresh())

# Clicking a stock anywhere opens its chart: tables set _chart_sym, HTML links use ?chart=SYMBOL
# The open stock stays in _dlg_sym until the pop-up is closed, so reruns don't close it.
_qp_sym = st.query_params.get("chart")
if _qp_sym:
    del st.query_params["chart"]
    st.session_state["_dlg_sym"] = _qp_sym.upper()
_new = st.session_state.pop("_chart_sym", None)
if _new:
    st.session_state["_dlg_sym"] = _new.upper()
if st.session_state.get("_dlg_sym"):
    chartview.chart_dialog(st.session_state["_dlg_sym"])
nav.run()
