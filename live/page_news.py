"""News page: market headlines with Positive / Negative / Neutral tabs and stock filters."""
import html

import pandas as pd
import streamlit as st

from live.news import FEEDS
from live.news import __doc__ as NEWS_DOC
from live.ui import GREEN, MUTED, RED, card, engine, header

LABEL_COLOR = {"Positive": GREEN, "Negative": RED, "Neutral": MUTED}


def _item(r) -> str:
    c = LABEL_COLOR[r["label"]]
    tags = "".join(f"<span class='tag'>{html.escape(s)}</span>" for s in r["symbols"][:8])
    words = ", ".join(r["words"][:6])
    src = " · ".join(r["sources"][:3])
    link = html.escape(r["link"] or "#")
    return (f"<div style='padding:9px 12px;margin:6px 0;border-radius:10px;border:1px solid rgba(148,163,184,.18);"
            f"border-left:4px solid {c};background:rgba(148,163,184,.04)'>"
            f"<div style='font-size:.78rem;color:{MUTED}'><b style='color:{c}'>{r['label']}</b> · "
            f"{r['time']:%d %b %H:%M} · {html.escape(src)}"
            + (f" · <span title='matched words'>{html.escape(words)}</span>" if words else "") + "</div>"
            f"<div style='font-size:.98rem;font-weight:600;margin:2px 0'>"
            f"<a href='{link}' target='_blank' style='color:inherit;text-decoration:none'>{html.escape(r['title'])}</a></div>"
            + (f"<div>{tags}</div>" if tags else "") + "</div>")


def render(refresh: int):
    header("📰 Market News", refresh)
    news = engine.cash.news
    fno = set(engine.stocks)
    c1, c2, c3 = st.columns([2, 3, 3])
    scope = c1.selectbox("Stocks", ["All news", "Mentions any tracked stock", "Mentions an F&O stock"], key="nw_scope")
    q = c2.text_input("Search headline or symbol", placeholder="e.g. RELIANCE, results, RBI", key="nw_q")
    when = c3.segmented_control("Period", ["Today", "2 days", "3 days"], default="Today", key="nw_when") or "Today"
    with st.expander("How the sentiment label works"):
        st.code(NEWS_DOC.strip(), language=None)

    @st.fragment(run_every=max(refresh, 30))
    def body(scope, q, when):
        df = news.frame()
        if df.empty:
            st.info("Collecting news… (first fetch takes a few seconds after the app starts)")
            return
        now = pd.Timestamp.now(tz="Asia/Kolkata")
        start = now.normalize() if when == "Today" else now - pd.Timedelta(days=int(when[0]))
        df = df[df["time"] >= start]
        if scope == "Mentions any tracked stock":
            df = df[df["symbols"].map(bool)]
        elif scope == "Mentions an F&O stock":
            df = df[df["symbols"].map(lambda s: any(x in fno for x in s))]
        if q:
            qq = q.strip().lower()
            df = df[df["title"].str.lower().str.contains(qq, regex=False)
                    | df["symbols"].map(lambda s: any(qq.upper() == x for x in s))]
        cnt = df["label"].value_counts()
        k = st.columns(4)
        k[0].markdown(card("Headlines", f"{len(df)}", f"updated {news.updated:%H:%M}" if news.updated is not None else ""),
                      unsafe_allow_html=True)
        for col, lab in zip(k[1:], ("Positive", "Negative", "Neutral")):
            n = int(cnt.get(lab, 0))
            col.markdown(card(lab, f"<span style='color:{LABEL_COLOR[lab]}'>{n}</span>",
                              f"{n / len(df) * 100:.0f}%" if len(df) else ""), unsafe_allow_html=True)

        tabs = st.tabs(["All", "🟢 Positive", "🔴 Negative", "⚪ Neutral"])  # fixed labels keep the open tab on refresh
        for tab, lab in zip(tabs, (None, "Positive", "Negative", "Neutral")):
            with tab:
                d = df if lab is None else df[df["label"] == lab]
                if d.empty:
                    st.caption("Nothing here for this filter.")
                    continue
                if lab is not None:  # most-mentioned stocks in this tab
                    top = pd.Series([s for ss in d["symbols"] for s in ss]).value_counts().head(12)
                    if len(top):
                        st.markdown("Most mentioned: " + " ".join(
                            f"<span class='tag'>{s} ×{n}</span>" for s, n in top.items()), unsafe_allow_html=True)
                st.markdown("".join(_item(r) for _, r in d.head(150).iterrows()), unsafe_allow_html=True)
                if len(d) > 150:
                    st.caption(f"Showing the newest 150 of {len(d)}.")

        with st.expander("Sources"):
            stat = news.status
            for name in list(FEEDS) + ["NSE announcements", "NSE company names"]:
                if name in stat:
                    st.markdown(f"- **{name}**: {stat[name]}")
            st.caption("Headlines link to the publisher. The label is a keyword count, not investment advice.")

    body(scope, q, when)
