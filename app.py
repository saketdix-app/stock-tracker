"""
MACD Crossover Scanner — NSE F&O stocks (or any custom watchlist)
Run:  ./run.sh     (or: streamlit run app.py)
"""
from datetime import datetime, time

import pandas as pd
import plotly.graph_objects as go
import pytz
import streamlit as st
from plotly.subplots import make_subplots

from nse import get_fno_symbols, to_yahoo
from scanner import DEFAULT_WATCHLIST, TIMEFRAMES, scan

IST = "Asia/Kolkata"
st.set_page_config(page_title="MACD Crossover Scanner", page_icon="📈", layout="wide")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def load_fno(force: bool = False):
    return get_fno_symbols(force=force)


# ---------------- Sidebar ----------------
st.sidebar.title("⚙️ Scanner settings")

market = st.sidebar.radio("Universe", ["NSE F&O stocks", "Custom watchlist"])
if market == "NSE F&O stocks":
    try:
        fno = load_fno()
    except Exception as e:
        st.sidebar.error(str(e))
        fno = []
    if st.sidebar.button("Reload F&O list from NSE"):
        load_fno.clear()
        fno = load_fno(force=True)
    st.sidebar.caption(f"{len(fno)} stocks loaded from the NSE F&O underlying list.")
    exclude = st.sidebar.multiselect("Exclude symbols", fno)
    symbols = [s for s in fno if s not in exclude]
    tickers = to_yahoo(symbols)
    tz, suffix, tz_label = IST, ".NS", "IST"
    default_tfs = ["15m"]
else:
    watch_text = st.sidebar.text_area(
        "Watchlist (comma / space / newline separated)",
        value=", ".join(DEFAULT_WATCHLIST), height=160,
        help="Yahoo symbols: AAPL, RELIANCE.NS (NSE), TCS.BO (BSE), VOD.L, ...",
    )
    tickers = sorted({t.strip().upper() for t in watch_text.replace("\n", ",").replace(" ", ",").split(",") if t.strip()})
    tz, suffix, tz_label = None, "", "UTC"
    default_tfs = list(TIMEFRAMES)

timeframes = st.sidebar.multiselect("Timeframes", list(TIMEFRAMES), default=default_tfs)

st.sidebar.subheader("MACD crossover")
cross_label = st.sidebar.radio("Cross type", ["MACD line crosses 0", "MACD line crosses Signal line"])
cross_type = "zero" if cross_label.endswith("0") else "signal"
direction_label = st.sidebar.radio("Direction", ["Bullish (up)", "Bearish (down)", "Both"])
direction = {"Bullish (up)": "bullish", "Bearish (down)": "bearish", "Both": "both"}[direction_label]
cross_lookback = st.sidebar.slider("Crossed within last N candles", 1, 10, 2)
completed_only = st.sidebar.checkbox("Use completed candles only", value=True,
                                     help="Ignore the candle still forming, so signals don't flicker.")

st.sidebar.subheader("Confirmation filters")
use_price = st.sidebar.checkbox("Require price move", value=False)
min_change = st.sidebar.number_input("Min price move %", value=2.0, step=0.5, disabled=not use_price)
basis_label = st.sidebar.selectbox("Price move measured from",
                                   ["Previous day close", "Today's open", "Last N candles"],
                                   disabled=not use_price)
change_basis = {"Previous day close": "prev_close", "Today's open": "today_open", "Last N candles": "bars"}[basis_label]
change_bars = st.sidebar.slider("N candles", 1, 30, 6, disabled=not (use_price and change_basis == "bars"))
use_volume = st.sidebar.checkbox("Require volume spike", value=False)
min_vol_ratio = st.sidebar.number_input("Min volume vs 20-candle avg (x)", value=1.5, step=0.1,
                                        disabled=not use_volume)

st.sidebar.subheader("Display")
show_all = st.sidebar.checkbox("Also show non-matching stocks", value=False)
auto_refresh = st.sidebar.checkbox("Auto-refresh", value=True)
refresh_sec = st.sidebar.select_slider("Refresh every (seconds)", [30, 60, 120, 300, 600], value=60)

criteria = dict(
    cross_type=cross_type, direction=direction, cross_lookback=cross_lookback,
    use_price=use_price, min_change_pct=min_change, change_basis=change_basis, change_bars=change_bars,
    use_volume=use_volume, min_vol_ratio=min_vol_ratio,
)


@st.cache_data(ttl=55, show_spinner=False)
def cached_scan(tickers_key, timeframe, tz, completed_only, suffix, criteria_key):
    return scan(list(tickers_key), timeframe, tz=tz, completed_only=completed_only,
                strip_suffix=suffix, **dict(criteria_key))


def nse_status() -> str:
    now = datetime.now(pytz.timezone(IST))
    if now.weekday() < 5 and time(9, 15) <= now.time() <= time(15, 30):
        return "🟢 NSE market open"
    return "🔴 NSE market closed (showing last session's candles)"


def chart(df: pd.DataFrame, ticker: str, tf: str) -> go.Figure:
    df = df.tail(150).copy()
    # Use bar labels as categories so overnight/weekend gaps disappear on any exchange.
    df.index = df.index.strftime("%b %d %H:%M")
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, row_heights=[0.55, 0.2, 0.25],
                        vertical_spacing=0.03)
    fig.add_trace(go.Candlestick(x=df.index, open=df["Open"], high=df["High"], low=df["Low"],
                                 close=df["Close"], name="Price"), row=1, col=1)
    colors = ["#26a69a" if c >= o else "#ef5350" for c, o in zip(df["Close"], df["Open"])]
    fig.add_trace(go.Bar(x=df.index, y=df["Volume"], marker_color=colors, name="Volume"), row=2, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["AvgVol"], line=dict(color="orange", width=1),
                             name="Avg vol"), row=2, col=1)
    hist_colors = ["#26a69a" if h >= 0 else "#ef5350" for h in df["Hist"]]
    fig.add_trace(go.Bar(x=df.index, y=df["Hist"], marker_color=hist_colors, name="Hist"), row=3, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["MACD"], line=dict(color="#2962ff", width=1.5),
                             name="MACD"), row=3, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["Signal"], line=dict(color="#ff6d00", width=1.2),
                             name="Signal"), row=3, col=1)
    fig.add_hline(y=0, line_dash="dot", line_color="gray", row=3, col=1)
    fig.update_xaxes(type="category", nticks=10, rangeslider_visible=False)
    fig.update_layout(title=f"{ticker} — {tf}", height=650, showlegend=False,
                      margin=dict(l=10, r=10, t=40, b=10))
    return fig


def render():
    st.title("📈 MACD Crossover Scanner")
    rules = [f"MACD(12,26,9) line crossed {'0' if cross_type == 'zero' else 'Signal line'} "
             f"({direction}) within last {cross_lookback} candle(s)"]
    if use_price:
        rules.append(f"price move ≥ {min_change}% ({basis_label.lower()})")
    if use_volume:
        rules.append(f"volume ≥ {min_vol_ratio}× 20-candle avg")
    status = nse_status() + " • " if market == "NSE F&O stocks" else ""
    st.caption(f"{status}{' • '.join(rules)}. Candles: Yahoo Finance. "
               f"Last scan: {datetime.now().strftime('%H:%M:%S')}")

    if not tickers or not timeframes:
        st.info("Add tickers and select at least one timeframe in the sidebar.")
        return

    tickers_key = tuple(tickers)
    criteria_key = tuple(sorted(criteria.items()))

    tabs = st.tabs([f"{tf} chart" for tf in timeframes])
    for tab, tf in zip(tabs, timeframes):
        with tab:
            with st.spinner(f"Scanning {len(tickers)} stocks on {tf}..."):
                try:
                    table, bars = cached_scan(tickers_key, tf, tz, completed_only, suffix, criteria_key)
                except Exception as e:  # network / Yahoo errors
                    st.error(f"Failed to fetch data: {e}")
                    continue

            if table.empty:
                st.warning("No data returned. Check your internet connection or tickers.")
                continue

            matches = table[table["match"]]
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Matches", len(matches))
            c2.metric("Bullish", int((matches["Cross"] == "Bullish").sum()))
            c3.metric("Bearish", int((matches["Cross"] == "Bearish").sum()))
            c4.metric("Scanned", f"{len(table)}/{len(tickers)}")

            view = table if show_all else matches
            ts_col = f"Last candle ({tz_label})"
            if view.empty:
                st.info("No stocks match right now. Widen 'Crossed within last N candles' or "
                        "tick 'Also show non-matching stocks'.")
            else:
                shown = view.drop(columns=["match"]).rename(columns={"Last candle": ts_col})
                st.dataframe(
                    shown,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Change %": st.column_config.NumberColumn(format="%.2f%%"),
                        "Vol x Avg": st.column_config.NumberColumn(format="%.2fx"),
                        ts_col: st.column_config.DatetimeColumn(format="MMM D HH:mm"),
                    },
                )
                st.download_button("Download CSV", shown.to_csv(index=False),
                                   file_name=f"macd_cross_{tf}_{datetime.now():%Y%m%d_%H%M}.csv",
                                   key=f"dl_{tf}")

            options = list(view["Ticker"]) if not view.empty else list(table["Ticker"])
            pick = st.selectbox("Chart stock", options, key=f"pick_{tf}")
            if pick in bars:
                st.plotly_chart(chart(bars[pick], pick, tf), use_container_width=True)


if auto_refresh and hasattr(st, "fragment"):
    st.fragment(run_every=refresh_sec)(render)()
else:
    render()
