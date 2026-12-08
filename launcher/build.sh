#!/bin/bash
# Builds "Stock Market.app" (double-click to open, restart, update or stop the app) into ~/Applications.
#   launcher/build.sh            -> ~/Applications/Stock Market.app
#   launcher/build.sh <folder>   -> <folder>/Stock Market.app
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
project="$(cd "$here/.." && pwd)"
dest="${1:-$HOME/Applications}"
mkdir -p "$dest"
chmod +x "$here/stockctl.sh"
src="$(mktemp -t stockmarket).applescript"
sed "s|__PROJECT_DIR__|$project|" "$here/Stock Market.applescript" > "$src"
rm -rf "$dest/Stock Market.app"
osacompile -o "$dest/Stock Market.app" "$src"
rm -f "$src"
echo "Built: $dest/Stock Market.app  (drag it to the Dock for one-click access)"
