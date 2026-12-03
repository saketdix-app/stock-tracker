"""Sidebar shown on every page: status, buying-zone alerts, and settings (collapsed)."""
import json

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from live.indicators import MACD_RULES
from live.ui import chart_link
from live.ui import GREEN, MUTED, RED, engine

# Runs inside Streamlit's same-origin component iframe and uses the parent page's window, so the sound and
# desktop notification come from the app tab itself (allowed once you've clicked anywhere on the page).
_JS = """
<script>
const P = window.parent;
function beep() {
  try {
    const C = P.AudioContext || P.webkitAudioContext; const c = new C();
    [0, 0.22, 0.44].forEach((t, i) => {
      const o = c.createOscillator(), g = c.createGain();
      o.type = "sine"; o.frequency.value = [660, 880, 1100][i];
      o.connect(g); g.connect(c.destination);
      g.gain.setValueAtTime(0.18, c.currentTime + t);
      g.gain.exponentialRampToValueAtTime(0.001, c.currentTime + t + 0.2);
      o.start(c.currentTime + t); o.stop(c.currentTime + t + 0.21);
    });
  } catch (e) {}
}
function notify(title, body) {
  try { if (P.Notification && P.Notification.permission === "granted") new P.Notification(title, {body: body}); }
  catch (e) {}
}
const A = __ALERTS__;
if (__SOUND__) beep();
if (__DESKTOP__) A.forEach(a => notify(a.title, a.body));
try {
  const base = P.document.title.replace(/^🔔 \\(\\d+\\) /, "");
  P.document.title = "🔔 (" + A.length + ") " + base;
  setTimeout(() => { P.document.title = base; }, 20000);
} catch (e) {}
</script>
"""

_PERMISSION = """
<div style="font-family:sans-serif;font-size:13px;color:#94a3b8">
<button id="b" style="background:#1f2937;color:#e5e7eb;border:1px solid #475569;border-radius:8px;padding:5px 10px;
 cursor:pointer;font-size:13px">🖥 Enable desktop notifications</button> <span id="s"></span></div>
<script>
const P = window.parent, s = document.getElementById("s"), b = document.getElementById("b");
function show() {
  const p = P.Notification ? P.Notification.permission : "unsupported";
  s.textContent = p === "granted" ? "on" : p === "denied" ? "blocked in browser settings" :
                  p === "unsupported" ? "not supported here" : "";
  b.style.display = p === "granted" || p === "unsupported" ? "none" : "inline-block";
  if (p === "granted") s.textContent = "🖥 Desktop notifications: on";
}
b.onclick = () => P.Notification.requestPermission().then(show);
show();
</script>
"""


def _alert_html(a: dict) -> str:
    long = a["side"] == "LONG"
    c = GREEN if long else RED
    t = pd.Timestamp(a["time"]).strftime("%H:%M")
    return (f"<div style='display:flex;justify-content:space-between;gap:6px;padding:5px 8px;margin:3px 0;"
            f"border-radius:8px;background:rgba(148,163,184,.07);border-left:3px solid {c};font-size:.82rem'>"
            f"<span><b>{chart_link(a['symbol'])}</b> <span style='color:{c}'>{'▲ buy zone' if long else '▼ sell zone'}</span></span>"
            f"<span style='color:{MUTED}'>{a['score']:.0f} · {t}</span></div>")


def render(refresh: int):
    ss = st.session_state
    ss.setdefault("alerts_on", True)
    ss.setdefault("alert_sound", True)
    ss.setdefault("alert_shorts", False)
    ss.setdefault("alert_desktop", True)

    with st.sidebar:
        @st.fragment(run_every=refresh)
        def live_panel():
            picks = getattr(engine, "picks", None)
            alerts = [a for a in (picks.alerts if picks else [])
                      if ss["alert_shorts"] or a["side"] == "LONG"]
            seen = ss.setdefault("alert_seen", {a["id"] for a in alerts})  # don't replay old alerts on page open
            new = [a for a in alerts if a["id"] not in seen]
            if new and ss["alerts_on"]:
                for a in new:
                    st.toast(f"🔔 **{a['symbol']}** in {'buying' if a['side'] == 'LONG' else 'selling'} zone · "
                             f"score {a['score']:.0f} · entry ≈ {a['entry']:.2f}, stop {a['stop']:.2f}, "
                             f"target {a['target']:.2f}", icon="🎯")
                payload = [{"title": f"{a['symbol']} in {'buying' if a['side'] == 'LONG' else 'selling'} zone",
                            "body": f"Score {a['score']:.0f} · entry {a['entry']:.2f} · stop {a['stop']:.2f} · "
                                    f"target {a['target']:.2f} · R:R {a['rr']:.1f}"} for a in new]
                components.html(_JS.replace("__ALERTS__", json.dumps(payload))
                                .replace("__SOUND__", "true" if ss["alert_sound"] else "false")
                                .replace("__DESKTOP__", "true" if ss["alert_desktop"] else "false"), height=0)
            seen.update(a["id"] for a in new)

            n = len(alerts)
            head = "🔔 Buying zone" + (" / selling zone" if ss["alert_shorts"] else "")
            st.markdown(f"**{head}** <span style='color:{MUTED}'>· {n} today</span>", unsafe_allow_html=True)
            if not ss["alerts_on"]:
                st.caption("Alerts are off (Settings).")
            if alerts:
                st.markdown("".join(_alert_html(a) for a in reversed(alerts[-6:])), unsafe_allow_html=True)
                if n > 6:
                    st.caption(f"+{n - 6} earlier. All of them are in Trade Picks → Track record.")
            else:
                st.caption("No stock has reached Ready yet today. You'll get a pop-up and a sound when one does.")

        live_panel()

        with st.expander("⚙️ Settings"):
            st.toggle("Alerts", key="alerts_on")
            st.toggle("Sound", key="alert_sound")
            st.toggle("Desktop notifications", key="alert_desktop")
            if ss["alert_desktop"]:
                components.html(_PERMISSION, height=38)
            st.toggle("Include selling zone (shorts)", key="alert_shorts")
            st.divider()
            st.select_slider("Refresh every", [5, 10, 30, 60], value=10, format_func=lambda s: f"{s}s", key="refresh")
            st.divider()
            st.caption("**F&O thresholds** (all pages and all open tabs)")
            engine.settings["price_pct"] = st.number_input("Day move ≥ %", 0.1, 20.0,
                                                           float(engine.settings["price_pct"]), 0.1)
            engine.settings["oi_pct"] = st.number_input("Futures OI rise ≥ %", 0.1, 100.0,
                                                        float(engine.settings["oi_pct"]), 0.5)
            rules = {k: v[1] for k, v in MACD_RULES.items()}
            cur = engine.settings.get("macd_rule", "today0")
            engine.settings["macd_rule"] = st.radio(
                "MACD rule", list(rules), format_func=rules.get,
                index=list(rules).index(cur) if cur in rules else 0,
                help="MACD line = 12 EMA − 26 EMA; signal line = 9-period EMA of the MACD line. Crossing above 0 "
                     "gives BUY, below 0 gives SELL. 'MACD crosses signal line' is the earliest, fastest turn.")
            engine.settings["cross_within"] = st.slider("MACD cross within last N candles", 1, 8,
                                                        int(engine.settings["cross_within"]))
            engine.settings["use_rsi"] = st.toggle("Require 15m RSI ≥ level (≤ 100 − level for SELL) · signals and Ready picks",
                                                   bool(engine.settings.get("use_rsi", True)))
            if engine.settings["use_rsi"]:
                engine.settings["rsi_level"] = st.slider("RSI level", 50, 80, int(engine.settings.get("rsi_level", 60)))
            engine.settings["use_sma"] = st.toggle("Require LTP above SMA 20D (below for SELL) · signals and Ready picks",
                                                   bool(engine.settings.get("use_sma", True)))
        st.caption("Stock Market · Created by Saket ❤️ · signals only, no orders")
