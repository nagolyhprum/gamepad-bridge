# Gamepad Bridge

Turns a game pad into a keyboard and mouse on macOS: left stick moves the cursor, right stick scrolls, buttons map to keys and shortcuts, plus an on-screen keyboard, overlay and command mode. See the header of [`gamepad_to_keyboard.py`](gamepad_to_keyboard.py) for the full mapping, and [`mapping.html`](mapping.html) for a printable cheat sheet.

## Install

Requires macOS, and Xcode Command Line Tools (the installer prompts for them if missing).

```bash
curl -fsSL https://raw.githubusercontent.com/nagolyhprum/gamepad-bridge/main/install.sh | bash
```

Or from a clone:

```bash
git clone https://github.com/nagolyhprum/gamepad-bridge.git
cd gamepad-bridge
./install.sh
```

This creates a private Python environment, installs the dependencies, and builds a self-contained **Gamepad Bridge.app** in `~/Applications`.

### First launch

In **System Settings > Privacy & Security**, add *Gamepad Bridge* to **Accessibility** and **Input Monitoring**, then reopen the app. Without these, macOS ignores the synthetic input.

### Start at login

The installer makes the app open automatically at login (a per-user LaunchAgent, no admin rights). Manage it with:

```bash
./autostart.sh off     # disable
./autostart.sh on      # enable again
./autostart.sh status
```

Skip it at install time with `./install.sh --no-autostart`.

### Update / uninstall

Re-run the installer to update. Remove with `./uninstall.sh`, which stops the app, turns off start-at-login, revokes its Accessibility / Input Monitoring permissions and deletes the app.

## Run from source (development)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python gamepad_to_keyboard.py
```
Your terminal needs the same two permissions when running this way.
