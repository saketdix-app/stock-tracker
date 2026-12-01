# MACD Crossover Scanner (NSE F&O)

Local Streamlit app that loads every **NSE F&O stock** (≈218) and shows the ones whose
**MACD(12,26,9) line just crossed the 0 line or its signal line** on 15-minute candles
(5m and 10m are also available).

## Data sources
| What | Source |
|---|---|
| F&O stock list | NSE API `https://www.nseindia.com/api/underlying-information`, with `nsearchives.nseindia.com/content/fo/fo_mktlots.csv` as a fallback. Cached daily in `fno_symbols.json`. |
| 15m OHLCV candles | Yahoo Finance via `yfinance` (`SYMBOL.NS`). NSE has no open intraday-candle API: its quote and chart endpoints block scripts. |

## Run (macOS)
```bash
./run.sh
```
The app opens at http://localhost:8501. The first run creates `.venv` and installs the dependencies.

## Sidebar options
- **Universe**: NSE F&O stocks (automatic) or a custom watchlist
- **Cross type**: MACD line crosses 0, or MACD line crosses the Signal line
- **Direction**: Bullish, Bearish, or Both
- **Crossed within last N candles** (default 2)
- **Use completed candles only**: ignores the candle still forming, so signals don't flicker
- Optional confirmations: **price move ≥ X%** and **volume ≥ X× the 20-candle average**
- Auto-refresh (60s default), CSV download, and a candle/volume/MACD chart for any stock

## Files
- `nse.py`: fetches the NSE F&O list
- `scanner.py`: fetches candles, computes indicators, and applies the crossover rules
- `app.py`: Streamlit dashboard

## Zerodha (Kite Connect) trading
1. Create an app at https://developers.kite.trade and set its **Redirect URL** to `http://127.0.0.1:5010/`.
2. `cp .env.example .env` and fill in `KITE_API_KEY` / `KITE_API_SECRET`.
3. Each trading morning: `./.venv/bin/python kite_login.py`. Sign in on the Zerodha page that opens; the token is saved for the day.
4. In code: `from broker import get_broker; b = get_broker(); b.place_order("RELIANCE", "BUY", lots=1)`.
   It trades the nearest-month future of that stock.

**Free vs paid Kite plan:** the free Personal API is enough for placing orders and reading positions. Candles still come from Yahoo, and paper lot sizes come from NSE. Only `KiteBroker.candles()` (Kite historical data) needs the paid Connect plan.

Modes (`BROKER_MODE` in `.env`):
- `paper` (default): simulated fills, logged to `paper_trades.csv`.
- `kite`: real orders. They are refused unless `LIVE_TRADING=1`, and also capped by `MAX_LOTS_PER_ORDER` and `MAX_DAILY_LOSS`. Orders are tagged `macdscan`.

`square_off_all()` on Kite closes **every** open NFO position, including ones you placed by hand.

## F&O Live app (Angel One SmartAPI)
Live dashboard in `live/` with four tabs: **Charts**, **F&O Signals**, **Market Watch** and **Status**. It uses live
prices and futures OI from Angel One's WebSocket and 15m candles from Angel's historical API.

Signal rules (all three must hold; thresholds can be changed in the sidebar):
- **BUY**: day change ≥ +2%, 15m MACD crosses **above** its signal line, futures OI up ≥ 5% vs previous day
- **SELL**: day change ≤ −2%, 15m MACD crosses **below** its signal line, futures OI up ≥ 5% (short build-up)

OI is the near and next month futures added together, so it isn't distorted by rollover. The app shows signals only and places no orders.
Each signal is logged once to `data/signals_<date>.csv`.

### Setup
1. Create an app at https://smartapi.angelbroking.com to get an API key, and enable TOTP there.
2. `cp .env.example .env` and fill in the `ANGEL_*` values yourself. **[ENV_SETUP.md](ENV_SETUP.md)** explains every variable and where to get it.
3. Run it with Docker (Docker Desktop or OrbStack on Mac):
   ```bash
   docker compose up -d --build
   ```
   Or run it without Docker: `./run_live.sh`. Either way, open http://localhost:8502.

The first launch each day takes a few minutes, because it loads previous-day OI for about 470 futures within Angel's rate limits. That data is cached in `data/` for the rest of the day.
`DATA_SOURCE=demo` runs the UI on Yahoo candles with **simulated** OI, for trying the UI only.

### Pages (left sidebar)
- **Futures & Options → F&O Live**: Charts, F&O Signals, Market Watch and Status tabs (as described above).
- **Stocks → Stock Momentum**: daily momentum scan for any of 27 indexes (NIFTY 50/100/200/500, Next 50,
  Midcap/Smallcap, Bank, IT, Pharma, Auto, FMCG, Metal, Realty, Energy, PSU Bank, ...). Each stock gets a score
  from -100 to +100 made of seven parts: day change, strength vs NIFTY 50, price vs VWAP, trend (20 EMA / 50 DMA / 200 DMA), RSI, 1-month return and
  position in the day's range. Relative volume (RVOL) is used as the conviction filter. Signal tags flag 20-day breakouts, 52-week highs,
  volume surges, gaps, and overbought or oversold stocks. Click "How the momentum score works" in the app for the details.
- **Stocks → Index Movers**: all NSE indices live from NSE (refreshed every 30s). It shows a sector heatmap, % change bars,
  breadth (how many stocks are up vs down), distance from the 52-week high, and 30-day and 1-year returns.
  Below that, **Sector Rotation** (`live/rotation.py`) plots 17 sectors against NIFTY 50 on a rotation chart
  (Improving → Leading → Weakening → Lagging, weekly or daily) and ranks them with a "next-up" score from -100 to +100:
  rotation momentum 25, RS-Ratio heading 10, breadth above 20 EMA 10, breadth change over 5 days 15, breakouts 10,
  1-week vs 1-month acceleration 15, F&O long vs short build-up 15. Sector history comes from Yahoo; Healthcare, Oil & Gas,
  Media, Consumer Durables and CPSE have no Yahoo history, so they use an equal-weight composite of their stocks (marked ≈).
  The weights are not backtested.

Data: live prices, VWAP and volume come from the Angel One websocket for about 500 index stocks plus F&O futures (938 of the 1000
allowed tokens). Daily history comes from Yahoo and is cached in `data/` each day. Index values come from NSE.
