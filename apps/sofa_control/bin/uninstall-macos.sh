#!/bin/bash
# Remove Sofa Control's LaunchAgent and Dock app (K13). The panel's state/ stays.
#   bin/uninstall-macos.sh --dry-run   print what would happen, change nothing
set -euo pipefail
LABEL="local.sofa-control"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1
run() { if [ "$DRY" = 1 ]; then echo "DRY: $*"; else "$@"; fi; }
run /bin/launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
run rm -f "$PLIST"
run rm -rf "$HOME/Applications/Sofa Control.app"
echo "Sofa Control usunięty (state/ zostaje: $(cd "$(dirname "$0")/.." && pwd)/state)"
