#!/bin/bash
# Fully removes Gamepad Bridge: stops it, turns off start-at-login, revokes its macOS
# permissions (Accessibility, Input Monitoring, ...), deletes the app and the downloaded
# source copy (if the one-line installer made one). Your clone of the repo is left alone.
set -uo pipefail

BUNDLE_ID="local.gamepad-bridge"
APP="$HOME/Applications/Gamepad Bridge.app"

echo "Stopping Gamepad Bridge..."
pkill -f "$APP/Contents" 2>/dev/null || true

echo "Removing start-at-login..."
launchctl bootout "gui/$(id -u)/$BUNDLE_ID" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$BUNDLE_ID.plist"

echo "Revoking permissions..."
if tccutil reset All "$BUNDLE_ID" >/dev/null 2>&1; then
  echo "  Accessibility, Input Monitoring and other permissions reset for $BUNDLE_ID."
else
  echo "  Could not reset automatically. Remove 'Gamepad Bridge' by hand in"
  echo "  System Settings > Privacy & Security > Accessibility and Input Monitoring (select it, click -)."
fi

if [[ -d "$APP" ]]; then rm -rf "$APP" && echo "Removed $APP"; fi
if [[ -d "$HOME/.gamepad-bridge" ]]; then rm -rf "$HOME/.gamepad-bridge" && echo "Removed ~/.gamepad-bridge"; fi

echo "Done."
echo "Note: if you ever ran it from source in Terminal, that Terminal app has its own"
echo "permission entries; remove those in System Settings if you no longer want them."
