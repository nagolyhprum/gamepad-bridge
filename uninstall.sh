#!/bin/bash
# Removes Gamepad Bridge.app and the downloaded source copy (if the one-line installer made one).
set -euo pipefail
APP="$HOME/Applications/Gamepad Bridge.app"

launchctl bootout "gui/$(id -u)/local.gamepad-bridge" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/local.gamepad-bridge.plist"
pkill -f "$APP/Contents" 2>/dev/null || true
[[ -d "$APP" ]] && rm -rf "$APP" && echo "Removed $APP"
[[ -d "$HOME/.gamepad-bridge" ]] && rm -rf "$HOME/.gamepad-bridge" && echo "Removed ~/.gamepad-bridge"
echo "Done. You can also remove 'Gamepad Bridge' from Accessibility / Input Monitoring in System Settings."
