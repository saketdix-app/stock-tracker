#!/bin/bash
# Run the F&O Live app without Docker, using the local .venv.
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
./.venv/bin/pip install -q -r requirements-live.txt
./.venv/bin/streamlit run live/app.py --server.port 8502 --theme.base dark "$@"
