"""Settings page: alerts, refresh, the F&O tab's thresholds, restart and app status."""
import streamlit as st
import streamlit.components.v1 as components

from live.indicators import MACD_RULES
from live.sidebar import _PERMISSION
from live.ui import engine, header, restart_control

# Settings live in plain session keys (not widget keys) so they survive while the Settings page isn't open.
DEFAULTS = {"alerts_on": True, "alert_sound": True, "alert_desktop": True, "alert_shorts": True, "refresh": 10}


def _toggle(label: str, key: str, help: str = ""):
    ss = st.session_state
    ss[key] = st.toggle(label, value=ss.get(key, DEFAULTS[key]), key=f"set_{key}", help=help or None)


def render(refresh: int):
    header("⚙️ Settings", refresh)
    ss = st.session_state
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("Alerts")
        _toggle("Pop-ups for buy / sell zones and exits", "alerts_on")
        _toggle("Sound", "alert_sound")
        _toggle("Desktop notifications", "alert_desktop")
        if ss.get("alert_desktop", True):
            components.html(_PERMISSION, height=38)
        _toggle("Show the sell zone (shorts)", "alert_shorts")
        st.subheader("Refresh")
        ss["refresh"] = st.select_slider("Refresh every", [5, 10, 30, 60], value=ss.get("refresh", 10),
                                         format_func=lambda s: f"{s}s", key="set_refresh")
        st.subheader("App")
        restart_control("settings_restart")
        st.caption(f"Engine: {engine.status} · data: {engine.source_label} · feed: {engine.ws_status} · "
                   f"watchdog: {engine.watchdog.get('state', '')}. Full status: F&O → Status.")
    with c2:
        st.subheader("F&O tab thresholds")
        st.caption("Used by the F&O tab's Trade Picks and signals. Smart Picks ignore these.")
        engine.settings["price_pct"] = st.number_input("Day move ≥ %", 0.1, 20.0, float(engine.settings["price_pct"]), 0.1)
        engine.settings["oi_pct"] = st.number_input("Futures OI rise ≥ %", 0.1, 100.0, float(engine.settings["oi_pct"]), 0.5)
        rules = {k: v[1] for k, v in MACD_RULES.items()}
        cur = engine.settings.get("macd_rule", "today0")
        engine.settings["macd_rule"] = st.radio("MACD rule", list(rules), format_func=rules.get,
                                                index=list(rules).index(cur) if cur in rules else 0)
        engine.settings["cross_within"] = st.slider("MACD cross within last N candles", 1, 8,
                                                    int(engine.settings["cross_within"]))
        engine.settings["use_rsi"] = st.toggle("Require 15m RSI ≥ level (≤ 100 − level for sells)",
                                               bool(engine.settings.get("use_rsi", True)))
        if engine.settings["use_rsi"]:
            engine.settings["rsi_level"] = st.slider("RSI level", 50, 80, int(engine.settings.get("rsi_level", 60)))
        engine.settings["use_sma"] = st.toggle("Require LTP above SMA 20D (below for sells)",
                                               bool(engine.settings.get("use_sma", True)))
    st.caption("Stock Market · Created by Saket ❤️ · signals only, no orders")
