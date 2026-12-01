"""Market dashboard (Angel One SmartAPI or Zerodha Kite + NSE). Run: streamlit run live/app.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st

from live.config import CFG  # noqa: E402  (loads .env; makes no Streamlit calls)

_SRC = {"angel": "Angel One", "kite": "Zerodha", "demo": "Demo"}.get(CFG.data_source, CFG.data_source)
st.set_page_config(page_title=f"F&O Live · {_SRC}", page_icon="📈", layout="wide")

from live import page_fno, page_indices, page_stocks  # noqa: E402
from live.ui import PAGES, engine, inject_css  # noqa: E402

inject_css()


def refresh() -> int:
    return st.session_state.get("refresh", 5)


def fno():
    page_fno.render(refresh())


def stocks():
    page_stocks.render(refresh())


def indices():
    page_indices.render(refresh())


PAGES["fno"] = st.Page(fno, title="F&O Live", icon="⚡", url_path="fno", default=True)
PAGES["stocks"] = st.Page(stocks, title="Stock Momentum", icon="🚀", url_path="stocks")
PAGES["indices"] = st.Page(indices, title="Index Movers", icon="🧭", url_path="indices")

nav = st.navigation({"Futures & Options": [PAGES["fno"]],
                     "Stocks": [PAGES["stocks"], PAGES["indices"]]}, position="sidebar")
with st.sidebar:
    st.caption(f"Data: **{engine.source_label}**")
    st.select_slider("Refresh every", [2, 3, 5, 10, 15, 30], value=5, format_func=lambda s: f"{s}s", key="refresh")
    st.divider()
nav.run()
