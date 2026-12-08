# Stock Market for Android

A standalone phone version of the F&O Trade Picks with buy / sell zones and exit alerts. It logs in to Angel One with
your own SmartAPI keys and runs the same rules as the Mac app on the phone during market hours. It does not need the Mac.

Signals only. The app never places orders and is not a recommendation to buy or sell.

## Install

Build the APK (Android Studio's JDK is used; no other setup needed):
```bash
cd android && JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home" ./gradlew assembleDebug
```
The APK is `android/app/build/outputs/apk/debug/app-debug.apk`. Get it onto the phone in one of two ways:
- **USB:** turn on Developer options and USB debugging on the phone, plug it in, then
  `~/Library/Android/sdk/platform-tools/adb install -r app/build/outputs/apk/debug/app-debug.apk`
- **File:** copy the APK to the phone (Google Drive, email to yourself, or USB file transfer), open it, and allow
  "install unknown apps" for the app you opened it with.

## First run

1. **Settings tab:** enter the SmartAPI key, client code, MPIN and TOTP secret (the same values as `ANGEL_*` in `.env`),
   tap **Save keys**, then **Test login**.
2. **Status tab:** tap **Allow background running** and **Allow alarms**, so the app can start itself at 09:10 and keep
   running with the screen off.
3. Allow notifications when Android asks.

From then on it starts at 09:10 IST on weekdays and stops at 15:40. **Start** / **Stop** at the top run it by hand (a
start outside market hours runs for 30 minutes).

## Keys and privacy

- Keys are encrypted with AES-256-GCM using a key held in the Android Keystore (it can't be exported from the phone).
  Only the ciphertext is stored, in app-private storage.
- Backups are off for the app, so keys never go to Google Drive or a new phone.
- Keys are sent only to Angel One's login API. Saved values are never shown again; **Delete saved keys** removes them.

## What it does

| | |
|---|---|
| Prices, VWAP, volume, futures OI, NIFTY, India VIX | Angel One quotes, refreshed every 15 seconds (Settings) |
| 15m candles, daily history | Angel One history API, loaded once at start (about 8 minutes for all F&O stocks at Angel's rate limit) |
| Previous-day futures OI | NSE F&O bhavcopy (Angel's OI history as fallback) |
| F&O ban list | NSE |
| Score, Ready / Watch / Avoid, stop, target, 2R | Same rules and weights as Trade Picks on the Mac (`live/picks.py`) |
| Buy / sell zone and exits | Same exit rules: stop with breakeven at 1R and +1R at 2R, target, 15m MACD back through 0, 15:15 time exit |
| Notifications | New buy / sell zone stock, and every exit. Shorts can be switched off |

Differences from the Mac app:
- Sector rotation isn't available on the phone, so that score part is neutral (5 of 10).
- The NSE event calendar (results, board meetings) isn't checked.
- Prices refresh every 15 seconds instead of tick by tick.

## Code

`app/src/main/java/com/saket/stockmarket/`:

| File | What it holds |
|---|---|
| `Store.kt` | Encrypted keys and settings |
| `Angel.kt` | SmartAPI client and TOTP |
| `Data.kt` | Instrument list and NSE files |
| `Indicators.kt` | MACD, RSI, ATR, relative volume |
| `Engine.kt` | Picks, zones and exits |
| `Service.kt` | Background service, notifications, 09:10 alarm |
| `MainActivity.kt` | Screens |

Unit tests (`./gradlew testDebugUnitTest`) check TOTP against RFC 6238 and MACD / RSI / the "crossed 0 today" rule
against the Python code's output.
