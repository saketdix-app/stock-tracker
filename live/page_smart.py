"""Smart Picks page: momentum leaders (all stocks) and the opening-range breakout list (F&O), with a live track record."""
import pandas as pd
import streamlit as st

from live.smart import ORB_TOP, __doc__ as SMART_DOC
from live.ui import GREEN, MUTED, RED, card, chart_link, click_df, engine, header

DISCLAIMER = "Signals only, not a recommendation to buy or sell. The app never places orders."


def _pct(v):
    return None if v is None or pd.isna(v) else round(float(v), 2)


def _c(v):
    return MUTED if v is None else GREEN if v > 0 else RED if v < 0 else MUTED


def orb_card(r: dict) -> str:
    side = "buy" if r["side"] == "LONG" else "sell"
    risk = abs(r["entry"] - r["stop"]) * (r["lot"] or 0)
    foot = {"open": f"Open · best {r['mfe']:+.2f}% · worst {r['mae']:+.2f}%",
            "stopped": f"Stopped {pd.Timestamp(r['exit_time']).strftime('%H:%M') if r.get('exit_time') else ''} · "
                       f"best {r['mfe']:+.2f}%"}.get(r["status"], f"Closed 15:15 · best {r['mfe']:+.2f}%")
    return (f"<div class='scard'><div class='top'><span class='sym'>{chart_link(r['symbol'])}</span>"
            f"<span class='pill {side}'>{side.upper()}</span><span class='pill info'>{r['rvol']:.1f}x volume</span>"
            f"<span class='res' style='color:{_c(r['pnl'])}'>{r['pnl']:+.2f}%</span></div>"
            f"<div class='kv'><div>Entry<b>{r['entry']:,.2f}</b></div><div>Stop<b style='color:{RED}'>{r['stop']:,.2f}</b></div>"
            f"<div>Last<b>{r['last']:,.2f}</b></div><div>Risk / lot<b>₹{risk:,.0f}</b></div></div>"
            f"<div class='foot'>{foot}</div></div>")


def leader_card(r: dict) -> str:
    fno = "<span class='pill info'>F&amp;O</span>" if r["fno"] else ""
    return (f"<div class='scard'><div class='top'><span style='color:{MUTED}'>#{r['rank']}</span>"
            f"<span class='sym'>{chart_link(r['symbol'])}</span>{fno}"
            f"<span class='res'>{r['ltp']:,.2f} <span style='color:{_c(r['chg'])};font-size:.8rem'>{r['chg']:+.2f}%</span></span></div>"
            f"<div class='kv'><div>12-1M<b style='color:{GREEN}'>{r['mom']:+.0f}%</b></div>"
            f"<div>1M<b style='color:{_c(r['ret1m'])}'>{r['ret1m']:+.1f}%</b></div>"
            f"<div>vs 200 DMA<b style='color:{_c(r['vs200'])}'>{r['vs200']:+.1f}%</b></div>"
            f"<div>From 52W high<b>{r['from_hi52']:+.1f}%</b></div></div></div>")


def grid(cards: list, cols: int = 3):
    cs = st.columns(cols)
    for i, c in enumerate(cards):
        cs[i % cols].markdown(c, unsafe_allow_html=True)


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
    top = c2.select_slider("Show top", [12, 21, 30, 51], value=21, key="sm_top")
    rows = smart.leaders(fno_only=uni == "F&O only", top=top)
    st.markdown("**Strongest 12-month momentum (skipping the last month)**, ranked across "
                f"{len(smart.mom_rows)} stocks. Tested: the top 20, held about a month and refreshed monthly, "
                "beat the average stock in 5 of 7 years. Buy side only: the weakest stocks showed no edge as shorts.")
    grid([leader_card(r) for r in rows])
    st.caption("Updated " + (f"{smart.mom_at:%H:%M}" if smart.mom_at is not None else "—")
               + ". Momentum uses completed sessions; price and change are live. Click a name for its chart.")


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
    grid([orb_card(r) for r in rows])
    st.caption("Experimental: about +0.07% a trade after costs in a 44-day test, 42% winners, not proven. Most trades "
               "are small losses at the stop; a few runners carry it, so taking only some picks changes the result a lot.")
