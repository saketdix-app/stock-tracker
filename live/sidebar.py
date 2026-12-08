"""Sidebar shown on every page: status, buying-zone alerts, and settings (collapsed)."""
import json

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from live.indicators import MACD_RULES
from live.ui import chart_link
from live.ui import AMBER, GREEN, MUTED, RED, engine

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


ZONE_HELP = """
**Zone:** a stock enters the 🟢 buy zone (LONG) or 🔴 sell zone (SHORT) when it reaches **Ready** in Trade Picks:
score ≥ 65, a fresh 15m MACD zero cross, matching OI build-up (long build-up to buy, short build-up to sell),
RSI past 60 (40 for sells), LTP on the right side of SMA 20D, between 09:30 and 14:45.
Entry = the price at that moment.

**Exit**, whichever comes first:
1. **Stop**: starts at the pick's stop, moves to the entry once the trade is 1R in profit, and to +1R once it is 2R in profit.
2. **Target**: the pick's target level.
3. **MACD reversed**: the 15m MACD line closes back on the other side of 0.
4. **Time**: 15:15 IST, before the F&O close.

The P&L shown assumes you entered at the alert price. Signals only: the app never places orders.
"""


def _zone_html(a: dict, t: dict) -> str:
    long = a["side"] == "LONG"
    c = GREEN if long else RED
    tm = pd.Timestamp(a["time"]).strftime("%H:%M")
    last = t.get("last") if t else None
    pnl = t.get("pnl") if t and t.get("pnl") is not None else \
        ((1 if long else -1) * (last / a["entry"] - 1) * 100 if last and a["entry"] else None)
    pc = MUTED if pnl is None else GREEN if pnl > 0 else RED if pnl < 0 else MUTED
    if t and t.get("exit"):
        px = t.get("exit_px")
        good = (t.get("pnl") or 0) >= 0
        state = (f"<span style='color:{GREEN if good else RED};font-weight:700'>EXIT</span> "
                 f"<span style='color:{MUTED}'>{t['exit']} @ {px:.2f} · {pd.Timestamp(t['exit_time']).strftime('%H:%M')}</span>")
    else:
        stop = (t or {}).get("trail") or a["stop"]
        state = (f"<span style='color:{AMBER};font-weight:700'>HOLD</span> "
                 f"<span style='color:{MUTED}'>stop {stop:.2f} · target {a['target']:.2f}</span>")
    pnl_s = f"<span style='color:{pc};font-weight:600'>{pnl:+.2f}%</span>" if pnl is not None else ""
    return (f"<div style='padding:5px 8px;margin:3px 0;border-radius:8px;background:rgba(148,163,184,.07);"
            f"border-left:3px solid {c};font-size:.8rem;line-height:1.35'>"
            f"<div style='display:flex;justify-content:space-between;gap:6px'>"
            f"<span><b>{chart_link(a['symbol'])}</b> <span style='color:{c}'>{'▲ buy' if long else '▼ sell'}</span> "
            f"<span style='color:{MUTED}'>{tm}</span></span>{pnl_s}</div>"
            f"<div style='color:{MUTED}'>in {a['entry']:.2f}" + (f" → {last:.2f}" if last else "") + "</div>"
            f"<div>{state}</div></div>")


def render(refresh: int):
    ss = st.session_state
    ss.setdefault("alerts_on", True)
    ss.setdefault("alert_sound", True)
    ss.setdefault("alert_shorts", True)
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

            # exit signals: pop-up + sound, once each
            exits = [x for x in (picks.exits if picks else []) if ss["alert_shorts"] or x["side"] == "LONG"]
            xseen = ss.setdefault("exit_seen", {x["id"] for x in exits})
            xnew = [x for x in exits if x["id"] not in xseen]
            if xnew and ss["alerts_on"]:
                for x in xnew:
                    st.toast(f"🚪 **Exit {x['symbol']}** ({'long' if x['side'] == 'LONG' else 'short'}): {x['reason']} "
                             f"@ {x['px']:.2f} · {x['pnl']:+.2f}%", icon="🚪")
                components.html(_JS.replace("__ALERTS__", json.dumps(
                    [{"title": f"Exit {x['symbol']}: {x['reason']}", "body": f"@ {x['px']:.2f} · {x['pnl']:+.2f}%"}
                     for x in xnew]))
                                .replace("__SOUND__", "true" if ss["alert_sound"] else "false")
                                .replace("__DESKTOP__", "true" if ss["alert_desktop"] else "false"), height=0)
            xseen.update(x["id"] for x in xnew)

            track = picks.track if picks else {}
            if not ss["alerts_on"]:
                st.caption("Pop-ups are off (Settings).")
            sides = [("LONG", "🟢 Buy zone")] + ([("SHORT", "🔴 Sell zone")] if ss["alert_shorts"] else [])
            for side, title in sides:
                lst = [a for a in alerts if a["side"] == side]
                live = [a for a in lst if not (track.get(a.get("key", "")) or {}).get("exit")]
                st.markdown(f"**{title}** <span style='color:{MUTED}'>· {len(live)} hold · {len(lst) - len(live)} exited"
                            f"</span>", unsafe_allow_html=True)
                if not lst:
                    st.caption("None yet today.")
                    continue
                newest = sorted(lst, key=lambda a: a["time"], reverse=True)
                order = [a for a in newest if a in live] + [a for a in newest if a not in live]  # holding first
                st.markdown("".join(_zone_html(a, track.get(a.get("key", ""))) for a in order[:8]),
                            unsafe_allow_html=True)
                if len(order) > 8:
                    st.caption(f"+{len(order) - 8} more in Trade Picks → Track record.")
            with st.popover("ℹ️ How zones and exits work", use_container_width=True):
                st.markdown(ZONE_HELP)

        live_panel()

        with st.expander("⚙️ Settings"):
            st.toggle("Alerts", key="alerts_on")
            st.toggle("Sound", key="alert_sound")
            st.toggle("Desktop notifications", key="alert_desktop")
            if ss["alert_desktop"]:
                components.html(_PERMISSION, height=38)
            st.toggle("Show selling zone (shorts)", key="alert_shorts")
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
        from live.ui import restart_control
        restart_control("side_restart")
        st.caption("Stock Market · Created by Saket ❤️ · signals only, no orders")
