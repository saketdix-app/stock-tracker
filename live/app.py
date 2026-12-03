"""Market dashboard (Angel One SmartAPI or Zerodha Kite + NSE). Run: streamlit run live/app.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st

from live.config import CFG  # noqa: E402  (loads .env; makes no Streamlit calls)

_SRC = {"angel": "Angel One", "kite": "Zerodha", "demo": "Demo"}.get(CFG.data_source, CFG.data_source)
st.set_page_config(page_title=f"F&O Live · {_SRC}", page_icon="📈", layout="wide")

from live import page_fno, page_indices, page_news, page_scanner, page_stocks  # noqa: E402
from live import sidebar  # noqa: E402
from live.ui import PAGES, inject_css  # noqa: E402

inject_css()


def refresh() -> int:
    return st.session_state.get("refresh", 10)


def fno():
    page_fno.render(refresh())


def stocks():
    page_stocks.render(refresh())


def indices():
    page_indices.render(refresh())


def scanner():
    page_scanner.render(refresh())


def news():
    page_news.render(refresh())


PAGES["fno"] = st.Page(fno, title="F&O Live", icon="⚡", url_path="fno", default=True)
PAGES["stocks"] = st.Page(stocks, title="Stock Momentum", icon="🚀", url_path="stocks")
PAGES["indices"] = st.Page(indices, title="Index Movers", icon="🧭", url_path="indices")
PAGES["scanner"] = st.Page(scanner, title="RSI & MACD Scanner", icon="📈", url_path="scanner")
PAGES["news"] = st.Page(news, title="News", icon="📰", url_path="news")

nav = st.navigation({"Futures & Options": [PAGES["fno"]],
                     "Stocks": [PAGES["stocks"], PAGES["scanner"], PAGES["indices"]],
                     "Market": [PAGES["news"]]}, position="sidebar")
sidebar.render(refresh())
nav.run()
