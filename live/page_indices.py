"""Index Movers page: which NSE indices are moving today (NSE allIndices, refreshed every 30s)."""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from live.rotation import QUAD_ORDER, Rotation
from live.rotation import __doc__ as ROT_DOC
from live.ui import AMBER, GREEN, MUTED, PAGES, RED, card, color, engine, fmt, header

GROUPS = {"Sectoral": ["SECTORAL INDICES"], "Broad market": ["BROAD MARKET INDICES"],
          "F&O indices": ["INDICES ELIGIBLE IN DERIVATIVES"], "Thematic": ["THEMATIC INDICES"],
          "Strategy": ["STRATEGY INDICES"]}
GROUPS["All"] = [g for v in GROUPS.values() for g in v]
HEADLINE = ["NIFTY 50", "NIFTY BANK", "NIFTY MIDCAP 100", "NIFTY SMALLCAP 100", "INDIA VIX"]


def to_frame(data) -> pd.DataFrame:
    df = pd.DataFrame(data)
    if df.empty:
        return df
    for c in ("last", "percentChange", "advances", "declines", "unchanged", "yearHigh", "yearLow",
              "perChange30d", "perChange365d", "previousClose"):
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    df["breadth"] = df["advances"] / (df["advances"] + df["declines"]) * 100
    df["from_high"] = (df["last"] / df["yearHigh"] - 1) * 100
    return df


def bar(df: pd.DataFrame) -> go.Figure:
    d = df.sort_values("percentChange")
    fig = go.Figure(go.Bar(x=d["percentChange"], y=d["index"], orientation="h",
                           marker_color=[GREEN if v >= 0 else RED for v in d["percentChange"]],
                           text=[f"{v:+.2f}%" for v in d["percentChange"]], textposition="outside",
                           hovertemplate="%{y}: %{x:+.2f}%<extra></extra>"))
    fig.update_layout(template="plotly_dark", height=max(320, 24 * len(d) + 60), margin=dict(l=10, r=40, t=10, b=10),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", xaxis_title="% change today")
    fig.update_xaxes(gridcolor="rgba(148,163,184,.12)", zerolinecolor="rgba(148,163,184,.4)")
    return fig


def heatmap(df: pd.DataFrame) -> go.Figure:
    d = df.copy()
    d["label"] = d["index"].str.replace("NIFTY ", "", regex=False)
    lim = max(1.0, d["percentChange"].abs().max())
    fig = px.treemap(d, path=["label"], values=[1] * len(d), color="percentChange",
                     color_continuous_scale=[[0, "#b91c1c"], [0.5, "#334155"], [1, "#15803d"]],
                     range_color=[-lim, lim], custom_data=["percentChange", "advances", "declines"])
    fig.update_traces(texttemplate="<b>%{label}</b><br>%{customdata[0]:+.2f}%",
                      hovertemplate="%{label}: %{customdata[0]:+.2f}%<br>%{customdata[1]} up / %{customdata[2]} down"
                                    "<extra></extra>", textfont_size=14)
    fig.update_layout(height=330, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor="rgba(0,0,0,0)",
                      coloraxis_showscale=False)
    return fig


QUAD_COLOR = {"Leading": GREEN, "Weakening": AMBER, "Lagging": RED, "Improving": "#60a5fa"}
QUAD_NOTE = {"Improving": "catching up: next-leader zone", "Leading": "beating NIFTY 50 and still gaining",
             "Weakening": "still ahead but losing steam", "Lagging": "behind and falling further"}


def get_rotation() -> Rotation:
    """One shared instance, owned by the engine (Trade Picks uses it too)."""
    r = engine.cash.rotation
    if r is None:  # engine still starting
        r = engine.cash.rotation = Rotation(engine.cash)
        r.start()
    return r


def rrg_chart(df: pd.DataFrame, tails: dict) -> go.Figure:
    xs = [v for t in tails.values() for v in t["rsr"]] + [100]
    ys = [v for t in tails.values() for v in t["rsm"]] + [100]
    dx = max(abs(max(xs) - 100), abs(min(xs) - 100), 1.5) * 1.15
    dy = max(abs(max(ys) - 100), abs(min(ys) - 100), 1.5) * 1.15
    fig = go.Figure()
    for (x0, x1, y0, y1, q) in [(100, 100 + dx, 100, 100 + dy, "Leading"), (100, 100 + dx, 100 - dy, 100, "Weakening"),
                                (100 - dx, 100, 100 - dy, 100, "Lagging"), (100 - dx, 100, 100, 100 + dy, "Improving")]:
        fig.add_shape(type="rect", x0=x0, x1=x1, y0=y0, y1=y1, line_width=0, fillcolor=QUAD_COLOR[q], opacity=0.07,
                      layer="below")
        fig.add_annotation(x=x0 + (x1 - x0) * (0.97 if x0 >= 100 else 0.03), y=y0 + (y1 - y0) * (0.95 if y0 >= 100 else 0.05),
                           text=f"<b>{q}</b>", showarrow=False, font=dict(color=QUAD_COLOR[q], size=13),
                           xanchor="right" if x0 >= 100 else "left")
    for _, r in df.iterrows():
        t = tails.get(r["sector"])
        if t is None:
            continue
        c = QUAD_COLOR[r["quadrant"]]
        fig.add_trace(go.Scatter(x=t["rsr"], y=t["rsm"], mode="lines+markers", line=dict(color=c, width=1.5),
                                 marker=dict(size=[4] * (len(t) - 1) + [11], color=c), opacity=0.9,
                                 name=r["label"], showlegend=False,
                                 hovertemplate=f"<b>{r['label']}</b><br>RS-Ratio %{{x:.2f}}<br>RS-Momentum %{{y:.2f}}"
                                               "<extra></extra>"))
        fig.add_annotation(x=t["rsr"].iloc[-1], y=t["rsm"].iloc[-1], text=r["label"], showarrow=False, yshift=12,
                           font=dict(size=10, color="#e2e8f0"))
    fig.add_hline(y=100, line_color="rgba(148,163,184,.5)", line_width=1)
    fig.add_vline(x=100, line_color="rgba(148,163,184,.5)", line_width=1)
    fig.update_layout(template="plotly_dark", height=560, margin=dict(l=10, r=10, t=10, b=10),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      xaxis=dict(title="RS-Ratio (beating NIFTY 50 →)", range=[100 - dx, 100 + dx],
                                 gridcolor="rgba(148,163,184,.08)", zeroline=False),
                      yaxis=dict(title="RS-Momentum (lead growing ↑)", range=[100 - dy, 100 + dy],
                                 gridcolor="rgba(148,163,184,.08)", zeroline=False))
    return fig


def rotation_section(refresh: int):
    st.markdown("### 🔄 Sector Rotation: which sectors may lead next")
    rot = get_rotation()
    c1, c2 = st.columns([2, 5])
    tf = c1.segmented_control("Timeframe", ["Weekly", "Daily"], default="Weekly", key="rot_tf") or "Weekly"
    tail = c2.select_slider("Tail length", [3, 5, 8, 12], value=5, key="rot_tail",
                            format_func=lambda n: f"{n} {'weeks' if tf == 'Weekly' else 'days'}")
    with st.expander("How this works"):
        st.code(ROT_DOC.strip(), language=None)
        st.caption("Nothing here predicts reliably. Treat the top of the ranking as a watchlist and wait for the "
                   "sector's own stocks to confirm with breakouts, volume and your 15m MACD crosses. "
                   "The weights are a sensible mix, not backtested.")

    @st.fragment(run_every=max(refresh, 15))
    def body(tf, tail):
        if not rot.hist:
            st.info(f"Sector rotation: {rot.status}…")
            return
        df, tails = rot.table(tf, tail)
        if df.empty:
            st.info("Not enough history yet.")
            return
        top = df.head(3)
        cols = st.columns(len(top) + 1)
        for col, (_, r) in zip(cols, top.iterrows()):
            col.markdown(card(f"#{_ + 1} next-up · {r['quadrant']}", r["label"], f"score {r['score']:+.0f}",
                              QUAD_COLOR[r["quadrant"]]), unsafe_allow_html=True)
        counts = df["quadrant"].value_counts()
        cols[-1].markdown(card("Quadrants", " · ".join(f"{counts.get(q, 0)}" for q in QUAD_ORDER),
                               "Impr · Lead · Weak · Lag"), unsafe_allow_html=True)
        imp = df[df["quadrant"] == "Improving"].sort_values("rsm", ascending=False)
        if len(imp):
            st.markdown("**Improving now** (behind NIFTY 50 but catching up): " + ", ".join(
                f"<span style='color:{QUAD_COLOR['Improving']}'><b>{x}</b></span>" for x in imp["label"]),
                unsafe_allow_html=True)
        left, right = st.columns([6, 5])
        with left:
            st.plotly_chart(rrg_chart(df, tails), use_container_width=True, config={"displayModeBar": False})
            st.caption("Each line is a sector's path; the big dot is now. Sectors usually move clockwise. "
                       "≈ = equal-weight composite of the index's stocks (no index history on Yahoo).")
        with right:
            t = pd.DataFrame({
                "Sector": df["label"], "Quadrant": df["quadrant"], "Next-up": df["score"],
                "RS-Ratio": df["rsr"], "RS-Mom": df["rsm"], "Today %": df["chg"], "1W %": df["r5"], "1M %": df["r20"],
                "Breadth %": df["breadth"], "Breadth Δ5d": df["thrust"], "Breakouts %": df["breakouts"],
                "F&O long/short": [f"{a}↑ {b}↓ of {n}" if n else "—"
                                   for a, b, n in zip(df["long_b"], df["short_b"], df["fno_n"])],
            })
            sty = t.style
            fn = getattr(sty, "map", None) or sty.applymap
            sty = fn(lambda v: f"color:{QUAD_COLOR.get(v, MUTED)};font-weight:600", subset=["Quadrant"])
            sty = fn(lambda v: f"color:{GREEN if v > 0 else RED if v < 0 else MUTED};font-weight:600"
                     if isinstance(v, float) and not pd.isna(v) else "", subset=["Today %", "1W %", "1M %", "Breadth Δ5d"])
            st.dataframe(sty, hide_index=True, use_container_width=True, height=38 + 35 * len(t), column_config={
                "Next-up": st.column_config.ProgressColumn(format="%+.0f", min_value=-100, max_value=100,
                                                           help="Next-up score, -100..+100"),
                "RS-Ratio": st.column_config.NumberColumn(format="%.2f", help=">100: beating NIFTY 50"),
                "RS-Mom": st.column_config.NumberColumn(format="%.2f", help=">100: lead over NIFTY 50 is growing"),
                "Today %": st.column_config.NumberColumn(format="%+.2f%%"),
                "1W %": st.column_config.NumberColumn(format="%+.1f%%"),
                "1M %": st.column_config.NumberColumn(format="%+.1f%%"),
                "Breadth %": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100,
                                                             help="Stocks above their 20 EMA"),
                "Breadth Δ5d": st.column_config.NumberColumn(format="%+.0f", help="Change in Breadth % vs 5 sessions ago"),
                "Breakouts %": st.column_config.NumberColumn(format="%.0f%%", help="Stocks at a 20D or 52W high today"),
                "F&O long/short": st.column_config.TextColumn(
                    help="F&O stocks in long build-up (price up, OI up >1%) / short build-up (price down, OI up >1%)"),
            })
            pick = st.selectbox("Score breakdown", df["label"], key="rot_pick")
            r = df[df["label"] == pick].iloc[0]
            parts = [("Rotation momentum", "p_rot", 25), ("RS-Ratio heading", "p_head", 10),
                     ("Breadth level", "p_breadth", 10), ("Breadth thrust", "p_thrust", 15),
                     ("Breakouts", "p_brk", 10), ("Acceleration", "p_accel", 15), ("F&O build-up", "p_fno", 15)]
            fig = go.Figure(go.Bar(x=[r[k] for _, k, _ in parts], y=[f"{n} (±{w})" for n, _, w in parts],
                                   orientation="h", marker_color=[GREEN if r[k] >= 0 else RED for _, k, _ in parts],
                                   text=[f"{r[k]:+.1f}" for _, k, _ in parts], textposition="outside"))
            fig.update_layout(template="plotly_dark", height=260, margin=dict(l=10, r=30, t=10, b=10),
                              paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                              xaxis=dict(range=[-27, 27], gridcolor="rgba(148,163,184,.12)"),
                              yaxis=dict(autorange="reversed"))
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
            st.caption(f"{pick}: {r['quadrant']}, {QUAD_NOTE[r['quadrant']]}.")

    body(tf, tail)


def render(refresh: int):
    header("🧭 Index Movers", refresh)
    cash = engine.cash
    grp = st.segmented_control("Group", list(GROUPS), default="Sectoral", key="idx_group") or "Sectoral"

    @st.fragment(run_every=max(refresh, 10))
    def panel(grp):
        df = to_frame(cash.indices)
        if df.empty:
            st.info("Loading index data from NSE…" + (f" ({cash.indices_err})" if cash.indices_err else ""))
            return
        k = st.columns(len(HEADLINE))
        for col, name in zip(k, HEADLINE):
            r = df[df["index"] == name]
            if len(r):
                r = r.iloc[0]
                chg = r["percentChange"]
                sub_color = (RED if chg > 0 else GREEN) if name == "INDIA VIX" else color(chg)
                col.markdown(card(name, fmt(r["last"]), fmt(chg, pct=True, sign=True), sub_color),
                             unsafe_allow_html=True)
        sect = df[df["key"] == "SECTORAL INDICES"]
        up = int((sect["percentChange"] > 0).sum())
        best, worst = sect.nlargest(1, "percentChange"), sect.nsmallest(1, "percentChange")
        when = f"NSE data at {cash.indices_time:%H:%M:%S}" if cash.indices_time is not None else ""
        if len(sect):
            st.markdown(f"**{up} of {len(sect)} sectors are up.** Leading: **{best.iloc[0]['index']}** "
                        f"({best.iloc[0]['percentChange']:+.2f}%), lagging: **{worst.iloc[0]['index']}** "
                        f"({worst.iloc[0]['percentChange']:+.2f}%).  <span style='color:{MUTED}'>{when}</span>",
                        unsafe_allow_html=True)
            st.plotly_chart(heatmap(sect), use_container_width=True, config={"displayModeBar": False})

        sel = df[df["key"].isin(GROUPS[grp])].drop_duplicates("index")
        left, right = st.columns([5, 6])
        with left:
            st.markdown(f"#### {grp}: % change today")
            st.plotly_chart(bar(sel), use_container_width=True, config={"displayModeBar": False})
        with right:
            st.markdown("#### Details")
            t = sel.sort_values("percentChange", ascending=False)[
                ["index", "last", "percentChange", "advances", "declines", "breadth", "from_high",
                 "perChange30d", "perChange365d"]].rename(columns={
                    "index": "Index", "last": "Last", "percentChange": "Chg %", "advances": "Up", "declines": "Down",
                    "breadth": "Breadth %", "from_high": "From 52W high %", "perChange30d": "30D %",
                    "perChange365d": "1Y %"})
            t.insert(1, "Scan", t["Index"].isin(cash.members).map({True: "✓", False: ""}))
            sty = t.style
            fn = getattr(sty, "map", None) or sty.applymap
            sty = fn(lambda v: f"color:{GREEN if v > 0 else RED if v < 0 else MUTED};font-weight:600"
                     if isinstance(v, float) and not pd.isna(v) else "", subset=["Chg %", "30D %", "1Y %"])
            st.dataframe(sty, hide_index=True, use_container_width=True, height=min(38 + 35 * len(t), 700),
                         column_config={
                             "Last": st.column_config.NumberColumn(format="%.2f"),
                             "Chg %": st.column_config.NumberColumn(format="%+.2f%%"),
                             "Up": st.column_config.NumberColumn(format="%d"),
                             "Down": st.column_config.NumberColumn(format="%d"),
                             "Breadth %": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100,
                                                                          help="Share of index stocks that are up"),
                             "From 52W high %": st.column_config.NumberColumn(format="%+.1f%%"),
                             "30D %": st.column_config.NumberColumn(format="%+.1f%%"),
                             "1Y %": st.column_config.NumberColumn(format="%+.1f%%"),
                             "Scan": st.column_config.TextColumn(help="✓ = stock-level momentum scan available"),
                         })

    panel(grp)

    st.divider()
    rotation_section(refresh)
    st.divider()

    st.markdown("#### 🔎 Scan an index's stocks")
    c1, c2 = st.columns([3, 1])
    pick = c1.selectbox("Index", list(cash.members) or ["NIFTY 50"], key="idx_pick", label_visibility="collapsed")
    if c2.button("Open in Stock Momentum →", use_container_width=True) and "stocks" in PAGES:
        st.session_state["stk_index"] = pick
        st.switch_page(PAGES["stocks"])
