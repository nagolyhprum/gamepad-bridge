#!/bin/bash
# Gamepad Bridge installer for macOS.
#
#   Option A (from a clone):   ./install.sh
#   Option B (one line):       curl -fsSL https://raw.githubusercontent.com/nagolyhprum/gamepad-bridge/main/install.sh | bash
#
# Pass --no-autostart to skip start-at-login (via curl: ... | bash -s -- --no-autostart).
# It checks prerequisites, creates a private Python environment, installs the
# dependencies, and builds "Gamepad Bridge.app" into ~/Applications.
set -euo pipefail

REPO="nagolyhprum/gamepad-bridge"
SRC_DIR="$HOME/.gamepad-bridge"

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

[[ "$(uname -s)" == "Darwin" ]] || fail "Gamepad Bridge only runs on macOS."

# 1. Xcode Command Line Tools (provide clang, used to build the launcher, and a Python 3).
if ! xcode-select -p >/dev/null 2>&1; then
  say "Installing Xcode Command Line Tools (a system dialog will appear)..."
  xcode-select --install || true
  fail "Finish the Command Line Tools install, then run this installer again."
fi
command -v clang >/dev/null || fail "clang not found. Run: xcode-select --install"

# 2. Locate the project: this clone, or download it.
HERE=""
if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
  HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi
if [[ -n "$HERE" && -f "$HERE/gamepad_to_keyboard.py" ]]; then
  PROJECT="$HERE"
else
  say "Downloading Gamepad Bridge to $SRC_DIR ..."
  rm -rf "$SRC_DIR.tmp"; mkdir -p "$SRC_DIR.tmp"
  curl -fsSL "https://github.com/$REPO/archive/refs/heads/main.tar.gz" | tar -xz -C "$SRC_DIR.tmp" --strip-components=1
  rm -rf "$SRC_DIR"; mv "$SRC_DIR.tmp" "$SRC_DIR"
  PROJECT="$SRC_DIR"
fi

# 3. Pick a Python. pygame ships wheels for 3.9-3.13; prefer a supported one.
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3.9 /usr/bin/python3 python3; do
  if command -v "$c" >/dev/null 2>&1; then
    p="$(command -v "$c")"
    if "$p" -c 'import sys; sys.exit(0 if (3,9) <= sys.version_info[:2] <= (3,13) else 1)' 2>/dev/null; then
      PY="$p"; break
    fi
  fi
done
[[ -n "$PY" ]] || fail "Need Python 3.9-3.13. Install one (e.g. 'brew install python@3.13') and re-run."
say "Using $("$PY" --version) at $PY"

# 4. Virtual environment + dependencies.
cd "$PROJECT"
if [[ ! -x .venv/bin/python ]]; then
  say "Creating virtual environment..."
  "$PY" -m venv .venv
fi
say "Installing dependencies (this can take a minute)..."
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt

# 5. Build the app.
say "Building the app..."
/bin/zsh ./build_app.sh

# 6. Start at login (skip with: ./install.sh --no-autostart).
if [[ " $* " != *" --no-autostart "* ]]; then
  say "Enabling start at login..."
  bash ./autostart.sh on
fi

cat <<MSG

Installed: ~/Applications/Gamepad Bridge.app

First launch - grant permissions in System Settings > Privacy & Security:
  - Accessibility      (lets the app type and move the mouse for you)
  - Input Monitoring   (lets it read your game pad)
Add "Gamepad Bridge" to both lists, then reopen the app.

It will open automatically at login. Turn that off with: ./autostart.sh off
To update later, re-run this installer. To remove it: ./uninstall.sh
MSG
