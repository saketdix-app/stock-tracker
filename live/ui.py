"""Shared UI pieces: theme, engine singleton, formatting helpers, page header."""
import pandas as pd
import streamlit as st
from pandas.io.formats.style import Styler

from live.engine import Engine

GREEN, RED, AMBER, MUTED = "#22c55e", "#ef4444", "#f59e0b", "#94a3b8"
PAGES = {}  # filled by app.py: name -> st.Page, for st.switch_page


def inject_css():
    st.markdown("""
    <style>
    .block-container {padding-top: 1.2rem; padding-bottom: 2rem;}
    .topbar {display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; margin-bottom:.4rem}
    .topbar h1 {font-size:1.6rem; margin:0}
    .chip {display:inline-block; padding:3px 10px; border-radius:999px; font-size:.78rem; font-weight:600;
           border:1px solid rgba(148,163,184,.35); margin-right:6px}
    .chip.live {background:rgba(34,197,94,.15); color:#22c55e; border-color:rgba(34,197,94,.5)}
    .chip.demo {background:rgba(245,158,11,.15); color:#f59e0b; border-color:rgba(245,158,11,.5)}
    .chip.err {background:rgba(239,68,68,.15); color:#ef4444; border-color:rgba(239,68,68,.5)}
    .chip.wait {background:rgba(148,163,184,.12); color:inherit; opacity:.9}
    .card {border:1px solid rgba(148,163,184,.22); border-radius:12px; padding:12px 14px; background:rgba(148,163,184,.05)}
    .card .lbl {font-size:.72rem; color:#94a3b8; text-transform:uppercase; letter-spacing:.04em; white-space:nowrap; overflow:hidden; text-overflow:ellipsis}
    .card .val {font-size:clamp(1rem, 1.5vw, 1.45rem); font-weight:700; margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis}
    .card .sub {font-size:.85rem; margin-top:2px}
    /* signal cards (Smart, Home) */
    .scard {border:1px solid rgba(148,163,184,.22); border-radius:14px; padding:12px 14px; margin-bottom:12px;
            background:rgba(148,163,184,.05)}
    .scard .top {display:flex; align-items:center; gap:8px; flex-wrap:wrap}
    .scard .sym {font-size:1.05rem; font-weight:700}
    .scard .res {margin-left:auto; font-weight:700}
    .scard .kv {display:grid; grid-template-columns:repeat(4, 1fr); gap:4px 10px; margin-top:8px}
    .scard .kv div {font-size:.72rem; color:#94a3b8} .scard .kv b {display:block; font-size:.92rem; color:inherit}
    .scard .foot {font-size:.78rem; color:#94a3b8; margin-top:6px}
    .pill {display:inline-block; padding:2px 8px; border-radius:6px; font-size:.72rem; font-weight:700}
    .pill.buy {background:#16a34a; color:#fff} .pill.sell {background:#dc2626; color:#fff}
    .pill.info {background:rgba(59,130,246,.15); color:#3b82f6} .pill.mut {background:rgba(148,163,184,.15); color:#94a3b8}
    /* watchlist panel (sidebar) */
    .wl {display:flex; justify-content:space-between; align-items:baseline; padding:6px 2px;
         border-bottom:1px solid rgba(148,163,184,.14); font-size:.86rem}
    .wl .n {font-weight:600} .wl .p {text-align:right} .wl .c {font-size:.74rem; display:block}
    .idx {display:grid; grid-template-columns:1fr 1fr; gap:6px; margin-bottom:6px}
    .idx div {border:1px solid rgba(148,163,184,.2); border-radius:8px; padding:5px 7px; font-size:.72rem; color:#94a3b8}
    .idx b {display:block; font-size:.86rem; color:var(--text-color, inherit)}
    .cond {display:inline-block; padding:4px 10px; border-radius:8px; margin:2px 4px 2px 0; font-size:.82rem; font-weight:600}
    .cond.ok {background:rgba(34,197,94,.16); color:#22c55e}
    .cond.no {background:rgba(148,163,184,.12); color:#94a3b8}
    .banner {padding:10px 14px; border-radius:10px; margin:.3rem 0 .8rem; font-weight:600}
    .banner.demo {background:rgba(245,158,11,.14); color:#f59e0b; border:1px solid rgba(245,158,11,.45)}
    </style>
    """, unsafe_allow_html=True)
    st.markdown("""<style>
    .tag {display:inline-block; padding:2px 8px; border-radius:6px; font-size:.75rem; margin:1px 3px 1px 0;
          background:rgba(148,163,184,.12)}
    .explain {font-size:.88rem; opacity:.85}
    a.stk {color:inherit; text-decoration:none} a.stk:hover {text-decoration:underline}
    /* pills / segmented controls: wrap onto a second line instead of hiding options behind a sideways scroll */
    [data-testid="stButtonGroup"] div:has(> button) {flex-wrap:wrap !important; overflow:visible !important; row-gap:4px}
    </style>""", unsafe_allow_html=True)


@st.cache_resource
def get_engine() -> Engine:
    e = Engine()
    e.start()
    return e


engine = get_engine()


# ---------------------------------------------------------------- helpers
def fmt(v, nd=2, pct=False, sign=False):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    s = f"{v:+,.{nd}f}" if sign else f"{v:,.{nd}f}"
    return s + ("%" if pct else "")


def qty(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    return f"{v / 1e7:.2f} Cr" if v >= 1e7 else f"{v / 1e5:.2f} L" if v >= 1e5 else f"{v:,.0f}"


def color(v):
    if v is None or pd.isna(v):
        return MUTED
    return GREEN if v > 0 else RED if v < 0 else MUTED


def card(label, value, sub="", sub_color=MUTED):
    return (f'<div class="card"><div class="lbl">{label}</div><div class="val">{value}</div>'
            f'<div class="sub" style="color:{sub_color}">{sub}</div></div>')


def status_chip():
    s = engine.status
    if s == "live":
        cls, txt = "live", "● LIVE"
    elif s == "demo":
        cls, txt = "demo", "● DEMO DATA"
    elif s == "error":
        cls, txt = "err", "● ERROR"
    else:
        cls, txt = "wait", f"◌ {s}"
    return f'<span class="chip {cls}">{txt}</span>'


def styled(df: pd.DataFrame, num_cols=("Chg %", "OI Chg %")):
    def c(v):
        if isinstance(v, (int, float)) and not pd.isna(v):
            return f"color: {GREEN if v > 0 else RED if v < 0 else MUTED}; font-weight:600"
        return ""
    sty = df.style
    fn = getattr(sty, "map", None) or sty.applymap
    cols = [x for x in num_cols if x in df.columns]
    sty = fn(c, subset=cols) if cols else sty
    side_cols = [x for x in ("Signal", "Side", "MACD") if x in df.columns]

    def side(v):
        return {"BUY": f"color:{GREEN};font-weight:700", "BULL": f"color:{GREEN}",
                "SELL": f"color:{RED};font-weight:700", "BEAR": f"color:{RED}"}.get(v, "")
    if side_cols:
        sty = fn(side, subset=side_cols)
    return sty


COLCFG = {
    "LTP": st.column_config.NumberColumn(format="%.2f"),
    "Chg %": st.column_config.NumberColumn(format="%+.2f%%"),
    "OI Chg %": st.column_config.NumberColumn(format="%+.2f%%"),
    "Fut OI": st.column_config.NumberColumn(format="%d"),
    "Volume": st.column_config.NumberColumn(format="%d"),
    "Lot": st.column_config.NumberColumn(format="%d"),
    "RSI 15m": st.column_config.NumberColumn(format="%.1f"),
    "SMA 20D": st.column_config.NumberColumn(format="%.2f"),
}


def table(rows, extra=()):
    cols = {"symbol": "Symbol", "ltp": "LTP", "chg_pct": "Chg %", "oi_chg_pct": "OI Chg %",
            "cross": "MACD", "cross_time": "Cross at", "fut_symbol": "Future", "lot": "Lot"}
    for k, v in extra:
        cols[k] = v
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=list(cols.values()))
    df = df[list(cols)].rename(columns=cols)
    if "Cross at" in df:
        df["Cross at"] = df["Cross at"].map(lambda t: f"{t:%d %b %H:%M}" if isinstance(t, pd.Timestamp) else "—")
    return df


def quote(sym: str) -> dict:
    """LTP / change for any stock: the F&O feed first, then the cash-market quotes."""
    st_ = engine.stocks.get(sym)
    if st_ is not None and st_.ltp:
        prev = st_.prev_close or 0
        return {"ltp": st_.ltp, "chg": (st_.ltp / prev - 1) * 100 if prev else None}
    q = engine.cash.quotes.get(sym) or {}
    ltp, prev = q.get("ltp"), q.get("prev_close")
    return {"ltp": ltp, "chg": (ltp / prev - 1) * 100 if ltp and prev else None}


def all_symbols() -> list:
    return sorted(set(engine.cash.symbols) | set(engine.stocks))


def header(title: str, refresh: int):
    if st.session_state.get("_hdr_run") == st.session_state.get("_run_id"):
        return  # a page that shows another page inside it draws one header
    st.session_state["_hdr_run"] = st.session_state.get("_run_id")
    @st.fragment(run_every=refresh)
    def _header():
        last = f"last tick {engine.last_tick:%H:%M:%S}" if engine.last_tick is not None else "no ticks yet"
        st.markdown(f'<div class="topbar"><h1>{title}</h1><div>{status_chip()}'
                    f'<span class="chip wait">feed: {engine.ws_status}</span>'
                    f'<span class="chip wait">{last}</span></div></div>', unsafe_allow_html=True)
        if engine.mode == "demo":
            st.markdown('<div class="banner demo">DEMO MODE: Yahoo data with SIMULATED open interest and no live '
                        'feed. Do not trade on these signals. Set DATA_SOURCE=angel or kite for live data.</div>',
                        unsafe_allow_html=True)
        if engine.status.startswith("Waiting for Kite login"):
            st.warning("**Zerodha login needed.** Kite tokens expire every morning. On your Mac, run "
                       "`./.venv/bin/python kite_login.py` and sign in on the Zerodha page that opens. "
                       "This page picks up the new token within about 15 seconds.")
        p = engine.progress
        if engine.status != "error" and p["total"]:
            st.progress(p["done"] / p["total"], text=f'{p["step"]}: {p["done"]}/{p["total"]}')
        elif engine.status == "error":
            st.error(engine.errors[0] if engine.errors else "Startup failed. See the F&O Status tab.")
        if engine.stocks and not st.session_state.get("had_stocks"):
            st.session_state["had_stocks"] = True
            st.rerun(scope="app")  # page opened before instruments loaded: redraw once
        seen = st.session_state.setdefault("seen_events", len(engine.events))
        for ev in engine.events[seen:]:
            st.toast(f"{'🟢' if ev['side'] == 'BUY' else '🔴'} F&O {ev['side']} {ev['symbol']} @ {ev['ltp']}")
        st.session_state["seen_events"] = len(engine.events)
    _header()


# ---------------------------------------------------------------- click a stock to open its chart
def open_chart(sym: str):
    """Opens the chart pop-up for `sym` (handled in app.py) and clears table selections."""
    st.session_state["_chart_sym"] = sym
    st.session_state["_chart_n"] = st.session_state.get("_chart_n", 0) + 1
    st.rerun()


def click_df(data, key: str, sym_col: str = "Symbol", **kw):
    """st.dataframe where clicking any cell of a row opens that stock's chart."""
    n = st.session_state.get("_chart_n", 0)
    ev = st.dataframe(data, key=f"{key}_{n}", on_select="rerun", selection_mode="single-cell", **kw)
    sel = ev.selection if ev is not None else None
    cells = (sel.get("cells") if isinstance(sel, dict) else getattr(sel, "cells", None)) or []
    if cells:  # clicking any cell in a row opens that row's stock
        df = data.data if isinstance(data, Styler) else data
        row = cells[0][0] if isinstance(cells[0], (list, tuple)) else cells[0].get("row")
        if sym_col in df.columns and row is not None and 0 <= int(row) < len(df):
            open_chart(str(df.iloc[int(row)][sym_col]))
    return ev


def chart_link(sym: str, extra: str = "") -> str:
    """HTML link that opens the chart pop-up (full page reload with ?chart=SYM)."""
    return f'<a class="stk" href="?{extra}chart={sym}" target="_self" title="Open {sym} chart">{sym}</a>'


def restart_control(key: str):
    """'Restart app' with a confirm step. In Docker the container comes back by itself (restart: unless-stopped)."""
    from live.engine import IN_DOCKER
    if not IN_DOCKER:
        st.caption("Restart: this copy runs outside Docker, so restart it from the terminal.")
        return
    if st.session_state.get(f"{key}_restarting"):
        st.info("Restarting… the page reconnects by itself in about a minute.")
        return
    with st.popover("🔄 Restart app", use_container_width=True):
        st.markdown("Logs in to the broker again and reloads prices, OI and candles. "
                    "Takes about a minute; today's picks and zones are kept. "
                    "Code changes need **Update** in the Stock Market launcher instead.")
        if st.button("Yes, restart now", key=f"{key}_go", type="primary", use_container_width=True):
            st.session_state[f"{key}_restarting"] = True
            engine.restart_later("restarted from the app")
            st.rerun()
