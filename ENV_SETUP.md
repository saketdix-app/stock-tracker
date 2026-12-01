# Setting up `.env`

The app reads your broker keys and settings from a file called `.env` in the project folder.
`.env` is listed in `.gitignore`, so it is **never committed or pushed**. Every machine that runs
the app needs its own copy.

> Never paste these values into chat, issues, screenshots or commits. Anyone with your API key,
> MPIN and TOTP secret can log in to your Angel One account.

## 1. Create the file

```bash
cd ~/Documents/stocks
cp .env.example .env
chmod 600 .env
```

`chmod 600` makes the file readable only by your Mac user. Open `.env` in any text editor and fill in the values below.
Write each value straight after the `=`, with no quotes and no spaces.

## 2. Angel One SmartAPI (needed for live data)

| Variable | What to put | Where to get it |
|---|---|---|
| `ANGEL_API_KEY` | The API key of your SmartAPI app | https://smartapi.angelbroking.com → sign in → **Create an App** (type: Market Feeds / Trading). Angel does not accept `localhost` as the Redirect URL; use `https://example.com`. The app doesn't use it. |
| `ANGEL_CLIENT_CODE` | Your Angel One client ID (the login ID, e.g. `A123456`) | Angel One app → Profile |
| `ANGEL_MPIN` | Your 4-digit Angel One MPIN | The PIN you use to log in to the Angel One app |
| `ANGEL_TOTP_SECRET` | The **secret text** behind your TOTP QR code (a long string of letters and digits), not the 6-digit code | https://smartapi.angelbroking.com/enable-totp → enter client ID and OTP → copy the text shown under the QR code. You can also scan the QR code into Google Authenticator as a backup. |

The app creates a fresh 6-digit TOTP from the secret each time it logs in, so you never type codes by hand.

## 3. App settings (optional, defaults shown)

| Variable | Default | Meaning |
|---|---|---|
| `DATA_SOURCE` | `angel` | `angel` = live Angel One data. `demo` = Yahoo candles with **simulated** OI, only for trying the UI without keys. |
| `SIGNAL_PRICE_PCT` | `2` | Day change % needed for a BUY/SELL signal |
| `SIGNAL_OI_PCT` | `5` | Futures OI rise % vs previous day needed for a signal |
| `SIGNAL_CROSS_WITHIN` | `2` | The 15m MACD cross must be within this many candles |
| `OI_EXPIRIES` | `2` | Futures expiries added together for OI (2 = near + next month) |
| `HISTORY_DAYS` | `7` | Days of 15m candles loaded for MACD |
| `DATA_DIR` | `./data` | Where caches and daily signal logs are stored (Docker sets `/app/data`) |

The sidebar thresholds can also be changed while the app is running. The `.env` values are the starting defaults.

## 4. Zerodha Kite (optional, only for the older scanner in `app.py`)

| Variable | Default | Meaning |
|---|---|---|
| `KITE_API_KEY`, `KITE_API_SECRET` | empty | From https://developers.kite.trade → create an app (Redirect URL `http://127.0.0.1:5010/`). Needs the paid Kite Connect plan. |
| `BROKER_MODE` | `paper` | `paper` = simulated fills. `kite` = real Zerodha orders. |
| `LIVE_TRADING` | `0` | Must be `1` before any real order can be sent. Leave at `0`. |
| `MAX_LOTS_PER_ORDER` | `1` | Safety cap per order |
| `MAX_DAILY_LOSS` | `2000` | Safety cap in ₹ per day |

The live dashboard (`live/`) only shows signals and never places orders.

## 5. Check it

Confirm git is ignoring the file (this should print `.gitignore:1:.env	.env`):

```bash
git check-ignore -v .env
```

Then start the app:

```bash
docker compose up -d --build
```

or, without Docker:

```bash
./run_live.sh
```

Open http://localhost:8502 and look at the **Status** tab on the F&O Live page. It shows `LIVE · Angel One` and
`feed: connected` when the keys work. If any key is empty, the app names the missing variable.

Docker reads `.env` through `env_file` in `docker-compose.yml`. After you edit `.env`, recreate the container so it picks up the change:

```bash
docker compose up -d --force-recreate
```

## Troubleshooting

| Error mentions | Fix |
|---|---|
| `Invalid totp` | `ANGEL_TOTP_SECRET` must be the secret text, not a 6-digit code. Also check your Mac's clock is set automatically. |
| `Invalid API key` | Copy the key again from your SmartAPI app; make sure there are no spaces at the end. |
| `Invalid client code / MPIN` | Use your client ID and 4-digit MPIN, not your password. |
| `Access denied because of exceeding access rate` | Angel's historical API rate limit. The app retries by itself; candles fill in over a few minutes. |
