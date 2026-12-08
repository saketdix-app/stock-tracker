#!/bin/bash
# Start, restart, update or stop the Stock Market app (Docker), then open it in the browser.
#   launcher/stockctl.sh open | restart | update | stop | status
# Used by the "Stock Market" Mac app (launcher/build.sh); also works from a terminal.
set -euo pipefail
export PATH="/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"
cd "$(dirname "$0")/.."

say() { echo "$*"; }

# First profile in .env decides which page opens: angel 8502, kite 8503, demo 8504
profile() {
  local p
  p=$(grep -E '^COMPOSE_PROFILES=' .env 2>/dev/null | tail -1 | cut -d= -f2 | tr -d ' "' | cut -d, -f1)
  echo "${p:-angel}"
}
port() { case "$(profile)" in kite) echo 8503 ;; demo) echo 8504 ;; *) echo 8502 ;; esac; }

ensure_docker() {
  if docker info >/dev/null 2>&1; then return; fi
  say "Starting Docker Desktop…"
  open -a Docker
  for _ in $(seq 1 90); do
    docker info >/dev/null 2>&1 && return
    sleep 2
  done
  say "Docker Desktop did not start within 3 minutes. Open Docker Desktop, then try again."
  exit 1
}

wait_ready() {
  local url="http://localhost:$(port)/_stcore/health"
  for _ in $(seq 1 90); do
    curl -fs "$url" >/dev/null 2>&1 && return
    sleep 2
  done
  say "The app did not answer within 3 minutes. Check: docker compose logs --tail 50"
  exit 1
}

open_page() { open "http://localhost:$(port)/"; }

case "${1:-open}" in
  open)
    ensure_docker
    docker compose up -d
    wait_ready; open_page
    say "Stock Market is running on http://localhost:$(port)" ;;
  restart)
    ensure_docker
    docker compose restart
    sleep 3; wait_ready; open_page
    say "Restarted: fresh broker login and data" ;;
  update)
    ensure_docker
    docker compose up -d --build --force-recreate --remove-orphans
    wait_ready; open_page
    say "Updated with the latest code and restarted" ;;
  stop)
    if docker info >/dev/null 2>&1; then docker compose down; fi
    say "Stock Market stopped" ;;
  status)
    ensure_docker
    docker compose ps --format '{{.Name}}: {{.Status}}' ;;
  *)
    echo "usage: $0 open|restart|update|stop|status"; exit 2 ;;
esac
