"""Smart Picks page: momentum leaders (all stocks) and the opening-range breakout list (F&O), with a live track record."""
import pandas as pd
import streamlit as st

from live.smart import ORB_TOP, __doc__ as SMART_DOC
from live.ui import GREEN, MUTED, RED, card, click_df, engine, header

DISCLAIMER = "Signals only, not a recommendation to buy or sell. The app never places orders."


def _pct(v):
    return None if v is None or pd.isna(v) else round(float(v), 2)


def render(refresh: int):
    header("🧠 Smart Picks", refresh)
    smart = engine.smart
    view = st.segmented_control("View", ["F&O intraday", "Momentum leaders", "Track record", "How it works"],
                                default="F&O intraday", key="sm_view") or "F&O intraday"
    st.caption(DISCLAIMER)

    if view == "How it works":
        st.code(SMART_DOC.strip(), language=None)
        return

    if view == "Track record":
        rec = smart.orb_record()
        if rec.empty:
            st.info("No finished days yet. The opening-range list records every pick and its result from today on.")
            return
        n = int(rec.Trades.sum())
        avg = float((rec["Avg after costs %"] * rec.Trades).sum() / n)
        win = float((rec["Winners %"] * rec.Trades).sum() / n)
        c = st.columns(3)
        c[0].markdown(card("Days tracked", len(rec)), unsafe_allow_html=True)
        c[1].markdown(card("Average trade after 0.10% costs", f"{avg:+.2f}%", f"{n} trades",
                           GREEN if avg > 0 else RED), unsafe_allow_html=True)
        c[2].markdown(card("Winners", f"{win:.0f}%", "of finished trades"), unsafe_allow_html=True)
        st.dataframe(rec.sort_values("Day", ascending=False).round(2), hide_index=True, width="stretch")
        st.caption("Backtest before going live: about +0.07% a trade after costs, 42% winners, not proven. "
                   "Judge it on 40+ live days, not a few.")
        return

    @st.fragment(run_every=max(refresh, 15))
    def body(view):
        if view == "Momentum leaders":
            _momentum(smart)
        else:
            _orb(smart)

    body(view)


def _momentum(smart):
    if not smart.mom_rows:
        st.info(f"Loading daily history… ({engine.cash.daily_status})")
        return
    c1, c2 = st.columns([2, 2])
    uni = c1.segmented_control("Stocks", ["All stocks", "F&O only"], default="All stocks", key="sm_uni") or "All stocks"
    top = c2.select_slider("Show top", [10, 20, 30, 50], value=20, key="sm_top")
    rows = smart.leaders(fno_only=uni == "F&O only", top=top)
    st.markdown("**Strongest 12-month momentum (skipping the last month)**, ranked across "
                f"{len(smart.mom_rows)} stocks. Tested: the top 20, held about a month and refreshed monthly, "
                "beat the average stock in 5 of 7 years. Buy side only: the weakest stocks showed no edge as shorts.")
    df = pd.DataFrame([{
        "Rank": r["rank"], "Symbol": r["symbol"], "F&O": "✓" if r["fno"] else "",
        "12-1M momentum %": _pct(r["mom"]), "LTP": round(r["ltp"], 2), "Chg %": _pct(r["chg"]),
        "1M %": _pct(r["ret1m"]), "vs 200 DMA %": _pct(r["vs200"]), "From 52W high %": _pct(r["from_hi52"]),
    } for r in rows])
    sty = df.style.format(precision=2).map(
        lambda v: f"color:{GREEN if v > 0 else RED if v < 0 else MUTED}" if isinstance(v, float) else "",
        subset=["Chg %", "1M %", "vs 200 DMA %"])
    click_df(sty, "sm_mom", hide_index=True, width="stretch")
    st.caption("Updated " + (f"{smart.mom_at:%H:%M}" if smart.mom_at is not None else "—")
               + ". Momentum uses completed sessions; LTP and Chg % are live. Click a row for its chart.")


def _orb(smart):
    rows = smart.orb_today()
    now = pd.Timestamp.now(tz="Asia/Kolkata")
    if not rows:
        if now.weekday() >= 5:
            st.info("Market closed today. The list is made at 09:30 on trading days.")
        elif (now.hour, now.minute) < (9, 30):
            st.info(f"The list is made at 09:30, after the first 15-minute candle. Opening volumes: {smart.orb_status}.")
        else:
            st.info(f"Waiting for today's first candles from the feed. Opening volumes: {smart.orb_status}.")
        st.markdown("**Rule:** the F&O stocks with the most unusual volume in the 09:15 candle (vs their last "
                    f"14 sessions), top {ORB_TOP}. Long if that candle closed up, short if down. Entry at 09:30, "
                    "stop at the other end of the first candle, exit at 15:15.")
        return
    open_ = [r for r in rows if r["status"] == "open"]
    net = [r["pnl"] - 0.10 for r in rows]
    c = st.columns(4)
    c[0].markdown(card("Picks today", len(rows), f"{sum(r['side'] == 'LONG' for r in rows)} long · "
                       f"{sum(r['side'] == 'SHORT' for r in rows)} short"), unsafe_allow_html=True)
    c[1].markdown(card("Still open", len(open_), f"{sum(r['status'] == 'stopped' for r in rows)} stopped"),
                  unsafe_allow_html=True)
    avg = sum(net) / len(net)
    c[2].markdown(card("Average so far (after 0.10% costs)", f"{avg:+.2f}%", "", GREEN if avg > 0 else RED),
                  unsafe_allow_html=True)
    c[3].markdown(card("Winners so far", f"{100 * sum(x > 0 for x in net) / len(net):.0f}%"), unsafe_allow_html=True)
    df = pd.DataFrame([{
        "Symbol": r["symbol"], "Side": r["side"], "Volume vs normal": f"{r['rvol']:.1f}x",
        "Entry": round(r["entry"], 2), "Stop": round(r["stop"], 2), "Last": round(r["last"], 2),
        "Result %": _pct(r["pnl"]), "Best %": _pct(r["mfe"]), "Worst %": _pct(r["mae"]),
        "Status": r["status"], "Lot": r["lot"],
        "Risk / lot": round(abs(r["entry"] - r["stop"]) * (r["lot"] or 0)),
    } for r in rows])
    sty = df.style.format(precision=2).map(
        lambda v: f"color:{GREEN if v > 0 else RED if v < 0 else MUTED}" if isinstance(v, float) else "",
        subset=["Result %"]).map(
        lambda v: f"color:{GREEN}" if v == "LONG" else f"color:{RED}" if v == "SHORT" else "", subset=["Side"])
    click_df(sty, "sm_orb", hide_index=True, width="stretch")
    st.caption("Experimental: about +0.07% a trade after costs in a 44-day test, 42% winners, not proven. Most trades "
               "are small losses at the stop; a few runners carry it, so taking only some picks changes the result a lot.")
