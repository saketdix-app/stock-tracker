# Setting up `.env`

The app reads your broker keys and settings from a file called `.env` in the project folder.
`.env` is listed in `.gitignore`, so it is **never committed or pushed**. Every machine that runs
the app needs its own copy.

> Never paste these values into chat, issues, screenshots or commits. Anyone with these keys
> can log in to your broker account.

## 1. Create the file

```bash
cd ~/Documents/stocks
cp .env.example .env
chmod 600 .env
```

`chmod 600` makes the file readable only by your Mac user. Open `.env` in any text editor and fill in the values below.
Write each value straight after the `=`, with no quotes and no spaces.

## 2. Choose your broker: Angel One, Zerodha, or both

The dashboard can take live data from **Angel One**, from **Zerodha Kite**, or from both at once. Each broker runs as its
own copy of the app on its own port. The copies are completely independent: separate login, data folder and signal log.

| You want | Fill in | `COMPOSE_PROFILES` | Open |
|---|---|---|---|
| Angel One only | section 3 | `angel` | http://localhost:8502 |
| Zerodha only | section 4 | `kite` | http://localhost:8503 |
| Both side by side | sections 3 and 4 | `angel,kite` | both URLs |
| Try the UI without keys | nothing | `demo` | http://localhost:8504 |

Set it in `.env`, for example:

```
COMPOSE_PROFILES=angel,kite
```

**Which broker?**

| | Angel One | Zerodha Kite |
|---|---|---|
| Cost of the data API | Free | Paid Kite Connect plan (₹500/month at the time of writing; check Zerodha's site). The free "Personal" plan has **no** quotes, live feed or candles, so it can't run the dashboard. |
| Daily login | Automatic (the app makes the TOTP itself) | You sign in once each trading day with `kite_login.py` |
| Live feed limit | 1000 instruments, so about 500 index stocks get live prices | 3000 instruments, so every index stock gets live prices |
| Candle history speed | Slow (rate-limited), so candles upgrade from Yahoo over a few minutes | Fast (3 requests/second) |

Signals, scores and pages are the same on both. Previous-day OI and index data come from NSE for both.

## 3. Angel One SmartAPI

| Variable | What to put | Where to get it |
|---|---|---|
| `ANGEL_API_KEY` | The API key of your SmartAPI app | https://smartapi.angelbroking.com → sign in → **Create an App** (type: Market Feeds / Trading). Angel does not accept `localhost` as the Redirect URL; use `https://example.com`. The app doesn't use it. |
| `ANGEL_CLIENT_CODE` | Your Angel One client ID (the login ID, e.g. `A123456`) | Angel One app → Profile |
| `ANGEL_MPIN` | Your 4-digit Angel One MPIN | The PIN you use to log in to the Angel One app |
| `ANGEL_TOTP_SECRET` | The **secret text** behind your TOTP QR code (a long string of letters and digits), not the 6-digit code | https://smartapi.angelbroking.com/enable-totp → enter client ID and OTP → copy the text shown under the QR code. You can also scan the QR code into Google Authenticator as a backup. |

The app creates a fresh 6-digit TOTP from the secret each time it logs in, so you never type codes by hand.

## 4. Zerodha Kite Connect

| Variable | What to put | Where to get it |
|---|---|---|
| `KITE_API_KEY` | The API key of your Kite Connect app | https://developers.kite.trade → sign in → **Create new app** (type: Connect). Set the **Redirect URL** to `http://127.0.0.1:5010/`. |
| `KITE_API_SECRET` | The API secret of the same app | Same page, shown under the API key |

**Daily login.** Zerodha doesn't allow automatic logins, and its tokens expire every morning around 6 AM IST.
Once each trading day, run this on your Mac:

```bash
cd ~/Documents/stocks && ./.venv/bin/python kite_login.py
```

It opens the Zerodha login page in your browser. You sign in there yourself; the script never sees your password or TOTP.
The token is saved to `data-kite/kite_token.json`, which git ignores. The Zerodha dashboard checks for a new token
every 15 seconds and logs in by itself, so you don't need to restart it. Until you log in, the page shows
"Zerodha login needed".

If `.venv` doesn't exist yet, create it once:

```bash
python3 -m venv .venv && ./.venv/bin/pip install -r requirements-live.txt
```

If the dashboard was already running from the day before, restart it after logging in so the live feed uses the new token:

```bash
docker compose restart kite
```

### Order settings (legacy `broker.py` only)

The dashboard only shows signals and never places orders. These settings are used only by the separate `broker.py` code:

| Variable | Default | Meaning |
|---|---|---|
| `BROKER_MODE` | `paper` | `paper` = simulated fills. `kite` = real Zerodha orders. |
| `LIVE_TRADING` | `0` | Must be `1` before any real order can be sent. Leave at `0`. |
| `MAX_LOTS_PER_ORDER` | `1` | Safety cap per order |
| `MAX_DAILY_LOSS` | `2000` | Safety cap in ₹ per day |

## 5. App settings (optional, defaults shown)

| Variable | Default | Meaning |
|---|---|---|
| `COMPOSE_PROFILES` | `angel` | Which copies Docker starts (see section 2) |
| `DATA_SOURCE` | `angel` | Only used when you run `streamlit` yourself. Docker and `./run_live.sh <broker>` set it for you. |
| `SIGNAL_PRICE_PCT` | `2` | Day change % needed for a BUY/SELL signal |
| `SIGNAL_OI_PCT` | `5` | Futures OI rise % vs previous day needed for a signal |
| `SIGNAL_CROSS_WITHIN` | `3` | The 15m MACD cross must be within this many candles (with `today0`, crosses from earlier today also count) |
| `SIGNAL_MACD_RULE` | `today0` | `today0`: MACD or signal line crossed 0 today and both still on that side (above = BUY, below = SELL). Within the last N candles: `macd0` MACD line crosses 0, `signal0` signal line crosses 0, `cross` MACD crosses its signal line |
| `OI_EXPIRIES` | `2` | Futures expiries added together for OI (2 = near + next month) |
| `HISTORY_DAYS` | `7` | Days of 15m candles loaded for MACD |

The sidebar thresholds can also be changed while the app is running. The `.env` values are the starting defaults.

Each copy keeps its own data folder: `data/` (Angel One), `data-kite/` (Zerodha) and `data-demo/` (demo).

## 6. Start it

With Docker, which starts the copies listed in `COMPOSE_PROFILES`:

```bash
docker compose up -d --build
```

Without Docker, start one Terminal window per broker:

```bash
./run_live.sh
```

```bash
./run_live.sh kite
```

`./run_live.sh` on its own starts Angel One (port 8502). `./run_live.sh kite` starts Zerodha (port 8503), and `./run_live.sh demo` starts demo data (port 8504).

Open the URL and look at the **Status** tab on the F&O Live page. When the keys work it shows `LIVE · Angel One` or
`LIVE · Zerodha Kite`, and `feed: connected`. The sidebar shows which broker that copy uses. If a key is empty,
the app names the missing variable.

Confirm git is ignoring `.env` (this should print `.gitignore:1:.env	.env`):

```bash
git check-ignore -v .env
```

Docker reads `.env` when it creates the containers. After you edit `.env`, recreate them:

```bash
docker compose up -d --force-recreate --remove-orphans
```

When you remove a broker from `COMPOSE_PROFILES`, stop its copy by name:

```bash
docker compose --profile kite stop kite
```

## Troubleshooting

| Error mentions | Fix |
|---|---|
| `Invalid totp` (Angel) | `ANGEL_TOTP_SECRET` must be the secret text, not a 6-digit code. Also check your Mac's clock is set automatically. |
| `Invalid API key` (Angel) | Copy the key again from your SmartAPI app; make sure there are no spaces at the end. |
| `Invalid client code / MPIN` (Angel) | Use your client ID and 4-digit MPIN, not your password. |
| `Access denied because of exceeding access rate` (Angel) | Angel's historical API rate limit. The app retries by itself; candles fill in over a few minutes. |
| `Zerodha login needed` / `Waiting for Kite login` | Run `./.venv/bin/python kite_login.py` and sign in. |
| `saved token rejected: Incorrect api_key or access_token` | The token is from an earlier day, or `KITE_API_KEY` doesn't match the app you logged in with. Log in again. |
| `Insufficient permission` (Kite) | Your Kite app has no market data access. It needs the paid Kite Connect plan. |
| `kite_login.py` says the port is in use | Another login is still waiting. Close it, or wait a minute and try again. |
| `docker compose up` starts nothing | `COMPOSE_PROFILES` is missing from `.env`. Add `COMPOSE_PROFILES=angel` (or `kite`, or `angel,kite`). |
