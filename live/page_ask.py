"""
Ask NSE: chat with Claude, which answers from NSE's official MCP servers and this app's own picks.

    Claude (Anthropic API, MCP connector) <-> mcp.nseindia.in
        cm-market      live NSE cash market: gainers / losers, stock quotes, indices, market wrap, breadth
        nse-bhavcopy   NSE bhavcopy history: OHLCV, 52-week high / low, volume, moving averages, index history
    Anthropic connects to the MCP servers on its side; this app only sends the question and shows the answer.

Needs ANTHROPIC_API_KEY in .env (console.anthropic.com). Billed per question by Anthropic, separately from any Claude
subscription. Optional: ASK_MODEL (default claude-opus-5-5), ASK_EFFORT (low | medium | high, default low).
Information only, not investment advice. The app never places orders.
"""
import os
from typing import Iterator

import pandas as pd
import streamlit as st

from live.ui import engine, header

MODEL = os.getenv("ASK_MODEL", "claude-opus-5-5")
EFFORT = os.getenv("ASK_EFFORT", "low")
# USD per million tokens (input, output, cache read, cache write) for the cost line under each answer
PRICES = {"claude-opus-5-5": (4.0, 20.0, 0.20, 5.0), "claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.5),
          "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125)}
MCP_SERVERS = [
    {"type": "url", "url": "https://mcp.nseindia.in/cmmkt/mcp", "name": "nse-cm-market"},
    {"type": "url", "url": "https://mcp.nseindia.in/bhavcopy/cm/mcp", "name": "nse-bhavcopy"},
]
BETAS = ["mcp-client-2025-11-20", "server-side-fallback-2026-07-01"]
SYSTEM = """You are the market assistant inside "Stock Market", a personal NSE dashboard for an Indian F&O trader.

Data:
- Use the NSE MCP tools for facts: nse-cm-market for live cash-market data (quotes, gainers/losers, indices, market
  wrap, breadth, India VIX) and nse-bhavcopy for history (daily OHLCV, 52-week high/low, volume, moving averages,
  index history). Fetch instead of guessing; never invent prices or numbers.
- Each question may carry an <app_data> block: the app's own live state (Trade Picks scores, buy/sell zone stocks with
  entry, stop, target and exit status, the F&O universe). Use it when the question is about the app's picks or signals.
- NSE trades 09:15-15:30 IST, Monday to Friday. Outside those hours live data is the last close; say so.
- Say what time the data is from when it matters.

Answers:
- Short and direct. Lead with the answer, then a compact markdown table when comparing several stocks.
- Prices in rupees with 2 decimals; percentages with a sign.
- You give information, not personalised investment advice. Don't tell the user to buy or sell; you can explain what
  the data and the app's rules show. Nothing here places orders.
"""
EXAMPLES = ["How is the market today? Give me a quick wrap.",
            "Top 5 F&O gainers and losers right now, with volume",
            "Which stocks in the buy zone are closest to their target?",
            "Compare APOLLOHOSP with NIFTY 50 over the last month"]


def _app_data() -> str:
    """Compact snapshot of the app's own state, sent with each question."""
    now = pd.Timestamp.now(tz="Asia/Kolkata")
    lines = [f"time {now:%a %d %b %Y %H:%M} IST · feed {engine.status} · {len(engine.stocks)} F&O stocks tracked"]
    p = getattr(engine, "picks", None)
    if p and p.rows:
        top = [r for r in p.rows if r["status"] in ("Ready", "Watch")][:15]
        if top:
            lines.append("Trade Picks (status, symbol, side, score, LTP, fut LTP, stop, target, why):")
            for r in top:
                f2 = lambda v: f"{v:.2f}" if v else "—"  # noqa: E731
                lines.append(f"  {r['status']} {r['symbol']} {r['side']} {r['score']:.0f} ltp {f2(r['ltp'])} "
                             f"fut {f2(r['fut_ltp'])} stop {f2(r['stop'])} target {f2(r['target'])} | {r['why']}")
        zone = [t for t in p.track.values() if t.get("status") == "Ready"]
        if zone:
            lines.append("Buy/sell zone today (symbol, side, entry time, entry, last, stop now, target, state):")
            for t in zone:
                state = f"EXIT {t['exit']} @ {t['exit_px']:.2f}" if t.get("exit") else "HOLD"
                lines.append(f"  {t['symbol']} {t['side']} {t['time'][11:16]} entry {t['entry']:.2f} last {t['last']:.2f} "
                             f"stop {t.get('trail', t['stop']):.2f} target {t['target']:.2f} {state}")
    return "<app_data>\n" + "\n".join(lines) + "\n</app_data>"


def _cost(u) -> float:
    pin, pout, pread, pwrite = PRICES.get(MODEL, PRICES["claude-opus-5-5"])
    return ((u.input_tokens or 0) * pin + (u.output_tokens or 0) * pout
            + (getattr(u, "cache_read_input_tokens", 0) or 0) * pread
            + (getattr(u, "cache_creation_input_tokens", 0) or 0) * pwrite) / 1e6


def _ask(client, messages: list, status) -> Iterator[str]:
    """Stream one answer. Shows each NSE tool Claude calls; resumes a paused turn (long tool runs) up to 3 times."""
    ss = st.session_state
    for _ in range(4):
        with client.beta.messages.stream(
            model=MODEL, max_tokens=16000, betas=BETAS, fallbacks="default",
            system=SYSTEM, cache_control={"type": "ephemeral"},
            output_config={"effort": EFFORT},
            mcp_servers=MCP_SERVERS,
            tools=[{"type": "mcp_toolset", "mcp_server_name": s["name"]} for s in MCP_SERVERS],
            messages=messages,
        ) as stream:
            for event in stream:
                if event.type == "content_block_start" and event.content_block.type == "mcp_tool_use":
                    b = event.content_block
                    status.update(label=f"Fetching from NSE: {b.name}")
                    status.write(f"🔧 `{b.server_name}` → **{b.name}**")
                elif event.type == "text":
                    yield event.text
            final = stream.get_final_message()
        messages.append({"role": "assistant", "content": final.content})
        ss["ask_cost"] = ss.get("ask_cost", 0.0) + _cost(final.usage)
        ss["ask_last"] = final.usage
        if final.stop_reason == "refusal":
            yield "\n\n_Claude declined to answer this one. Try rephrasing the question._"
            return
        if final.stop_reason == "max_tokens":
            yield "\n\n_(answer cut off at the length limit)_"
            return
        if final.stop_reason != "pause_turn":
            return
        status.update(label="Still working…")


def render(refresh: int):
    header("💬 Ask NSE", refresh)
    st.caption("Ask in plain words. Claude answers from **NSE's official data servers** (live market + bhavcopy history) "
               "and this app's own Trade Picks and buy/sell zones. Information only, not investment advice.")
    if not os.getenv("ANTHROPIC_API_KEY"):
        st.warning("Add your Anthropic API key to use Ask NSE.")
        st.markdown(
            "1. Create a key at **console.anthropic.com** → API keys (billed per question, separate from a Claude "
            "subscription).\n"
            "2. Add it to `.env` in the project folder: `ANTHROPIC_API_KEY=...`\n"
            "3. Restart the app: `docker compose up -d`\n\n"
            "The key stays in `.env` on your Mac, like your broker keys; `.env` is never committed to git.")
        return
    import anthropic
    client = anthropic.Anthropic()

    ss = st.session_state
    ss.setdefault("ask_msgs", [])   # what is sent to Claude (incl. app data and tool blocks)
    ss.setdefault("ask_view", [])   # what is shown: (role, text, note)
    top = st.columns([5, 1])
    top[0].caption(f"Model `{MODEL}` · effort `{EFFORT}` · this chat so far ≈ **${ss.get('ask_cost', 0.0):.3f}**")
    if top[1].button("🧹 New chat", use_container_width=True, help="Start over (also keeps each question cheaper)"):
        ss["ask_msgs"], ss["ask_view"], ss["ask_cost"] = [], [], 0.0
        st.rerun()

    for role, text, note in ss["ask_view"]:
        with st.chat_message(role):
            st.markdown(text)
            if note:
                st.caption(note)

    q = st.chat_input("e.g. Which F&O stocks are near their 52-week high with rising volume?")
    if not ss["ask_view"] and not q:
        st.markdown("**Try:**")
        cols = st.columns(2)
        for i, ex in enumerate(EXAMPLES):
            if cols[i % 2].button(ex, key=f"ask_ex{i}", use_container_width=True):
                q = ex
    if not q:
        return

    with st.chat_message("user"):
        st.markdown(q)
    n0 = len(ss["ask_msgs"])
    ss["ask_msgs"].append({"role": "user", "content": [{"type": "text", "text": _app_data()},
                                                         {"type": "text", "text": q}]})
    with st.chat_message("assistant"):
        status = st.status("Thinking…", expanded=False)
        before = ss.get("ask_cost", 0.0)
        err = None
        try:
            text = st.write_stream(_ask(client, ss["ask_msgs"], status))
        except anthropic.AuthenticationError:
            err = "The Anthropic API key in .env was rejected. Check it and restart the app."
        except anthropic.RateLimitError:
            err = "Rate limited by Anthropic. Wait a minute and ask again."
        except anthropic.APIStatusError as e:
            err = f"Anthropic API error {e.status_code}: {e.message}"
        except anthropic.APIConnectionError:
            err = "Couldn't reach the Anthropic API. Check the internet connection."
        if err:
            status.update(label="Error", state="error")
            st.error(err)
            del ss["ask_msgs"][n0:]  # drop the unanswered question so the conversation stays valid
            return
        status.update(label="Done", state="complete")
        u = ss.get("ask_last")
        note = (f"{u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0):,} in · "
                f"{u.output_tokens:,} out tokens · ≈ ${ss.get('ask_cost', 0.0) - before:.3f}") if u else ""
        st.caption(note)
    ss["ask_view"] += [("user", q, ""), ("assistant", text if isinstance(text, str) else "".join(map(str, text)), note)]
