#!/bin/bash
# Install Sofa Control for this macOS user (K13): the LaunchAgent and the Dock app.
# Per-user only (~/Library/LaunchAgents, ~/Applications); never sudo.
#   bin/install-macos.sh --dry-run   print what would happen, change nothing
#   bin/install-macos.sh             install and load the agent
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="local.sofa-control"
AGENTS="$HOME/Library/LaunchAgents"
PLIST="$AGENTS/$LABEL.plist"
APPS="$HOME/Applications"
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

run() { if [ "$DRY" = 1 ]; then echo "DRY: $*"; else "$@"; fi; }

[ -x "$APP_DIR/.venv/bin/python" ] || { echo "brak $APP_DIR/.venv - najpierw: cd $APP_DIR && uv sync" >&2; exit 2; }
if [ "$(id -u)" = 0 ]; then echo "nie jako root" >&2; exit 2; fi

run mkdir -p "$AGENTS" "$APPS" "$APP_DIR/state"
if [ "$DRY" = 1 ]; then
  echo "DRY: render $APP_DIR/macos/$LABEL.plist.template -> $PLIST (APP_DIR=$APP_DIR)"
else
  sed -e "s#@APP_DIR@#$APP_DIR#g" -e "s#@HOME@#$HOME#g" "$APP_DIR/macos/$LABEL.plist.template" > "$PLIST"
  /usr/bin/plutil -lint "$PLIST" >/dev/null
fi
run rm -rf "$APPS/Sofa Control.app"
run cp -R "$APP_DIR/macos/Sofa Control.app" "$APPS/"
run /bin/launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
run /bin/launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Sofa Control: http://127.0.0.1:8790/ (agent $LABEL, aplikacja $APPS/Sofa Control.app)"
