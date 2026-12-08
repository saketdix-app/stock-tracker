# Stock Market: NSE F&O and stock momentum dashboard

Created by Saket ❤️

A live dashboard for NSE, running locally on your Mac. It uses live data from **Angel One SmartAPI**, **Zerodha Kite Connect**,
or **both side by side**, plus NSE.

- **F&O Live**: BUY/SELL signals for about 218 F&O stocks (price move + 15m MACD cross + futures OI rise), charts and a market watch
- **Stock Momentum**: a daily momentum score for every stock in 27 NSE indexes
- **Index Movers**: which indexes and sectors are moving today, plus **Sector Rotation** (which sectors may lead next)

The app shows signals only and **places no orders**.

## Choose a broker

| Broker | Port | Docker (`COMPOSE_PROFILES` in `.env`) | Without Docker |
|---|---|---|---|
| Angel One (free API) | http://localhost:8502 | `angel` | `./run_live.sh` |
| Zerodha Kite (paid Kite Connect plan) | http://localhost:8503 | `kite` | `./run_live.sh kite` |
| Both side by side | 8502 and 8503 | `angel,kite` | run both commands, one per Terminal window |
| Demo (no keys, **simulated** OI) | http://localhost:8504 | `demo` | `./run_live.sh demo` |

Each copy is independent: its own login, data folder (`data/`, `data-kite/`, `data-demo/`) and signal log.
The pages and signals are the same on both brokers. Zerodha's tokens expire every morning, so on trading days
run `./.venv/bin/python kite_login.py` once and sign in (see [ENV_SETUP.md](ENV_SETUP.md#4-zerodha-kite-connect)).

## Quick start

1. **Create `.env`** with the keys for the broker(s) you use, and set `COMPOSE_PROFILES`.
   **[ENV_SETUP.md](ENV_SETUP.md)** explains every value and where to get it.
   ```bash
   cp .env.example .env
   ```
2. **Start the app**, with Docker (Docker Desktop or OrbStack must be running):
   ```bash
   docker compose up -d --build
   ```
   or without Docker, using the commands in the table above.
3. **Open the URL for your broker** and use the left sidebar to switch pages. The sidebar and the browser tab title
   show which broker that copy uses. Live data arrives within about a minute.

### One-click Mac app

Build it once:
```bash
launcher/build.sh
```
This creates **Stock Market.app** in `~/Applications`. Drag it to the Dock. Clicking it asks what to do:

| Choice | What it does |
|---|---|
| Open app | Starts Docker Desktop if needed, starts the app, opens it in your browser |
| Restart app | Fresh broker login and data (same as the 🔄 button inside the app) |
| Update app | Rebuilds with the latest code, then restarts (use after `git pull` or code changes) |
| Stop app | Stops the app |

The same actions work from a terminal: `launcher/stockctl.sh open|restart|update|stop|status`.
If you move the project folder, run `launcher/build.sh` again.

Inside the app, **🔄 Restart app** (bottom of the sidebar and on the Status tab) does a fresh login and reload in about
a minute. Today's picks and zones are kept.

Docker commands:

| Action | Command |
|---|---|
| Logs | `docker compose logs -f` (one broker: `docker compose logs -f kite`) |
| Stop | `docker compose down` |
| Restart | `docker compose restart` (one broker: `docker compose restart angel`) |
| After code or `.env` changes | `docker compose up -d --build --force-recreate --remove-orphans` |

A plain restart does not pick up code changes: the code is built into the image, so use the `--build` command above.

**Feed watchdog.** Broker sessions can go quiet while the feed still says "connected". The app checks every 20 seconds:

- If no tick has arrived for 2 minutes during market hours (Mon–Fri 09:15–15:30 IST) on a day that has traded, it logs in to the broker again and reconnects the feed.
- If 3 reconnects bring no ticks back, it restarts the app. Docker brings it back (`restart: unless-stopped`).
- If the app has been running since an earlier day, it restarts itself at 09:00 IST on weekdays, so every session starts with a fresh login and the previous day's OI.
- Exchange holidays aren't known to the app; a day with no trades is never treated as a stalled feed.
- Zerodha's feed can't be reconnected in place, so a stalled Kite feed always restarts the app.
- The Status tab shows the watchdog's state and how many reconnects happened today. Outside Docker it reconnects but never restarts the app.

## Android app

A standalone phone version of Trade Picks with buy / sell zone and exit notifications lives in
[stock-tracker-mobile](https://github.com/saketdix-app/stock-tracker-mobile); download the APK from its
[latest release](https://github.com/saketdix-app/stock-tracker-mobile/releases/latest). It logs in to Angel One with keys you enter on the phone (stored encrypted there) and
doesn't need the Mac.

## Pages (left sidebar)

**Everywhere:**
- **Open a chart by clicking a stock.** Click any cell of a row in any table, a stock in Market Watch, or a stock in the
  sidebar's buying-zone list. A pop-up shows its chart (15m or Daily), indicators and news.
- **Light and dark themes.** The app follows your system setting. Switch in the ⋮ menu (top right) →
  Settings → Theme. Colours are in `.streamlit/config.toml`.
- **Links keep your place.** The F&O view is in the URL (for example `/?tab=watch`), so links and reloads come back to it.


### Futures & Options → F&O Live
Tabs: **Trade Picks**, **Charts**, **F&O Signals**, **Market Watch** and **Status**.

**Market Watch** has three parts:
- sector tiles coloured by the average day change of their F&O stocks; click a tile to list its stocks;
- **Movers** (price gainers and losers, OI gainers and losers);
- **Buildups** (long build-up, short build-up, short covering, long unwinding), each with expiry, LTP, change and OI change.

The full searchable table is underneath.

**Charts** shows any F&O stock on a 15m or Daily timeframe (see [Charts](#charts) below).

**Trade Picks** (`live/picks.py`) ranks all F&O stocks with a trade score from 0 to 100. Each stock is scored long
and short, and the stronger side is kept.

| Part | Weight | What it measures |
|---|---|---|
| OI build-up | 20 | Long build-up for longs, short build-up for shorts; day OI change plus OI change in the last 45 min |
| 15m MACD | 15 | MACD/signal line crossed 0 today in that direction (full), or both on that side of 0 (partial); follows the MACD rule setting |
| 15m RSI(14) | 10 | Longs: 0 at RSI 50, full at 60. Shorts: 0 at 50, full at 40 |
| SMA 20D | 10 | LTP on the right side of the daily SMA 20 (0.6), full at 2% beyond |
| Relative volume | 10 | Cross-candle volume vs the same 15-minute slot on earlier days |
| Displacement | 10 | Move from today's open ÷ the stock's average daily range (20 days); full at 0.75× the range |
| Daily trend | 5 | The stock's daily momentum score |
| Sector | 10 | Sector's rotation quadrant (Leading/Improving for longs, Weakening/Lagging for shorts) |
| VWAP side | 5 | Above VWAP for longs, below for shorts |
| Market | 5 | NIFTY 50 direction; halved when India VIX > 20 |

- **Ready**: score ≥ 65, a fresh MACD cross and matching build-up, RSI ≥ 60 (≤ 40 for shorts) and LTP above SMA 20D
  (below for shorts), between 09:30 and 14:45. The RSI and SMA checks follow the same switches as F&O Signals.
- **Watch**: score ≥ 45.
- **Avoid**: any of
  - in NSE's F&O ban list;
  - results, a board meeting or another corporate event within 2 days (NSE event calendar);
  - a >20% move (split or bonus);
  - thin futures;
  - reward-to-risk below 1.5.

Each candidate shows an ATR/swing-based stop, a target at the nearest resistance or support, a 2R target
(entry + 2 × the stop distance), R:R, rupee risk per lot, a PDH/PDL tag (above PDH / below PDL = yesterday's high or
low broken now; swept = went past it and came back) and a one-line reason.

The **track record** logs every Ready and Watch pick, with entry, stop and target, to `data/picks_<date>.json`.
It records whether the target or stop was hit first, the move after 1 hour and at the close, and the best and worst
move. Use it to check whether the score helps.

The weights are a starting point and are not backtested. This is screening, not a recommendation, and the app places
no orders.

**Buy zone / sell zone.** When an F&O stock first reaches **Ready**, it enters the 🟢 buy zone (long) or the
🔴 sell zone (short). The entry is the price at that moment. Every open tab of the app reacts:
- a pop-up appears;
- a chime plays;
- the tab title shows 🔔;
- you get a desktop notification, once you click "Enable desktop notifications" under ⚙️ Settings in the sidebar.

From then on the sidebar shows each zone stock as **HOLD** (with its current stop and target and the P&L since entry)
until the first exit rule triggers. It then shows **EXIT** with the reason and price, and you get another pop-up:

| Exit | Rule |
|---|---|
| Stop | LTP reaches the stop. It starts at the pick's stop, moves to the entry once the trade is 1R in profit, and to entry + 1R at 2R (R = entry − first stop) |
| Target | LTP reaches the pick's target level |
| MACD reversed | The 15m MACD line closes back on the other side of 0 (the opposite of the entry cross) |
| Time | 15:15 IST, before the F&O close |

The P&L assumes you entered at the alert price; the app never places orders. Under ⚙️ Settings you can switch pop-ups,
sound, notifications and the sell zone on or off. Settings also holds the refresh rate and the F&O thresholds.
Alerts need the app open in a browser tab; a background tab is fine.

**F&O Signals** fires when all five conditions hold. You can change the thresholds, or switch the RSI and SMA
conditions off, in the sidebar under ⚙️ Settings.
- **BUY**:
  - day change ≥ +2%;
  - 15m MACD or signal line crossed **above 0 today**, and both are still above 0 (see MACD rule below);
  - futures OI up ≥ 5% vs previous day;
  - 15m RSI(14) ≥ 60;
  - LTP above the daily SMA 20.
- **SELL**:
  - day change ≤ −2%;
  - 15m MACD or signal line crossed **below 0 today**, and both are still below 0;
  - futures OI up ≥ 5% (short build-up);
  - 15m RSI(14) ≤ 40;
  - LTP below the daily SMA 20.

**MACD rule.** MACD line = 12 EMA − 26 EMA; signal line = 9-period EMA of the MACD line. By default
(`today0`) the MACD condition holds when the **MACD line or the signal line crossed 0 at any time today**
(or within the last `SIGNAL_CROSS_WITHIN` candles, if that reaches further back), **and both are still on that
side of 0**. Crossing above counts for BUY, crossing below for SELL. If either line crosses back, the condition drops.
Under ⚙️ Settings → **MACD rule** (or `SIGNAL_MACD_RULE` in `.env`) you can instead require a fresh cross within the
last N candles (`SIGNAL_CROSS_WITHIN`, default 3):
- `macd0`: the MACD line crosses 0;
- `signal0`: the signal line crosses 0 (slower, more confirmed);
- `cross`: the MACD line crosses its signal line (earliest).

Trade Picks follow the same rule.

RSI uses completed 15m candles. SMA 20D uses the last 19 daily closes plus today's LTP, the same line as on the charts.
"Close to triggering" lists stocks that meet all but one condition.

OI adds the near-month and next-month futures together, so rollover doesn't distort it. Previous-day OI comes from the NSE F&O bhavcopy.
Each signal is logged once to `data/signals_<date>.csv`. A stock whose price moves more than 20% in a day is left out as a likely split or bonus.

### Stocks → Stock Momentum
Daily momentum scan for any of 27 indexes: NIFTY 50/100/200/500, Next 50, Midcap/Smallcap, Bank, IT, Pharma, Auto, FMCG, Metal, Realty, Energy, PSU Bank and more.

Each stock gets a score from −100 to +100, made up of:
- day change
- strength vs NIFTY 50
- price vs VWAP
- trend (20 EMA / 50 DMA / 200 DMA)
- RSI
- 1-month return
- position in the day's range

Relative volume (RVOL) is the conviction filter. Tags flag 20-day breakouts, 52-week highs, volume surges, gaps, and overbought or oversold stocks.
"How the momentum score works" in the app gives the details.

### Stocks → RSI & MACD Scanner
Finds F&O and other stocks (`live/scan.py`) where, within the last N candles (default 3):
- **RSI ↑ 60**: RSI(14) crossed above 60;
- **Signal ↑ 0**: the MACD signal line crossed above 0.

**Both** means both crosses happened and RSI is still above 60 and the signal line still above 0.
- **Daily** covers every stock the app tracks (index members plus F&O stocks). Today's live bar is included, so a cross can undo itself before the close.
- **15m** covers F&O stocks only, completed candles only.

Filters: universe (all, F&O, non-F&O or any index), the N-candle window, and "Only above SMA 20D & 50D".
Pick a stock below the table to see its chart and news.

### Stocks → Index Movers
All NSE indices live from NSE, refreshed every 30s. The page shows:
- a sector heatmap and % change bars
- breadth
- distance from the 52-week high
- 30-day and 1-year returns

**Sector Rotation** (`live/rotation.py`) plots 17 sectors against NIFTY 50 on a rotation chart (Improving → Leading → Weakening → Lagging), weekly or daily.
It also ranks them by a "next-up" score from −100 to +100:

| Part | Weight |
|---|---|
| Rotation momentum | 25 |
| RS-Ratio heading | 10 |
| Breadth above 20 EMA | 10 |
| 5-day breadth change | 15 |
| Breakouts | 10 |
| 1-week vs 1-month acceleration | 15 |
| F&O long vs short build-up | 15 |

Healthcare, Oil & Gas, Media, Consumer Durables and CPSE have no Yahoo history, so the app uses an equal-weight composite of their stocks for them (marked ≈).
The score weights are not backtested.

### Market → News
Headlines from ET Markets, ET Stocks, Livemint, Business Standard, NDTV Profit, Google News and NSE company
announcements (`live/news.py`), fetched every 5 minutes and kept for 3 days. Each one is tagged with the stocks it mentions.
Business Standard blocks automated RSS readers, so its market stories come through a Google News search of its site.
NSE announcements use NSE's JSON API when it answers and otherwise its official announcements RSS, which only lists
the latest few, so the list builds up over the day.
Tabs: **All**, **🟢 Positive**, **🔴 Negative**, **⚪ Neutral**. You can filter by period, by stock and by search text.

The label is a keyword count on the headline, with "not" and "despite" handled. The matched words are shown on
each item. It reads headlines, not articles, so check before acting on it.

### Charts
Charts use TradingView's open-source Lightweight Charts with the app's own data (`live/tvchart.py`, `live/ohlc.py`).
They appear in the chart pop-up, on the **Market → Chart** page (full width, any stock), on the F&O Charts tab,
in the Scanner and in Stock Momentum.

- **Timeframes**: 1m, 5m, 15m, 30m, 1h, 1D, 1W, 1M for every stock. F&O stocks on 15m use the app's live candles;
  the rest comes from Yahoo (cached for 60 seconds), with today's bar updated from the live price.
- **Chart types**: candles, hollow candles, Heikin Ashi, bars, line, area.
- **ƒx Indicators**: SMA 20 / 50 / 200, EMA 9 / 21, Bollinger Bands (20, 2), VWAP (intraday), Supertrend (10, 3),
  volume, RSI (14) pane with 70 / 60 / 30 lines, MACD (12, 26, 9) pane. Your choices are remembered in the browser.
- **Markers**: M0 = MACD line crosses 0, R60 = RSI crosses above 60, S0 = signal line crosses 0.
- **Drawing**: trend line and horizontal line, saved per stock and timeframe in the browser; ✕ Clear removes them.
- **Legend**: open, high, low, close, change, volume, SMA, RSI and MACD under the crosshair.
- **Details strip**: day open, high, low, previous close, VWAP, volume, 52-week range and, for F&O stocks, futures LTP, OI,
  OI change and lot size.
- **Spot vs futures**: for F&O stocks, a row under the details shows the spot (cash) price and every loaded futures
  expiry (near and next month by default; `OI_EXPIRIES=3` adds the far month) with its premium (+) or discount (−) to spot
  and days to expiry. Futures usually trade a little above spot (cost of carry) and the gap shrinks to 0 at expiry.
  The app's signals, stops and targets are on the spot price; Trade Picks also gives them on near-month futures
  (spot level + the current premium).
- **Fits the window**: in the chart pop-up and on the Chart page the chart shrinks so the price, RSI and MACD panes all
  stay on screen.
- **NSE ↗**: opens the same stock and timeframe on NSE's official chart (charting.nseindia.in) in a new tab.
  NSE does not allow that chart inside other apps, so it is a link, not an embedded chart.
- Scroll to zoom, drag to pan, drag the pane separators to resize. Charts don't auto-refresh, so your zoom and
  drawings stay put; press ↻ Refresh for the latest candles.

## Data sources

| What | Source |
|---|---|
| Live prices, VWAP, volume, futures OI | Broker websocket. Angel One allows 1000 instruments (about 500 index stocks get live prices); Zerodha allows 3000 (all of them) |
| 15m candles | Yahoo for a quick start, then replaced in the background by the broker's candles |
| Instrument lists | Angel One scrip master / Zerodha's public instruments dump |
| Previous-day futures OI | NSE F&O bhavcopy |
| Index values, breadth | NSE `allIndices` |
| Index constituents | NSE index CSVs |
| Daily history (stocks, sector indices) | Yahoo Finance, cached in `data/` each day |
| News | Public RSS feeds and NSE corporate announcements |

## Files

| Path | What it is |
|---|---|
| `live/` | The dashboard (Streamlit). Entry point: `live/app.py` |
| `live/angel.py`, `live/kite.py` | Broker data clients (same interface, so the rest of the app works with either) |
| `kite_login.py` | Daily Zerodha login; saves the token to `data-kite/kite_token.json` |
| `Dockerfile`, `docker-compose.yml` | Docker setup: one service per broker (`angel`, `kite`, `demo`), ports bound to localhost only |
| `run_live.sh` | Runs the dashboard without Docker: `./run_live.sh [angel\|kite\|demo]` |
| `.env.example`, [ENV_SETUP.md](ENV_SETUP.md) | Settings template and how to fill it in |

---

## Legacy tools (optional)

These came before the live dashboard. You don't need them to run it.

### MACD crossover scanner (port 8501)
A simpler Streamlit app (`app.py`, `scanner.py`, `nse.py`). It scans F&O stocks for MACD crosses on Yahoo 5/10/15m candles.
```bash
./run.sh
```
It opens at http://localhost:8501. The first run creates `.venv`.

### Zerodha order code (`broker.py`)
Not used by the dashboard, which never places orders. Paper trading by default (`BROKER_MODE=paper`, logged to `paper_trades.csv`).

To place real Zerodha orders, all of these are needed:
- `BROKER_MODE=kite`
- `LIVE_TRADING=1`
- the Kite Connect keys in `.env`
- a daily login: `./.venv/bin/python kite_login.py`

Orders are capped by `MAX_LOTS_PER_ORDER` and `MAX_DAILY_LOSS`.

`square_off_all()` closes **every** open NFO position, including ones you placed by hand.
