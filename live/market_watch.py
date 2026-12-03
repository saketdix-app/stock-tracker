"""Market Watch tab (F&O page): sector tiles, the selected sector's stocks, price/OI movers and OI build-ups."""
import html
from datetime import date
from urllib.parse import quote
from typing import Dict, List

import pandas as pd
import streamlit as st

from live.picks import SECTOR_ORDER
from live.ui import GREEN, MUTED, RED, chart_link, click_df, engine, qty, styled, table, COLCFG

SHORT = {"NIFTY PSU BANK": "PSU Bank", "NIFTY BANK": "Banking", "NIFTY IT": "Technology", "NIFTY PHARMA": "Pharma",
         "NIFTY AUTO": "Auto", "NIFTY FMCG": "FMCG", "NIFTY METAL": "Metal", "NIFTY REALTY": "Realty",
         "NIFTY OIL & GAS": "Oil & Gas", "NIFTY ENERGY": "Energy", "NIFTY MEDIA": "Media",
         "NIFTY CONSUMER DURABLES": "Consumer", "NIFTY HEALTHCARE INDEX": "Healthcare",
         "NIFTY FINANCIAL SERVICES": "Finance", "NIFTY INFRASTRUCTURE": "Infra", "NIFTY CPSE": "CPSE",
         "NIFTY PSE": "PSE"}
OTHERS = "Others"
N_ROWS = 10

CSS = """
<style>
.mw-tiles {display:grid; grid-template-columns:repeat(auto-fill, minmax(120px, 1fr)); gap:10px}
.mw-tile {border-radius:10px; padding:16px 8px; text-align:center; min-height:92px; display:flex; flex-direction:column;
          justify-content:center; border:1px solid rgba(148,163,184,.14)}
.mw-tile .n {font-weight:600; font-size:.98rem}
.mw-tile .p {font-weight:700; font-size:.9rem; margin-top:4px}
.mw-tile .c {font-size:.72rem; opacity:.75; margin-top:2px}
.mw-tile.sel {outline:2px solid #6366f1; outline-offset:2px}
a.mw-a {color:inherit; text-decoration:none} a.mw-a:hover .mw-tile {filter:brightness(1.08); transform:translateY(-1px)}
.mw-tile {transition:transform .12s, filter .12s}
.mw-box {border:1px solid rgba(148,163,184,.18); border-radius:14px; padding:4px 0; background:rgba(148,163,184,.03);
          overflow-x:auto; container-type:inline-size}
.mw-t {width:100%; border-collapse:collapse; font-size:.9rem}
.mw-t th {text-align:right; font-weight:500; color:#94a3b8; font-size:.8rem; padding:10px 14px;
          border-bottom:1px solid rgba(148,163,184,.18); white-space:nowrap}
.mw-t th:first-child, .mw-t td:first-child {text-align:left}
.mw-t td {text-align:right; padding:9px 14px; border-bottom:1px solid rgba(148,163,184,.10); white-space:nowrap}
.mw-t tr:last-child td {border-bottom:none}
.mw-t .sym {font-weight:600}
.mw-t .exp {font-size:.75rem; color:#94a3b8}
.mw-pill {display:inline-block; min-width:62px; padding:3px 8px; border-radius:6px; font-weight:600; font-size:.8rem;
          text-align:center}
.mw-pill.up {background:rgba(34,197,94,.15); color:#22c55e}
.mw-pill.dn {background:rgba(239,68,68,.15); color:#ef4444}
.mw-pill.fl {background:rgba(148,163,184,.12); color:#94a3b8}
.mw-empty {padding:22px 14px; color:#94a3b8; font-size:.88rem}
@container (max-width: 520px) {.mw-t th, .mw-t td {padding:8px 8px} .mw-hide-sm {display:none}}
</style>
"""


def _sector_map() -> Dict[str, str]:
    m: Dict[str, str] = {}
    for sec in reversed(SECTOR_ORDER):  # later (more specific) assignments win
        for sym in engine.cash.members.get(sec, []):
            m[sym] = SHORT.get(sec, sec)
    return m


def _tile_style(p) -> str:
    if p is None or pd.isna(p):
        return "background:rgba(148,163,184,.10)"
    a = 0.14 + 0.66 * min(abs(p) / 2.5, 1)  # stronger colour for bigger moves, full at +-2.5%
    rgb = "34,197,94" if p > 0 else "239,68,68" if p < 0 else "148,163,184"
    txt = ";color:#fff" if a > 0.45 else ""
    return f"background:rgba({rgb},{a:.2f}){txt}"


def _pill(v, pct=True) -> str:
    if v is None or pd.isna(v):
        return '<span class="mw-pill fl">—</span>'
    cls = "up" if v > 0 else "dn" if v < 0 else "fl"
    return f'<span class="mw-pill {cls}">{v:+.2f}{"%" if pct else ""}</span>'


def _ltp(r) -> str:
    v, c = r.get("ltp"), r.get("chg_pct") or 0
    if not v:
        return "—"
    col, arrow = (GREEN, "▲") if c > 0 else (RED, "▼") if c < 0 else (MUTED, "")
    return f'<span style="color:{col};font-weight:600">₹{v:,.2f} {arrow}</span>'


def _chg(r) -> str:
    v, p = r.get("ltp"), r.get("prev_close")
    if not v or not p:
        return "—"
    d = v - p
    return f"{'-' if d < 0 else ''}₹{abs(d):,.2f}"


def _exp(r) -> str:
    try:
        return f"{date.fromisoformat(r['expiry']):%d %b %Y}"
    except Exception:
        return ""


def _table(rows: List[dict], kind: str) -> str:
    """kind 'price': LTP, Chng, %Chng.  kind 'oi': LTP, %Chng, OI, OI %Chng."""
    if not rows:
        return '<div class="mw-box"><div class="mw-empty">No stocks here right now.</div></div>'
    if kind == "oi":
        head = ("<tr><th>F&amp;O scrip</th><th>LTP</th><th class='mw-hide-sm'>%Chng</th>"
                "<th class='mw-hide-sm'>Fut OI</th><th>OI %Chng</th></tr>")
    else:
        head = "<tr><th>F&amp;O scrip</th><th>LTP</th><th class='mw-hide-sm'>Chng</th><th>%Chng</th></tr>"
    body = []
    for r in rows:
        name = (f"<td><div class='sym'>{chart_link(html.escape(r['symbol']), 'tab=watch&')}</div>"
                f"<div class='exp'>{_exp(r)}</div></td>")
        if kind == "oi":
            cells = (f"<td>{_ltp(r)}</td><td class='mw-hide-sm'>{_pill(r.get('chg_pct'))}</td>"
                     f"<td class='mw-hide-sm'>{qty(r.get('oi'))}</td><td>{_pill(r.get('oi_chg_pct'))}</td>")
        else:
            cells = f"<td>{_ltp(r)}</td><td class='mw-hide-sm'>{_chg(r)}</td><td>{_pill(r.get('chg_pct'))}</td>"
        body.append(f"<tr>{name}{cells}</tr>")
    return f'<div class="mw-box"><table class="mw-t">{head}{"".join(body)}</table></div>'


def _num(v, default=0.0):
    return default if v is None or pd.isna(v) else v


def _movers(rows: List[dict], tab: str) -> (List[dict], str):
    valid = [r for r in rows if r.get("chg_pct") is not None and not r.get("note")]
    oi = [r for r in valid if r.get("oi_chg_pct") is not None]
    if tab == "Price Gainers":
        return sorted([r for r in valid if r["chg_pct"] > 0], key=lambda r: -r["chg_pct"]), "price"
    if tab == "Price Losers":
        return sorted([r for r in valid if r["chg_pct"] < 0], key=lambda r: r["chg_pct"]), "price"
    if tab == "OI Gainers":
        return sorted([r for r in oi if r["oi_chg_pct"] > 0], key=lambda r: -r["oi_chg_pct"]), "oi"
    if tab == "OI Losers":
        return sorted([r for r in oi if r["oi_chg_pct"] < 0], key=lambda r: r["oi_chg_pct"]), "oi"
    up, oi_up = (lambda r: r["chg_pct"] > 0), (lambda r: r["oi_chg_pct"] > 0)
    pick = {"Long Buildup": lambda r: up(r) and oi_up(r), "Short Buildup": lambda r: not up(r) and oi_up(r),
            "Short Covering": lambda r: up(r) and not oi_up(r), "Long Unwinding": lambda r: not up(r) and not oi_up(r)}[tab]
    out = [r for r in oi if r["chg_pct"] != 0 and r["oi_chg_pct"] != 0 and pick(r)]
    # strongest first: biggest price move backed by the biggest OI change
    out.sort(key=lambda r: -abs(r["chg_pct"]) * (1 + abs(r["oi_chg_pct"]) / 10))
    return out, "oi"


def render(refresh: int):
    st.markdown(CSS, unsafe_allow_html=True)

    # ------------------------------------------------------------ sectors
    st.markdown("#### Sectors")
    secmap = _sector_map()
    rows = engine.rows
    groups: Dict[str, List[dict]] = {}
    for r in rows:
        if r.get("chg_pct") is None or r.get("note"):
            continue
        groups.setdefault(secmap.get(r["symbol"], OTHERS), []).append(r)
    names = sorted(groups, key=lambda s: -sum(x["chg_pct"] for x in groups[s]) / len(groups[s]))
    if not names:
        st.info("Waiting for live prices…")
        return
    qs = st.query_params.get("sector")
    if qs:  # a sector tile was clicked
        del st.query_params["sector"]
        if qs in names:
            st.session_state["mw_sector"] = qs
    if st.session_state.get("mw_sector") not in names:
        st.session_state["mw_sector"] = names[0]
    sel = st.pills("Sector", names, key="mw_sector", label_visibility="collapsed") or names[0]

    @st.fragment(run_every=refresh)
    def sectors(sel):
        secmap = _sector_map()
        groups: Dict[str, List[dict]] = {}
        for r in engine.rows:
            if r.get("chg_pct") is None or r.get("note"):
                continue
            groups.setdefault(secmap.get(r["symbol"], OTHERS), []).append(r)
        avg = {s: sum(x["chg_pct"] for x in g) / len(g) for s, g in groups.items()}
        order = sorted(groups, key=lambda s: -avg[s])
        left, right = st.columns([5, 6], gap="medium")
        tiles = []
        for s in order:
            g = groups[s]
            adv = sum(x["chg_pct"] > 0 for x in g)
            tiles.append(f'<a class="mw-a" href="?tab=watch&sector={quote(s)}" target="_self">'
                         f'<div class="mw-tile{" sel" if s == sel else ""}" style="{_tile_style(avg[s])}">'
                         f'<div class="n">{html.escape(s)}</div><div class="p">{avg[s]:+.2f}%</div>'
                         f'<div class="c">{adv}▲ {len(g) - adv}▼ · {len(g)} stocks</div></div></a>')
        left.markdown(f'<div class="mw-tiles">{"".join(tiles)}</div>', unsafe_allow_html=True)
        left.caption("Average day change of the sector's F&O stocks. Click a tile to list its stocks; "
                     "click a stock to open its chart.")
        g = sorted(groups.get(sel, []), key=lambda r: -r["chg_pct"])
        right.markdown(f"**{html.escape(sel)}** · {len(g)} F&O stocks", unsafe_allow_html=True)
        right.markdown(_table(g, "oi"), unsafe_allow_html=True)

    sectors(sel)

    # ------------------------------------------------------------ movers and build-ups
    st.markdown("#### Movers and Buildups")
    a, b = st.columns(2, gap="medium")
    mv = a.pills("Movers", ["Price Gainers", "Price Losers", "OI Gainers", "OI Losers"], default="Price Gainers",
                 key="mw_movers", label_visibility="collapsed") or "Price Gainers"
    bu = b.pills("Buildups", ["Long Buildup", "Short Buildup", "Short Covering", "Long Unwinding"],
                 default="Long Buildup", key="mw_build", label_visibility="collapsed") or "Long Buildup"

    @st.fragment(run_every=refresh)
    def movers(mv, bu):
        rows = engine.rows
        a, b = st.columns(2, gap="medium")
        r1, k1 = _movers(rows, mv)
        r2, k2 = _movers(rows, bu)
        a.markdown(_table(r1[:N_ROWS], k1), unsafe_allow_html=True)
        a.caption(f"Top {min(N_ROWS, len(r1))} of {len(r1)}")
        b.markdown(_table(r2[:N_ROWS], k2), unsafe_allow_html=True)
        b.caption(f"Top {min(N_ROWS, len(r2))} of {len(r2)} · price vs previous close, OI = near + next month futures "
                  "vs previous day")

    movers(mv, bu)

    # ------------------------------------------------------------ full list
    with st.expander("All F&O stocks (search and sort)"):
        c1, c2 = st.columns([2, 3])
        q = c1.text_input("Search", placeholder="e.g. BANK, TATA", key="watch_q")
        only = c2.segmented_control("Show", ["All", "Gainers", "Losers", "OI up"], default="All", key="watch_only")

        @st.fragment(run_every=refresh)
        def watch_panel(q, only):
            rows = engine.rows
            if q:
                rows = [r for r in rows if q.upper() in r["symbol"]]
            if only == "Gainers":
                rows = [r for r in rows if _num(r["chg_pct"]) > 0]
            elif only == "Losers":
                rows = [r for r in rows if _num(r["chg_pct"]) < 0]
            elif only == "OI up":
                rows = [r for r in rows if _num(r["oi_chg_pct"]) > 0]
            rows = sorted(rows, key=lambda r: -abs(_num(r["chg_pct"])))
            df = table(rows, extra=[("volume", "Volume"), ("oi", "Fut OI"), ("trend", "Trend"), ("signal", "Signal"),
                                    ("note", "Note")])
            st.caption(f"{len(df)} stocks · sorted by size of today's move")
            click_df(styled(df), "mw_all", hide_index=True, use_container_width=True, height=560, column_config=COLCFG)

        watch_panel(q, only)
