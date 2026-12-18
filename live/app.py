"""Stock Market (created by Saket): F&O and stock dashboard (live broker feed + NSE). Run: streamlit run live/app.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st

from live.config import CFG  # noqa: E402  (loads .env; makes no Streamlit calls)

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
st.set_page_config(page_title="Stock Market", page_icon=os.path.join(ASSETS, "icon.svg"), layout="wide")
st.logo(os.path.join(ASSETS, "logo.svg"), icon_image=os.path.join(ASSETS, "icon.svg"), size="large")

from live import page_fno, page_home, page_indices, page_news, page_scanner, page_search, page_settings, page_smart, page_stocks  # noqa: E402
from live import chartview, sidebar  # noqa: E402
from live.ui import PAGES, inject_css  # noqa: E402

inject_css()
import uuid  # noqa: E402
st.session_state["_run_id"] = uuid.uuid4().hex  # one page header per run (pages can show other pages inside them)


def refresh() -> int:
    return st.session_state.get("refresh", 10)


def home():
    page_home.render(refresh())


def fno():
    page_fno.render(refresh())


def smart():
    page_smart.render(refresh())


def stocks():
    from live.ui import header
    header("📊 Stocks", refresh())
    view = st.segmented_control("View", ["Momentum", "RSI & MACD Scanner"], default="Momentum", key="stocks_view",
                                label_visibility="collapsed") or "Momentum"
    (page_stocks if view == "Momentum" else page_scanner).render(refresh())


def search():
    page_search.render(refresh())


def momentum():
    page_indices.render(refresh())


def news():
    page_news.render(refresh())


def settings():
    page_settings.render(refresh())


PAGES["home"] = st.Page(home, title="Home", icon="🏠", url_path="home", default=True)
PAGES["smart"] = st.Page(smart, title="Smart", icon="🧠", url_path="smart")
PAGES["fno"] = st.Page(fno, title="F&O", icon="⚡", url_path="fno")
PAGES["stocks"] = st.Page(stocks, title="Stocks", icon="📊", url_path="stocks")
PAGES["search"] = st.Page(search, title="Search", icon="🔎", url_path="search")
PAGES["momentum"] = st.Page(momentum, title="Momentum", icon="🧭", url_path="indices")
PAGES["news"] = st.Page(news, title="News", icon="📰", url_path="news")
PAGES["settings"] = st.Page(settings, title="Settings", icon="⚙️", url_path="settings")

nav = st.navigation(list(PAGES.values()), position="top")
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
