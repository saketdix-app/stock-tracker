"""
Shared indicators and the candlestick chart used on every page.

Indicators
    SMA 20 / SMA 50     simple moving averages of the close (on daily charts: 20 and 50 days; on 15m charts the
                        daily SMA 20 / 50 are drawn as step lines, one level per day)
    RSI(14)             Wilder's RSI. Marker when it crosses ABOVE 60 (momentum turning strong)
    MACD(12,26,9)       MACD line, signal line, histogram. Markers when the SIGNAL line crosses 0
                        (above = trend turning up, below = turning down), plus the usual MACD/signal crosses
"""
from typing import Optional

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .indicators import macd

GREEN, RED, AMBER, MUTED = "#22c55e", "#ef4444", "#f59e0b", "#94a3b8"
BLUE, VIOLET, PINK = "#38bdf8", "#a78bfa", "#f472b6"
RSI_LEVEL = 60


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, 1e-12))


def cross_up(s: pd.Series, level: float = 0.0) -> pd.Series:
    return (s.shift(1) <= level) & (s > level)


def cross_down(s: pd.Series, level: float = 0.0) -> pd.Series:
    return (s.shift(1) >= level) & (s < level)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """df has lowercase open/high/low/close/volume. Adds sma20, sma50, sma200, rsi, macd, signal, hist and flags."""
    df = df.copy()
    c = df["close"]
    df["sma20"], df["sma50"], df["sma200"] = c.rolling(20).mean(), c.rolling(50).mean(), c.rolling(200).mean()
    df["rsi"] = rsi(c)
    df = df.join(macd(c)) if "macd" not in df else df
    df["rsi60_up"] = cross_up(df["rsi"], RSI_LEVEL)
    df["sig0_up"], df["sig0_dn"] = cross_up(df["signal"]), cross_down(df["signal"])
    df["macd_bull"], df["macd_bear"] = cross_up(df["hist"]), cross_down(df["hist"])
    return df


def daily_sma_steps(daily: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Daily SMA 20 / 50 (from a daily frame with a 'close' column) spread over intraday bar times."""
    c = daily["close"]
    s = pd.DataFrame({"sma20d": c.rolling(20).mean(), "sma50d": c.rolling(50).mean()})
    s.index = pd.to_datetime([pd.Timestamp(x).date() for x in s.index])
    days = pd.to_datetime([t.date() for t in index])
    return s.reindex(days).set_axis(index)


def chart(df: pd.DataFrame, name: str, daily: bool, sma_steps: Optional[pd.DataFrame] = None,
          height: int = 820) -> go.Figure:
    """df: indicator frame from add_indicators (already cut to the range to show)."""
    df = df.copy()
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    fig = make_subplots(rows=4, cols=1, shared_xaxes=True, vertical_spacing=0.025,
                        row_heights=[0.52, 0.1, 0.17, 0.21])
    fig.add_trace(go.Candlestick(x=df.index, open=df.open, high=df.high, low=df.low, close=df.close, name=name,
                                 increasing_line_color=GREEN, decreasing_line_color=RED,
                                 increasing_fillcolor=GREEN, decreasing_fillcolor=RED), 1, 1)
    if daily:
        for col, label, colr in (("sma20", "SMA 20D", BLUE), ("sma50", "SMA 50D", AMBER), ("sma200", "SMA 200D", VIOLET)):
            if df[col].notna().any():
                fig.add_trace(go.Scatter(x=df.index, y=df[col], name=label, line=dict(color=colr, width=1.5)), 1, 1)
    elif sma_steps is not None:
        st_ = sma_steps.copy()
        if getattr(st_.index, "tz", None) is not None:
            st_.index = st_.index.tz_localize(None)
        for col, label, colr in (("sma20d", "SMA 20D", BLUE), ("sma50d", "SMA 50D", AMBER)):
            if col in st_ and st_[col].notna().any():
                fig.add_trace(go.Scatter(x=st_.index, y=st_[col], name=label, line=dict(color=colr, width=1.5, shape="hv",
                                                                                         dash="dot")), 1, 1)

    def marks(mask, y, sym, colr, label, row, size=10):
        d = df[mask.fillna(False)]
        if len(d):
            fig.add_trace(go.Scatter(x=d.index, y=y(d), mode="markers", name=label,
                                     marker=dict(symbol=sym, size=size, color=colr, line=dict(width=1, color="#0b1220"))),
                          row, 1)

    rng = (df.high - df.low).median() or (df.close.median() * 0.01)
    marks(df["macd_bull"], lambda d: d.low - 0.6 * rng, "triangle-up", GREEN, "MACD bull cross", 1)
    marks(df["macd_bear"], lambda d: d.high + 0.6 * rng, "triangle-down", RED, "MACD bear cross", 1)
    marks(df["rsi60_up"], lambda d: d.low - 1.4 * rng, "diamond", VIOLET, "RSI ↑ 60", 1)
    marks(df["sig0_up"], lambda d: d.low - 2.2 * rng, "star", AMBER, "Signal ↑ 0", 1, 12)
    marks(df["sig0_dn"], lambda d: d.high + 1.4 * rng, "star", PINK, "Signal ↓ 0", 1, 12)

    fig.add_trace(go.Bar(x=df.index, y=df.volume, name="Volume", opacity=0.55, showlegend=False,
                         marker_color=[GREEN if c >= o else RED for o, c in zip(df.open, df.close)]), 2, 1)

    fig.add_trace(go.Scatter(x=df.index, y=df["rsi"], name="RSI 14", line=dict(color="#e2e8f0", width=1.3)), 3, 1)
    fig.add_hline(y=RSI_LEVEL, line=dict(color=VIOLET, width=1.2), row=3, col=1)
    for lvl in (70, 30):
        fig.add_hline(y=lvl, line=dict(color="rgba(148,163,184,.4)", dash="dot"), row=3, col=1)
    marks(df["rsi60_up"], lambda d: d["rsi"], "diamond", VIOLET, "RSI ↑ 60 ", 3)

    fig.add_trace(go.Bar(x=df.index, y=df["hist"], name="Histogram", opacity=0.55, showlegend=False,
                         marker_color=[GREEN if h >= 0 else RED for h in df["hist"].fillna(0)]), 4, 1)
    fig.add_trace(go.Scatter(x=df.index, y=df["macd"], name="MACD", line=dict(color=BLUE, width=1.5)), 4, 1)
    fig.add_trace(go.Scatter(x=df.index, y=df["signal"], name="Signal", line=dict(color=AMBER, width=1.4)), 4, 1)
    fig.add_hline(y=0, line=dict(color="rgba(148,163,184,.6)", width=1), row=4, col=1)
    marks(df["sig0_up"], lambda d: d["signal"], "star", AMBER, "Signal ↑ 0 ", 4, 12)
    marks(df["sig0_dn"], lambda d: d["signal"], "star", PINK, "Signal ↓ 0 ", 4, 12)

    for tr in fig.data:  # one legend entry per marker type
        if tr.name and tr.name.endswith(" "):
            tr.showlegend = False
    fig.update_layout(template="plotly_dark", height=height, margin=dict(l=10, r=10, t=10, b=10),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", hovermode="x unified",
                      xaxis_rangeslider_visible=False, legend=dict(orientation="h", y=1.04, x=0, font=dict(size=11)))
    breaks = [dict(bounds=["sat", "mon"])]
    if not daily:
        breaks.append(dict(bounds=[15.5, 9.25], pattern="hour"))
    fig.update_xaxes(rangebreaks=breaks, gridcolor="rgba(148,163,184,.12)")
    fig.update_yaxes(gridcolor="rgba(148,163,184,.12)")
    fig.update_yaxes(title_text="RSI", row=3, col=1, range=[0, 100])
    fig.update_yaxes(title_text="MACD", row=4, col=1)
    return fig


def daily_frame(cash, sym: str) -> pd.DataFrame:
    """Daily candles (completed sessions from Yahoo) plus today's live bar, lowercase columns, naive date index."""
    df = cash.daily.get(sym)
    if df is None or df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].copy()
    df.index = pd.to_datetime([pd.Timestamp(x).date() for x in df.index])
    q = cash.quotes.get(sym) or {}
    now = pd.Timestamp.now(tz="Asia/Kolkata")
    if q.get("ltp") and now.weekday() < 5:
        ltp = q["ltp"]
        df.loc[pd.Timestamp(now.date())] = [q.get("open") or ltp, q.get("high") or ltp, q.get("low") or ltp, ltp,
                                            q.get("volume") or 0]
    return df
