#!/bin/bash
# Run the dashboard without Docker, using the local .venv.
#   ./run_live.sh          Angel One  -> http://localhost:8502  (data in ./data)
#   ./run_live.sh kite     Zerodha    -> http://localhost:8503  (data in ./data-kite)
#   ./run_live.sh demo     Demo data  -> http://localhost:8504  (data in ./data-demo)
# To run Angel and Zerodha side by side, start each one in its own Terminal window.
set -e
cd "$(dirname "$0")"
SRC="${1:-angel}"
case "$SRC" in
  angel) PORT=8502; DIR=data ;;
  kite)  PORT=8503; DIR=data-kite ;;
  demo)  PORT=8504; DIR=data-demo ;;
  *) echo "Usage: ./run_live.sh [angel|kite|demo]"; exit 1 ;;
esac
shift || true
[ -d .venv ] || python3 -m venv .venv
./.venv/bin/pip install -q -r requirements-live.txt
mkdir -p "$DIR"
echo "Starting $SRC on http://localhost:$PORT"
DATA_SOURCE="$SRC" DATA_DIR="$PWD/$DIR" \
  ./.venv/bin/streamlit run live/app.py --server.port "$PORT" --server.headless true --theme.base dark "$@"
