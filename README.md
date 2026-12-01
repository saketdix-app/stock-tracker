# Stock Tracker: NSE F&O and stock momentum dashboard

A live dashboard for NSE, running locally on your Mac at **http://localhost:8502**. It uses live data from Angel One SmartAPI and NSE.

- **F&O Live**: BUY/SELL signals for about 218 F&O stocks (price move + 15m MACD cross + futures OI rise), charts and a market watch
- **Stock Momentum**: a daily momentum score for every stock in 27 NSE indexes
- **Index Movers**: which indexes and sectors are moving today, plus **Sector Rotation** (which sectors may lead next)

The app shows signals only and **places no orders**.

## Quick start

1. **Create `.env`** with your Angel One keys. **[ENV_SETUP.md](ENV_SETUP.md)** explains every value and where to get it.
   ```bash
   cp .env.example .env
   ```
2. **Start the app**, with Docker (Docker Desktop or OrbStack must be running):
   ```bash
   docker compose up -d --build
   ```
   or without Docker:
   ```bash
   ./run_live.sh
   ```
3. **Open http://localhost:8502** and use the left sidebar to switch pages. Live data arrives within about a minute.

Docker commands:

| Action | Command |
|---|---|
| Logs | `docker compose logs -f` |
| Stop | `docker compose down` |
| Restart | `docker compose restart` |
| After code or `.env` changes | `docker compose up -d --build --force-recreate` |

`DATA_SOURCE=demo` in `.env` runs the UI without keys, on Yahoo candles with **simulated** OI, for trying the UI only.

## Pages (left sidebar)

### Futures & Options → F&O Live
Tabs: **Charts**, **F&O Signals**, **Market Watch** and **Status**.

Signal rules. All three must hold; you can change the thresholds in the sidebar.
- **BUY**: day change ≥ +2%, 15m MACD crosses **above** its signal line, futures OI up ≥ 5% vs previous day
- **SELL**: day change ≤ −2%, 15m MACD crosses **below** its signal line, futures OI up ≥ 5% (short build-up)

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

## Data sources

| What | Source |
|---|---|
| Live prices, VWAP, volume, futures OI | Angel One SmartAPI websocket (about 940 of the 1000 allowed tokens) |
| 15m candles | Yahoo for a quick start, then replaced in the background by Angel candles |
| Previous-day futures OI | NSE F&O bhavcopy |
| Index values, breadth | NSE `allIndices` |
| Index constituents | NSE index CSVs |
| Daily history (stocks, sector indices) | Yahoo Finance, cached in `data/` each day |

## Files

| Path | What it is |
|---|---|
| `live/` | The dashboard (Streamlit). Entry point: `live/app.py` |
| `Dockerfile`, `docker-compose.yml` | Docker setup (port 8502, bound to localhost only) |
| `run_live.sh` | Runs the dashboard without Docker |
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

### Zerodha Kite broker (`broker.py`, `kite_login.py`)
Paper trading by default (`BROKER_MODE=paper`, logged to `paper_trades.csv`).

To place real Zerodha orders, all of these are needed:
- `BROKER_MODE=kite`
- `LIVE_TRADING=1`
- the Kite Connect keys in `.env`
- a daily login: `./.venv/bin/python kite_login.py`

Orders are capped by `MAX_LOTS_PER_ORDER` and `MAX_DAILY_LOSS`.

`square_off_all()` closes **every** open NFO position, including ones you placed by hand.
