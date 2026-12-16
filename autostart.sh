#!/bin/bash
# Start Gamepad Bridge automatically at login.
#   ./autostart.sh on       enable (also starts it now)
#   ./autostart.sh off      disable
#   ./autostart.sh status
# Uses a per-user LaunchAgent; no admin rights needed. It is not restarted if you quit it
# (e.g. with the in-app "kill" command), only launched again at the next login.
set -euo pipefail

LABEL="local.gamepad-bridge"
APP="$HOME/Applications/Gamepad Bridge.app"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

case "${1:-status}" in
  on)
    [[ -d "$APP" ]] || { echo "Gamepad Bridge.app is not installed yet (run ./install.sh)." >&2; exit 1; }
    mkdir -p "$HOME/Library/LaunchAgents"
    cat > "$PLIST" <<PLIST_EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/open</string><string>-g</string><string>$APP</string>
  </array>
  <key>RunAtLoad</key><true/>
</dict></plist>
PLIST_EOF
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    launchctl bootstrap "$DOMAIN" "$PLIST"
    echo "Autostart enabled: Gamepad Bridge will open at login."
    ;;
  off)
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Autostart disabled."
    ;;
  status)
    if [[ -f "$PLIST" ]]; then echo "Autostart is ON"; else echo "Autostart is OFF"; fi
    ;;
  *) echo "Usage: $0 on|off|status" >&2; exit 1 ;;
esac
