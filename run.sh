#!/bin/bash
# One-command launcher: creates a virtualenv on first run, installs deps, opens the app.
set -e
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "Creating virtual environment..."
  python3 -m venv .venv
  ./.venv/bin/pip install --upgrade pip -q
  ./.venv/bin/pip install -r requirements.txt -q
fi

./.venv/bin/streamlit run app.py "$@"
