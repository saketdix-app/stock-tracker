"""Home: market at a glance, today's Smart Picks, zones and the biggest F&O movers."""
import streamlit as st

from live.page_smart import grid, leader_card, orb_card
from live.ui import GREEN, MUTED, PAGES, RED, card, chart_link, engine, header


def _idx_card(name: str, label: str) -> str:
    r = engine.cash.index_row(name)
    if not r:
        return card(label, "—")
    chg = float(r.get("percentChange") or 0)
    return card(label, f"{float(r.get('last') or 0):,.2f}", f"{chg:+.2f}%", GREEN if chg >= 0 else RED)


def _section(title: str, page: str = ""):
    c1, c2 = st.columns([5, 1])
    c1.markdown(f"#### {title}")
    if page and page in PAGES and c2.button("See all →", key=f"home_{page}_{title}", use_container_width=True):
        st.switch_page(PAGES[page])


def render(refresh: int):
    header("🏠 Home", refresh)

    @st.fragment(run_every=max(refresh, 10))
    def body():
        cols = st.columns(5)
        for c, (n, l) in zip(cols, [("NIFTY 50", "NIFTY 50"), ("NIFTY BANK", "BANK NIFTY"),
                                     ("NIFTY FINANCIAL SERVICES", "FIN NIFTY"), ("NIFTY 500", "NIFTY 500"),
                                     ("INDIA VIX", "INDIA VIX")]):
            c.markdown(_idx_card(n, l), unsafe_allow_html=True)

        # market mood: NIFTY 500 breadth and F&O stocks up / down
        r = engine.cash.index_row("NIFTY 500") or {}
        adv, dec = int(r.get("advances") or 0), int(r.get("declines") or 0)
        rows = [x for x in engine.rows if x.get("chg_pct") is not None]
        up, dn = sum(x["chg_pct"] > 0 for x in rows), sum(x["chg_pct"] < 0 for x in rows)
        tot = max(adv + dec, 1)
        st.markdown(
            f"<div class='scard'><b>Market mood</b> <span style='color:{MUTED}'>· NIFTY 500 advances / declines</span>"
            f"<div style='display:flex;height:10px;border-radius:6px;overflow:hidden;margin:8px 0'>"
            f"<div style='width:{adv / tot * 100:.0f}%;background:{GREEN}'></div>"
            f"<div style='width:{dec / tot * 100:.0f}%;background:{RED}'></div></div>"
            f"<span style='color:{GREEN}'>{adv} up</span> · <span style='color:{RED}'>{dec} down</span>"
            f" &nbsp; | &nbsp; F&amp;O stocks: <span style='color:{GREEN}'>{up} up</span> · "
            f"<span style='color:{RED}'>{dn} down</span></div>", unsafe_allow_html=True)

        _section("⚡ Today's opening-range picks (F&O, experimental)", "smart")
        orb = engine.smart.orb_today()
        if orb:
            grid([orb_card(x) for x in orb[:3]])
        else:
            st.caption("Made at 09:30 on trading days.")

        _section("🧠 Momentum leaders (all stocks)", "smart")
        grid([leader_card(x) for x in engine.smart.leaders(top=6)])
        if not engine.smart.mom_rows:
            st.caption(f"Loading daily history… ({engine.cash.daily_status})")

        c1, c2 = st.columns(2, gap="large")
        with c1:
            st.markdown("#### 🚀 Biggest F&O gainers")
            for x in sorted(rows, key=lambda x: -x["chg_pct"])[:5]:
                st.markdown(f"<div class='wl'><span class='n'>{chart_link(x['symbol'])}</span><span class='p'>"
                            f"{x['ltp']:,.2f}<span class='c' style='color:{GREEN}'>{x['chg_pct']:+.2f}%</span></span></div>",
                            unsafe_allow_html=True)
        with c2:
            st.markdown("#### 🔻 Biggest F&O losers")
            for x in sorted(rows, key=lambda x: x["chg_pct"])[:5]:
                st.markdown(f"<div class='wl'><span class='n'>{chart_link(x['symbol'])}</span><span class='p'>"
                            f"{x['ltp']:,.2f}<span class='c' style='color:{RED}'>{x['chg_pct']:+.2f}%</span></span></div>",
                            unsafe_allow_html=True)
        st.caption("Signals only, not a recommendation to buy or sell. The app never places orders.")

    body()
