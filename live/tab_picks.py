"""Trade Picks tab (F&O page): ranked candidates with score, status, reasons and risk levels, plus track record."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from live.picks import MIN_RR, READY, WATCH, WEIGHTS, Picks
from live.picks import __doc__ as PICKS_DOC
from live.ui import AMBER, GREEN, MUTED, RED, card, click_df, color, engine, fmt

STATUS_COLOR = {"Ready": GREEN, "Watch": AMBER, "Avoid": RED, "": MUTED}
PART_NAMES = {"buildup": "OI build-up", "macd": "15m MACD", "rsi": "15m RSI", "sma": "SMA 20D", "vwap": "VWAP side", "rvol": "Relative volume",
              "disp": "Displacement", "trend": "Daily trend", "sector": "Sector", "market": "Market"}


def _market_cards(p: Picks):
    m = p.market()
    c = st.columns(5)
    c[0].markdown(card("NIFTY 50", fmt(m["nifty"]), fmt(m["nifty_chg"], pct=True, sign=True), color(m["nifty_chg"])),
                  unsafe_allow_html=True)
    vix = m["vix"]
    c[1].markdown(card("India VIX", fmt(vix), "high: smaller size" if not pd.isna(vix) and vix > 20 else "normal",
                       RED if not pd.isna(vix) and vix > 20 else MUTED), unsafe_allow_html=True)
    adv, dec = m["adv"], m["dec"]
    br = adv / (adv + dec) * 100 if not pd.isna(adv) and (adv + dec) else None
    c[2].markdown(card("Breadth (500)", f"{br:.0f}% up" if br is not None else "—",
                       f"{adv:.0f} up / {dec:.0f} down" if br is not None else "", color((br or 50) - 50)),
                  unsafe_allow_html=True)
    rows = p.rows
    n_ready = sum(r["status"] == "Ready" for r in rows)
    n_watch = sum(r["status"] == "Watch" for r in rows)
    c[3].markdown(card("Ready · Watch", f"{n_ready} / {n_watch}", f"of {len(rows)} F&O stocks"),
                  unsafe_allow_html=True)
    ban = ", ".join(sorted(p.ban)) or "none"
    c[4].markdown(card("F&O ban", f"{len(p.ban)}", f"<span style='font-size:.75rem'>{ban[:60]}</span>",
                       RED if p.ban else MUTED),
                  unsafe_allow_html=True)


def _table(rows: list) -> None:
    df = pd.DataFrame(rows)
    for c in ("ltp", "chg_pct", "oi_chg_pct", "oi45", "rsi", "sma_pct", "vwap_pct", "rvol", "mom", "stop", "target", "fut_ltp",
              "target2r", "disp", "from_open", "rr", "risk_lot", "score"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    t = pd.DataFrame({
        "Status": df["status"].replace("", "—"), "Symbol": df["symbol"], "Side": df["side"], "Score": df["score"],
        "LTP": df["ltp"], "Fut LTP": df["fut_ltp"], "Chg %": df["chg_pct"], "Disp": df["disp"], "PDH/PDL": df["levels"], "Build-up": df["buildup"], "OI Chg %": df["oi_chg_pct"],
        "OI 45m %": df["oi45"], "MACD": df["macd"], "RSI": df["rsi"], "vs SMA 20D": df["sma_pct"], "VWAP %": df["vwap_pct"], "RVOL": df["rvol"],
        "Trend": df["mom"], "Sector": df["sector"] + df["quad"].map(lambda q: f" · {q}" if q else ""),
        "Stop": df["stop"], "Target": df["target"], "2R": df["target2r"], "R:R": df["rr"], "Lot": df["lot"], "₹ risk/lot": df["risk_lot"],
        "Why": df["why"], "Avoid because": df["avoid"],
    })
    sty = t.style
    fn = getattr(sty, "map", None) or sty.applymap
    sty = fn(lambda v: f"color:{STATUS_COLOR.get(v if v != '—' else '', MUTED)};font-weight:700", subset=["Status"])
    sty = fn(lambda v: f"color:{GREEN if v == 'LONG' else RED};font-weight:600", subset=["Side"])
    sty = fn(lambda v: f"color:{GREEN if v > 0 else RED if v < 0 else MUTED};font-weight:600"
             if isinstance(v, float) and not pd.isna(v) else "", subset=["Chg %", "OI Chg %", "OI 45m %", "vs SMA 20D", "VWAP %"])
    click_df(sty, "pk_table", hide_index=True, use_container_width=True, height=min(38 + 35 * len(t), 640), column_config={
        "Score": st.column_config.ProgressColumn(format="%.0f", min_value=0, max_value=100,
                                                 help=f"Ready ≥ {READY} (with fresh cross, matching build-up, RSI and SMA 20D on the right side), "
                                                      f"Watch ≥ {WATCH}"),
        "LTP": st.column_config.NumberColumn(format="%.2f", help="Spot (cash) price; stop and target are on this price"),
        "Fut LTP": st.column_config.NumberColumn(format="%.2f", help="Near-month futures price (premium or discount to spot)"),
        "Chg %": st.column_config.NumberColumn(format="%+.2f%%"),
        "OI Chg %": st.column_config.NumberColumn(format="%+.1f%%", help="Futures OI vs previous day"),
        "OI 45m %": st.column_config.NumberColumn(format="%+.1f%%", help="Futures OI change in the last 45 minutes"),
        "RSI": st.column_config.NumberColumn(format="%.0f", help="15m RSI(14), completed candles"),
        "vs SMA 20D": st.column_config.NumberColumn(format="%+.1f%%", help="LTP vs daily SMA 20"),
        "VWAP %": st.column_config.NumberColumn(format="%+.2f%%", help="Price vs today's VWAP"),
        "RVOL": st.column_config.NumberColumn(format="%.1fx", help="Cross candle volume vs the same 15m slot on earlier days"),
        "Trend": st.column_config.NumberColumn(format="%+.0f", help="Daily momentum score (-100..+100)"),
        "Stop": st.column_config.NumberColumn(format="%.2f"),
        "Target": st.column_config.NumberColumn(format="%.2f", help="Nearest day / prev-day / 20-day / 52-week level at least 1 ATR away"),
        "2R": st.column_config.NumberColumn(format="%.2f", help="Entry + 2 × stop distance"),
        "Disp": st.column_config.NumberColumn(format="%+.2fx", help="Move from today's open ÷ the stock's average daily range (20 days)"),
        "PDH/PDL": st.column_config.TextColumn(help="Previous day's high / low: above/below = broken now, swept = went past and came back"),
        "R:R": st.column_config.NumberColumn(format="%.1f", help=f"Reward / risk. Below {MIN_RR} = Avoid"),
        "Lot": st.column_config.NumberColumn(format="%d"),
        "₹ risk/lot": st.column_config.NumberColumn(format="₹%.0f", help="Stop distance × lot size"),
        "Why": st.column_config.TextColumn(width="large"),
        "Avoid because": st.column_config.TextColumn(width="medium"),
    })


def _breakdown(r: dict):
    keys = list(WEIGHTS)
    vals = [r[f"p_{k}"] for k in keys]
    fig = go.Figure(go.Bar(x=vals, y=[f"{PART_NAMES[k]} (/{WEIGHTS[k]})" for k in keys], orientation="h",
                           marker_color=[GREEN if v >= WEIGHTS[k] * 0.6 else AMBER if v > 0 else MUTED
                                         for k, v in zip(keys, vals)],
                           text=[f"{v:.1f}" for v in vals], textposition="outside"))
    fig.update_layout(height=300, margin=dict(l=10, r=30, t=10, b=10),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      xaxis=dict(range=[0, 22], gridcolor="rgba(148,163,184,.12)"), yaxis=dict(autorange="reversed"))
    return fig


def _track_record():
    st.markdown("#### 📒 Track record")
    st.caption("Every stock that becomes Ready or Watch is logged once per side and status, at the price when it "
               "qualified. Moves are % in the trade's direction. Use this to judge whether the score helps before "
               "relying on it.")
    h = Picks.history(demo=engine.mode == "demo")
    if h.empty:
        st.info("No picks logged yet. Picks are logged while the market is open.")
        return
    g = h.groupby("status")
    summ = pd.DataFrame({
        "Picks": g.size(),
        "Target hit %": g.apply(lambda x: (x["hit"] == "target").mean() * 100),
        "Stop hit %": g.apply(lambda x: (x["hit"] == "stop").mean() * 100),
        "Avg move 1h %": g["move_1h"].mean(), "Avg move at close %": g["move_close"].mean(),
        "Avg best %": g["mfe"].mean(), "Avg worst %": g["mae"].mean(),
    }).reindex(["Ready", "Watch"]).dropna(how="all").reset_index().rename(columns={"status": "Status"})
    st.dataframe(summ, hide_index=True, use_container_width=True, column_config={
        c: st.column_config.NumberColumn(format="%+.2f" if "move" in c or "Avg" in c else "%.0f")
        for c in summ.columns if c not in ("Status",)})
    with st.expander(f"All logged picks ({len(h)})"):
        cols = ["date", "time", "symbol", "side", "status", "score", "entry", "stop", "target", "rr", "hit",
                "move_1h", "move_close", "mfe", "mae", "last"]
        d = h[[c for c in cols if c in h.columns]].copy()
        d["time"] = pd.to_datetime(d["time"]).dt.strftime("%H:%M")
        st.dataframe(d.sort_values(["date", "time"], ascending=False), hide_index=True, use_container_width=True)


def render(refresh: int):
    p = getattr(engine, "picks", None)
    if p is None:
        st.info("Starting…")
        return
    c1, c2 = st.columns([3, 2])
    show = c1.segmented_control("Show", ["Ready + Watch", "Ready", "All", "Avoid"], default="Ready + Watch",
                                key="pk_show", label_visibility="collapsed") or "Ready + Watch"
    side = c2.segmented_control("Side", ["Both", "LONG", "SHORT"], default="Both", key="pk_side",
                                label_visibility="collapsed") or "Both"

    @st.fragment(run_every=max(refresh, 5))
    def body(show, side):
        _market_cards(p)
        rows = p.rows
        if not rows:
            st.info("Waiting for live prices, OI and candles…")
            return
        sel = {"Ready + Watch": ("Ready", "Watch"), "Ready": ("Ready",), "All": ("Ready", "Watch", "", "Avoid"),
               "Avoid": ("Avoid",)}[show]
        rows = [r for r in rows if r["status"] in sel and (side == "Both" or r["side"] == side)]
        when = f"updated {p.updated:%H:%M:%S}" if p.updated is not None else ""
        st.caption(f"{len(rows)} stocks · {when} · ban list {p.ban_date or '—'} · NSE ban/events: {p.ext_status}. "
                   "Levels are on the stock price; futures trade at a small premium or discount. "
                   "Screening only, not a recommendation to buy or sell.")
        if not rows:
            st.info("Nothing matches right now. Try **All** to see every stock's score.")
            return
        _table(rows)
        names = [r["symbol"] for r in rows]
        pick = st.selectbox("Score breakdown", names, key="pk_pick")
        r = next(x for x in rows if x["symbol"] == pick)
        a, b = st.columns([3, 2])
        with a:
            st.plotly_chart(_breakdown(r), use_container_width=True, config={"displayModeBar": False})
        with b:
            st.markdown(f"**{r['symbol']} · {r['side']} · {r['status'] or 'no status'} · score {r['score']:.0f}**")
            st.markdown(r["why"] or "—")
            if r["avoid"]:
                st.markdown(f"<span style='color:{RED}'>Avoid: {r['avoid']}</span>", unsafe_allow_html=True)
            if r["stop"]:
                st.markdown(f"Entry ≈ {r['ltp']:.2f} · stop {r['stop']:.2f} · target {r['target']:.2f} · 2R {r['target2r']:.2f} · "
                            f"R:R {r['rr']:.1f} · ATR(15m) {r['atr']:.2f}  \n"
                            f"Risk per lot ({r['lot']}): **₹{r['risk_lot']:,.0f}**")
                fut = r.get("fut_ltp")
                if fut:
                    bs = fut - r["ltp"]
                    st.markdown(f"On near-month **futures** (now {fut:,.2f}, {bs:+,.2f} vs spot): entry ≈ {fut:.2f} · "
                                f"stop {r['stop'] + bs:.2f} · target {r['target'] + bs:.2f} · 2R {r['target2r'] + bs:.2f}")

    body(show, side)
    with st.expander("How the trade score works"):
        st.code(PICKS_DOC.strip(), language=None)
    st.divider()
    _track_record()
