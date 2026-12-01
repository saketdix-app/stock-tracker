"""
Daily Zerodha Kite Connect login.

Kite access tokens expire every morning (around 6 AM IST), so run this once
per trading day before starting the app:

    ./.venv/bin/python kite_login.py

It opens the Zerodha login page in your browser. You sign in there yourself
(this script never sees your password or TOTP). Zerodha then redirects to
http://127.0.0.1:5010/ with a request_token, which this script exchanges for
an access token and saves it to data-kite/kite_token.json (git-ignored). The dashboard's Kite copy
(DATA_SOURCE=kite, in Docker or via ./run_live.sh kite) reads it from there and logs in within ~15 seconds.

Setup (once): in https://developers.kite.trade create an app and set its
Redirect URL to  http://127.0.0.1:5010/  then put KITE_API_KEY and
KITE_API_SECRET in a .env file (see .env.example).
"""
import json
import os
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from kiteconnect import KiteConnect

ROOT = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(ROOT, "data-kite", "kite_token.json")
PORT = 5010


def _capture_request_token() -> str:
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            qs = parse_qs(urlparse(self.path).query)
            token = (qs.get("request_token") or [None])[0]
            status = (qs.get("status") or [""])[0]
            ok = bool(token) and status == "success"
            if ok:
                result["token"] = token
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            msg = "Login complete. You can close this tab." if ok else "Login failed or cancelled."
            self.wfile.write(f"<h3>{msg}</h3>".encode())
            if ok:
                threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", PORT), Handler)
    server.serve_forever()
    return result["token"]


def save_token(access_token: str, user_id: str) -> None:
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
    with open(TOKEN_FILE, "w") as f:
        json.dump({"access_token": access_token, "user_id": user_id,
                   "date": datetime.now().strftime("%Y-%m-%d")}, f)
    os.chmod(TOKEN_FILE, 0o600)


def load_token():
    """Return today's saved access token, or None if missing or from an earlier day."""
    try:
        with open(TOKEN_FILE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if data.get("date") != datetime.now().strftime("%Y-%m-%d"):
        return None
    return data.get("access_token")


def main() -> None:
    load_dotenv(os.path.join(ROOT, ".env"))
    api_key = os.environ.get("KITE_API_KEY")
    api_secret = os.environ.get("KITE_API_SECRET")
    if not api_key or not api_secret:
        raise SystemExit("Set KITE_API_KEY and KITE_API_SECRET in .env first (see .env.example).")

    kite = KiteConnect(api_key=api_key)
    print("Opening Zerodha login in your browser...")
    webbrowser.open(kite.login_url())
    request_token = _capture_request_token()
    session = kite.generate_session(request_token, api_secret=api_secret)
    save_token(session["access_token"], session.get("user_id", ""))
    print(f"Logged in as {session.get('user_id')}. Token saved for today.")


if __name__ == "__main__":
    main()
