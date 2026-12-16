#!/usr/bin/env python3
"""
Gamepad -> keyboard/mouse bridge.

Reads a game pad with pygame (SDL's game controller API, which gives the same
button names for every controller) and synthesizes global keyboard, mouse and
scroll events with `pynput`.

    pip install pygame pynput

(The `inputs` library was tried first, but it cannot read gamepads on macOS.)

macOS: grant your terminal "Accessibility" (and "Input Monitoring") access in
System Settings > Privacy & Security, otherwise the synthetic events are ignored.

Button names below are PHYSICAL positions, as SDL names them (A = bottom,
B = right, X = left, Y = top). On a Nintendo-layout pad the bottom button is
labelled "B" and the right one "A", so the labelled A is SDL's B.

Default mapping (Nintendo labels in brackets):
    Left stick            -> move mouse; click it: on-screen keyboard (D-pad move, A type, B delete, click again to close, hold L = shift)
    Right stick           -> scroll
    D-pad                 -> arrow keys
    right button  [A]     -> left click
    bottom button [B]     -> delete (backspace)
    top button    [X]     -> tap: copy (Cmd+C); hold: cut (Cmd+X)
    left button   [Y]     -> tap: space; hold: emoji picker (Ctrl+Cmd+Space)
    + (start)             -> enter
    L  (left bumper)      -> shift
    R  (right bumper)     -> control
    ZL (left trigger)     -> tab (hold = Cmd+Tab app switcher. D-pad L/R to pick, release to switch)
    ZR (right trigger)    -> Option on a Mac, Alt on Windows (labelled to match)
    - (select/back)       -> RIGHT control (hold to talk to Whisper Flow)
    Capture (picture)     -> tap: paste (Cmd+V); hold: Cmd+Ctrl+Shift+4 screenshot to clipboard
    Tap Home              -> overlay: solid -> see-through -> hidden -> solid ...
    Hold Home (0.4s)      -> COMMAND MODE: the overlay becomes a menu, and the NEXT button you
                             press sends its shortcut (D-pad left undo, right redo, A select all,
                             B save, D-pad up find, down clear = Cmd+K, + Ctrl+C, X kill this program), then the mode
                             switches off. Tap Home to cancel.

Ctrl+C to quit.
"""
import os
import sys
import threading
import time

# Bumped with every change to the program (0.<feature>.<fix>), shown on the overlay and at startup.
# 0.1.0  first numbered version: stacked tap/hold labels on X and Y, version on the overlay
# 0.1.1  consistent lowercase button labels
# 0.2.0  long-hold bksp sends Escape (backspace now fires on release)
# 0.5.0  Capture: tap = paste, hold = screenshot (swapped)
# 0.7.2  overlay: measures the usable screen (minus menu bar and Dock) and hops to the corner farthest from the cursor, with padding
# 0.7.1  keyboard: removed @ (shift+2), added ' ; / with shifted partners " : ?, and . shares with ,
# 0.7.0  keyboard: B deletes (hold repeats), only a left-stick click closes it; mouse clamps to the screen edges;
#        PlayStation touchpad / Xbox Share count as Capture
# 0.6.2  keyboard: one page; hold L for shift (numbers -> symbols, capitals); Space/Enter/Tab stay on the controller
# 0.6.1  ZR is labelled Option on a Mac, Alt on Windows; scroll 20% faster (70 -> 84)
# 0.6.0  left stick click opens an on-screen keyboard (D-pad moves, A types, B closes)
# 0.5.3  top mouse speed lowered to 85% (900 -> 765 px/s)
# 0.5.2  ask for permissions on the first pad input, not at startup
# 0.5.1  command menu: X now KILLS the program (exits) instead of restarting it; + is plain Ctrl+C
# 0.4.2  fix: ZL pill highlights again
# 0.4.1  removed the L+hold-ZL Cmd+Shift+Space chord
# 0.4.0  right stick click = Spotlight (Cmd+Space)
# 0.3.2  keep the command menu up while Home is still held, for chained commands
# 0.3.1  hold ZL while holding L (shift) = Cmd+Shift+Space
# 0.3.0  hold ZL = Cmd+Tab app switcher (tap Tab now fires on release)
# 0.2.1  command menu stays up until a combo or Home (no timeout)
VERSION = "0.7.2"

# Must be set before pygame is imported / initialised.
os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"  # keep reading when unfocused
if "--no-overlay" in sys.argv:
    os.environ["SDL_VIDEODRIVER"] = "dummy"                # no window at all
os.environ["SDL_GAMECONTROLLER_USE_BUTTON_LABELS"] = "0"   # physical positions, not labels
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import pygame
from pygame._sdl2 import controller as sdl_controller
from pynput.keyboard import Controller as Keyboard
from pynput.keyboard import Key
from pynput.mouse import Button
from pynput.mouse import Controller as Mouse

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
DEADZONE = 0.15          # ignore stick values below this (0..1)
MOUSE_SPEED = 765.0      # pixels/second at full stick deflection (was 900; now 85%)
SCROLL_SPEED = 84.0      # scroll "clicks"/second at full deflection (was 70; now 20% faster)
# Response curves: output = deflection ** curve. 1 = linear, 2 = gentle start / precise at low
# push, <1 = more sensitive at low push. Both sticks speed up the harder you push.
MOUSE_CURVE = 2.0
SCROLL_CURVE = 1.4
INVERT_SCROLL = False    # flip if scrolling feels backwards
TRIGGER_THRESHOLD = 0.4  # analog triggers count as "pressed" past this (0..1)
TICK = 1 / 120           # movement loop interval
ALT_NAME = "Option" if sys.platform == "darwin" else "Alt"   # what ZR is called on this computer

C = pygame

# Controller button -> keyboard key (held while the button is held)
BUTTON_TO_KEY = {
    C.CONTROLLER_BUTTON_LEFTSHOULDER: Key.shift,      # L
    C.CONTROLLER_BUTTON_RIGHTSHOULDER: Key.ctrl_l,  # R
    C.CONTROLLER_BUTTON_START: Key.enter,             # +
    C.CONTROLLER_BUTTON_BACK: Key.ctrl_r,             # -  RIGHT control (Whisper Flow)
    C.CONTROLLER_BUTTON_DPAD_UP: Key.up,
    C.CONTROLLER_BUTTON_DPAD_DOWN: Key.down,
    C.CONTROLLER_BUTTON_DPAD_LEFT: Key.left,
    C.CONTROLLER_BUTTON_DPAD_RIGHT: Key.right,
}

# Controller button -> mouse button
BUTTON_TO_MOUSE = {
    C.CONTROLLER_BUTTON_B: Button.left,               # right button [A]
}

# Buttons with two shortcuts, no command mode needed: a tap sends the first, holding for
# TAP_HOLD_SECONDS sends the second instead. Nintendo labels: top = X, left = Y.
TAP_HOLD_SECONDS = 0.4
BUTTON_TAP_HOLD = {
    C.CONTROLLER_BUTTON_Y: ((Key.cmd, "c"), (Key.cmd, "x")),   # X (top): tap = copy, hold = cut
    C.CONTROLLER_BUTTON_X: ((Key.space,), (Key.ctrl, Key.cmd, Key.space)),  # Y (left): tap = space, hold = emoji picker
    C.CONTROLLER_BUTTON_A: ((Key.backspace,), (Key.esc,)),  # bottom [B]: tap = backspace, hold = escape
}
tap_hold_state = {}  # button -> {"since": press time or None, "fired": hold shortcut already sent}

# Capture / screenshot button ("picture" button) -> tap a key chord.
# SDL reports it as controller button 15 ("misc1"). If pressing it with --debug shows no
# ControllerButtonDown, look for a JoyButtonDown index instead and put it in CAPTURE_JOY_BUTTONS.
# Switch Capture and Xbox Series Share are SDL "misc1" (15); the PlayStation touchpad click is 20.
CAPTURE_CONTROLLER_BUTTONS = {15, 20}
CAPTURE_JOY_BUTTONS = set()
# Cmd+Ctrl+Shift+4 = drag-select a region and copy it to the clipboard.
# (use "3" for the whole screen, or drop Key.ctrl to save a file to the Desktop instead)
SCREENSHOT_CHORD = (Key.cmd, Key.ctrl, Key.shift)
SCREENSHOT_KEY = "4"

# Home: a quick tap cycles the overlay (solid / see-through / hidden). HOLDING it for
# HOME_HOLD_SECONDS arms command mode: you can let go, and the NEXT button you press sends a
# Command shortcut instead of its normal key, then the mode switches itself off. Tap Home to
# cancel. It stays up until you press a combo or tap Home: no timeout.
HOME_HOLD_SECONDS = 0.4

CMD, CTRL, SHIFT = Key.cmd, Key.ctrl, Key.shift
# The menu fills two columns left to right, so undo and redo sit side by side on the top row.
# (name shown on the menu, kind, control, keys to press together, what it does, shortcut text)
# Names use the Nintendo labels printed on the controller (SDL's A/B/X/Y are rotated: SDL B = labelled A).
quit_requested = False


def request_quit():
    global quit_requested
    quit_requested = True


LAYER = [
    ("Lf", "btn", C.CONTROLLER_BUTTON_DPAD_LEFT,  (CMD, "z"),        "undo",         "Cmd+Z"),
    ("Rt", "btn", C.CONTROLLER_BUTTON_DPAD_RIGHT, (CMD, SHIFT, "z"), "redo",         "Cmd+Shift+Z"),
    ("A",  "btn", C.CONTROLLER_BUTTON_B,          (CMD, "a"),        "select all",   "Cmd+A"),
    ("B",  "btn", C.CONTROLLER_BUTTON_A,          (CMD, "s"),        "save",         "Cmd+S"),
    ("Up", "btn", C.CONTROLLER_BUTTON_DPAD_UP,    (CMD, "f"),        "find",         "Cmd+F"),
    ("Dn", "btn", C.CONTROLLER_BUTTON_DPAD_DOWN,  (CMD, "k"),        "clear",        "Cmd+K"),
    ("+",  "btn", C.CONTROLLER_BUTTON_START,      (CTRL, "c"),       "ctrl+c",       "Ctrl+C"),
    ("X",  "btn", C.CONTROLLER_BUTTON_Y,          request_quit,      "KILL program", "quit"),
]
LAYER_BUTTONS = {ctl: keys for _, _, ctl, keys, _, _ in LAYER}

# Analog triggers -> keys
TRIGGER_TO_KEY = {
    C.CONTROLLER_AXIS_TRIGGERRIGHT: Key.alt,        # ZR
}
# --------------------------------------------------------------------------- #

DEBUG = "--debug" in sys.argv  # print every controller event received

keyboard = Keyboard()
mouse = Mouse()

state = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "ry": 0.0}
raw_sticks = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "ry": 0.0}  # un-curved, for the overlay
overlay_ref = []  # holds the overlay (if any) so Home can toggle it
# ZL: a tap sends Tab (on release); holding it for TAP_HOLD_SECONDS opens the Cmd+Tab app switcher
# and keeps Cmd down while ZL stays held. Pick a program with D-pad left/right (or tap ZL again
# is not needed), then let go of ZL to switch.
ZL_AXIS = C.CONTROLLER_AXIS_TRIGGERLEFT
zl_state = {"since": None, "fired": False}
trigger_vals = {}  # trigger axis -> 0..1, for the overlay
held_keys = set()
pads = {}  # instance id -> open Controller (must be kept alive to receive events)


# Whisper Flow (and other push-to-talk apps) watch for a lone modifier via macOS
# "flags changed" events. pynput sends modifiers as ordinary key-down/up events, which
# those apps ignore, so right control is posted as a real flags-changed event instead.
try:
    from Quartz import (CGEventCreateKeyboardEvent, CGEventPost, CGEventSetFlags,
                        CGEventSetType, kCGEventFlagMaskControl, kCGEventFlagsChanged,
                        kCGHIDEventTap)
    RIGHT_CTRL_KEYCODE = 62
    RIGHT_CTRL_DEVICE_BIT = 0x2000  # NX_DEVICERCTLKEYMASK
except ImportError:  # not macOS
    CGEventCreateKeyboardEvent = None


def post_right_ctrl(down):
    ev = CGEventCreateKeyboardEvent(None, RIGHT_CTRL_KEYCODE, down)
    CGEventSetType(ev, kCGEventFlagsChanged)
    CGEventSetFlags(ev, (kCGEventFlagMaskControl | RIGHT_CTRL_DEVICE_BIT) if down else 0)
    CGEventPost(kCGHIDEventTap, ev)


# Mouse events are stamped with the modifiers this program is deliberately holding (and no
# others), so a click can never turn into a Cmd-click / Ctrl-click / Option-click because some
# modifier state went stale (Cmd-click reveals an app in Finder and opens Slack chats in a new
# tab). A stray modifier is logged to ~/Library/Logs/gamepad-bridge-stray.log so it can be traced.
STRAY_LOG = os.path.expanduser("~/Library/Logs/gamepad-bridge-stray.log")
last_action = {"what": "start", "at": 0.0}   # the last key chord we sent, for the log
_stray_seen = {"flags": 0}


def _intended_flags():
    import Quartz as Q
    flags = 0
    for key, mask in ((Key.cmd, Q.kCGEventFlagMaskCommand), (Key.shift, Q.kCGEventFlagMaskShift),
                      (Key.ctrl, Q.kCGEventFlagMaskControl), (Key.ctrl_l, Q.kCGEventFlagMaskControl),
                      (Key.ctrl_r, Q.kCGEventFlagMaskControl), (Key.alt, Q.kCGEventFlagMaskAlternate)):
        if key in held_keys:
            flags |= mask
    return flags


try:
    import Quartz as _Q
    import pynput.mouse._darwin as _pynput_mouse
    _MOD_MASK = (_Q.kCGEventFlagMaskCommand | _Q.kCGEventFlagMaskShift
                 | _Q.kCGEventFlagMaskControl | _Q.kCGEventFlagMaskAlternate)

    class _MouseQuartz:
        """pynput's mouse module talks to Quartz through this, so every event passes here."""
        def __getattr__(self, name):
            return getattr(_Q, name)

        def CGEventPost(self, tap, event):
            want = _intended_flags()
            have = _Q.CGEventGetFlags(event) & _MOD_MASK
            stray = have & ~want
            if stray != _stray_seen["flags"]:
                _stray_seen["flags"] = stray
                if stray:
                    try:
                        with open(STRAY_LOG, "a") as fh:
                            fh.write(f"{time.strftime('%F %T')} stray modifier flags {stray:#x} on a mouse event; "
                                     f"last chord: {last_action['what']} "
                                     f"{time.perf_counter() - last_action['at']:.1f}s ago\n")
                    except OSError:
                        pass
            _Q.CGEventSetFlags(event, (_Q.CGEventGetFlags(event) & ~_MOD_MASK) | want)
            _Q.CGEventPost(tap, event)

    _pynput_mouse.Quartz = _MouseQuartz()
except Exception:   # not macOS, or pynput changed: fall back to plain events
    pass


def press(key):
    if key not in held_keys:
        held_keys.add(key)
        if DEBUG:
            print("press:", key)
        if key == Key.ctrl_r and CGEventCreateKeyboardEvent:
            post_right_ctrl(True)
        else:
            keyboard.press(key)


def release(key):
    if key in held_keys:
        held_keys.discard(key)
        if DEBUG:
            print("release:", key)
        if key == Key.ctrl_r and CGEventCreateKeyboardEvent:
            post_right_ctrl(False)
        else:
            keyboard.release(key)


def normalize_stick(raw, curve):
    v = max(-1.0, min(1.0, raw / 32768.0))
    if abs(v) < DEADZONE:
        return 0.0
    # rescale so output starts at 0 just outside the deadzone, then curve for precision
    v = (abs(v) - DEADZONE) / (1 - DEADZONE) * (1 if v > 0 else -1)
    return (abs(v) ** curve) * (1 if v > 0 else -1)


def tap_screenshot_chord():
    keys = [k for k in SCREENSHOT_CHORD]
    if DEBUG:
        print("screenshot chord")
    last_action.update(what="screenshot", at=time.perf_counter())
    try:
        for k in keys:
            keyboard.press(k)
        keyboard.press(SCREENSHOT_KEY)
        keyboard.release(SCREENSHOT_KEY)
    finally:
        for k in reversed(keys):
            keyboard.release(k)


down_buttons = set()
capture_state = {"since": None, "shot": False}
SHOT_HOLD_SECONDS = 0.4  # hold Capture this long to take a screenshot instead of pasting
command_armed_at = None  # when command mode was armed (None = off)
home_down_at = None      # when Home went down (None = not held)
home_handled = False     # this Home press already did its job (armed / cancelled), so no tap on release
home_chorded = False     # a command was sent while Home was still held (menu stays up until Home is let go)
layer_consumed = set()   # buttons whose press was taken by command mode, so their release is too


permissions_asked = False


def ensure_permissions():
    """Ask macOS for Accessibility + Input Monitoring the first time the pad is actually used
    (not at startup). Each request only shows a prompt when that permission is missing."""
    global permissions_asked
    if permissions_asked:
        return
    permissions_asked = True
    try:
        import ApplicationServices as AS
        if not AS.AXIsProcessTrustedWithOptions({AS.kAXTrustedCheckOptionPrompt: True}):
            print("Asked for Accessibility permission - enable it in the prompt, then press again.")
        if not AS.CGPreflightListenEventAccess():
            AS.CGRequestListenEventAccess()
            print("Asked for Input Monitoring permission.")
    except ImportError:
        pass


# --- on-screen keyboard -------------------------------------------------------------------
# Click the left stick to open it. The D-pad moves the highlight, A types the highlighted key,
# B deletes (hold to repeat), and only another left-stick click closes it. (Nintendo labels: A = right button, B = bottom.)
OSK_OPEN_BUTTON = C.CONTROLLER_BUTTON_LEFTSTICK
OSK_PICK_BUTTON = C.CONTROLLER_BUTTON_B      # right button [A]
OSK_DELETE_BUTTON = C.CONTROLLER_BUTTON_A    # bottom button [B]: backspace while the keyboard is open
OSK_DPAD = {                                 # D-pad button -> (columns, rows) to move
    C.CONTROLLER_BUTTON_DPAD_LEFT: (-1, 0), C.CONTROLLER_BUTTON_DPAD_RIGHT: (1, 0),
    C.CONTROLLER_BUTTON_DPAD_UP: (0, -1), C.CONTROLLER_BUTTON_DPAD_DOWN: (0, 1),
}
OSK_REPEAT_DELAY, OSK_REPEAT_RATE = 0.4, 0.09                # hold a D-pad direction to keep moving


OSK_SHIFT_BUTTON = C.CONTROLLER_BUTTON_LEFTSHOULDER   # L: hold it for Shift (it shifts the keyboard)
OSK_BUTTONS = {OSK_PICK_BUTTON, OSK_DELETE_BUTTON, OSK_SHIFT_BUTTON, *OSK_DPAD}   # taken over while open
# Shift turns the number row into its symbols and letters into capitals.
OSK_SHIFTED = dict(zip("1234567890", "!@#$%^&*()"))
OSK_SHIFTED.update({"'": '"', ".": ",", ";": ":", "/": "?"})   # keys that share: ' / ", . / ",", ; / :, / / ?

# Space, Enter, Tab, Cmd/Ctrl/Option and the rest are already on the controller (Y, +, ZL, R, ZR),
# so they work as usual while the keyboard is open and are not repeated on the screen.
# Backspace is the controller's B button while the keyboard is open (hold to repeat).
# Each key is (label, kind, value, width in columns); the keyboard is 10 columns wide.
OSK_ROWS = [
    [(ch, "char", ch, 1) for ch in "1234567890"],
    [(ch, "char", ch, 1) for ch in "qwertyuiop"],
    [(ch, "char", ch, 1) for ch in "asdfghjkl'"],
    [(ch, "char", ch, 1) for ch in "zxcvbnm.;/"],
]
osk = {"open": False, "row": 1, "idx": 0}
osk_del = {"next": None}               # when a held B repeats its backspace next (None = not held)
osk_nav = {"btn": None, "next": 0.0}   # the D-pad direction being held, and when it repeats next


def osk_shifted():
    return osk["open"] and OSK_SHIFT_BUTTON in down_buttons


def _osk_char(value):
    """The character a key types right now (shift: capitals and number-row symbols)."""
    if osk_shifted():
        return OSK_SHIFTED.get(value) or (value.upper() if value.isalpha() else value)
    return value


def _osk_center(row, idx):
    return sum(k[3] for k in row[:idx]) + row[idx][3] / 2     # horizontal centre, in columns


def _osk_nearest(row, center):
    return min(range(len(row)), key=lambda i: abs(_osk_center(row, i) - center))


def osk_move(dx, dy):
    if dy:
        center = _osk_center(OSK_ROWS[osk["row"]], osk["idx"])
        osk["row"] = (osk["row"] + dy) % len(OSK_ROWS)
        osk["idx"] = _osk_nearest(OSK_ROWS[osk["row"]], center)
    if dx:
        osk["idx"] = (osk["idx"] + dx) % len(OSK_ROWS[osk["row"]])


def osk_press():
    """Type the highlighted key."""
    _, kind, value, _ = OSK_ROWS[osk["row"]][osk["idx"]]
    if kind == "char":
        ch = _osk_char(value)
        try:
            keyboard.type(ch)
        except Exception as exc:                        # a character this layout cannot produce
            print(f"(could not type {ch!r}: {exc})")
    else:
        tap_chord((value,))


def osk_set(on):
    if on == osk["open"]:
        return
    osk["open"], osk_nav["btn"], osk_del["next"] = on, None, None
    if on:
        set_command_mode(False)                         # the three views are exclusive
        release_all()                                   # nothing held (arrows, shift...) while typing
    print("On-screen keyboard", "open" if on else "closed")


def osk_view():
    """What the overlay draws: rows of (label, width, highlighted)."""
    return [[(_osk_char(label) if kind == "char" else label, span,
              r == osk["row"] and i == osk["idx"])
             for i, (label, kind, _, span) in enumerate(row)]
            for r, row in enumerate(OSK_ROWS)]


def paste():
    last_action.update(what="paste", at=time.perf_counter())
    keyboard.press(Key.cmd)
    try:
        keyboard.press("v")
        keyboard.release("v")
    finally:
        keyboard.release(Key.cmd)


def layer_active():
    return command_armed_at is not None


def set_command_mode(on):
    global command_armed_at
    command_armed_at = time.perf_counter() if on else None
    if on:
        osk_set(False)                                  # the three views are exclusive


def tap_chord(keys):
    last_action.update(what="+".join(str(k) for k in keys), at=time.perf_counter())
    pressed = []
    try:
        for k in keys:
            pressed.append(k)
            keyboard.press(k)
    finally:
        for k in reversed(pressed):
            keyboard.release(k)


# --- multi-click -------------------------------------------------------------------------
# macOS decides "double-click" (select a word) and "triple-click" (select a paragraph) from a
# click-count field on each mouse event. pynput only fills it in for its own click() helper,
# so presses sent one at a time look like single clicks forever. We count the clicks ourselves
# (same spot, within the system double-click time) and hand the count to pynput.
MULTI_CLICK_RADIUS = 6   # pixels the pointer may drift between clicks of one multi-click
click_info = {"time": 0.0, "pos": (0, 0), "count": 0}


def _double_click_interval():
    try:
        from AppKit import NSEvent
        return float(NSEvent.doubleClickInterval())
    except Exception:
        return 0.5


def mouse_button(button, down):
    if not hasattr(mouse, "_click"):         # not pynput's macOS controller: plain press/release
        (mouse.press if down else mouse.release)(button)
        return
    if down:
        now, pos = time.perf_counter(), mouse.position
        near = (abs(pos[0] - click_info["pos"][0]) <= MULTI_CLICK_RADIUS
                and abs(pos[1] - click_info["pos"][1]) <= MULTI_CLICK_RADIUS)
        if near and now - click_info["time"] <= _double_click_interval():
            click_info["count"] = click_info["count"] + 1 if click_info["count"] < 3 else 1
        else:
            click_info["count"] = 1
        click_info["time"], click_info["pos"] = now, pos
        if DEBUG:
            print("click count:", click_info["count"])
        mouse._click = click_info["count"] - 1   # pynput adds 1 as it presses
        mouse.press(button)
    else:
        mouse.release(button)                    # carries the same count
        mouse._click = None


def handle_button(button, down):
    global home_down_at, home_handled, home_chorded
    (down_buttons.add if down else down_buttons.discard)(button)
    if button == C.CONTROLLER_BUTTON_GUIDE:
        if down:
            home_down_at = time.perf_counter()
            home_handled = layer_active()   # pressed while armed: this press cancels the mode
            if home_handled:
                set_command_mode(False)
        else:
            if not home_handled and overlay_ref:
                overlay_ref[0].toggle()     # a quick tap cycles solid / see-through / hidden
            home_down_at, home_handled = None, False
            if home_chorded:                # let go of Home after using commands: close the menu
                home_chorded = False
                set_command_mode(False)
        return
    if down and layer_active() and button == OSK_OPEN_BUTTON:   # command view -> keyboard view
        layer_consumed.add(button)
        osk_set(True)                                   # also leaves command mode
        return
    # command mode: the next mapped button sends its shortcut, then the mode switches off
    if down and layer_active() and button in LAYER_BUTTONS:
        if DEBUG:
            print("command:", button)
        action = LAYER_BUTTONS[button]
        action() if callable(action) else tap_chord(action)
        layer_consumed.add(button)
        if C.CONTROLLER_BUTTON_GUIDE in down_buttons:
            home_chorded = True             # Home still held: keep the menu up for more commands
        else:
            set_command_mode(False)
        return
    if not down and button in layer_consumed:
        layer_consumed.discard(button)
        if osk_nav["btn"] == button:
            osk_nav["btn"] = None
        if button == OSK_DELETE_BUTTON:
            osk_del["next"] = None
        return
    if button == OSK_OPEN_BUTTON:                       # click the left stick: keyboard on / off
        if down:
            osk_set(not osk["open"])
        return
    if osk["open"] and down and button in OSK_BUTTONS:  # the keyboard takes over these buttons
        layer_consumed.add(button)                      # ...and their release, so nothing else fires
        if button == OSK_PICK_BUTTON:
            osk_press()
        elif button == OSK_DELETE_BUTTON:
            tap_chord((Key.backspace,))
            osk_del["next"] = time.perf_counter() + OSK_REPEAT_DELAY
        elif button == OSK_SHIFT_BUTTON:
            pass                                        # held: osk_shifted() reads it; no Shift sent
        else:
            osk_move(*OSK_DPAD[button])
            osk_nav["btn"], osk_nav["next"] = button, time.perf_counter() + OSK_REPEAT_DELAY
        return
    if button in CAPTURE_CONTROLLER_BUTTONS:
        if down:
            capture_state["since"], capture_state["shot"] = time.perf_counter(), False
        elif capture_state["since"] is not None:
            if not capture_state["shot"]:  # released before the hold threshold: a tap
                paste()
            capture_state["since"] = None
    elif button == C.CONTROLLER_BUTTON_RIGHTSTICK:
        if down:
            tap_chord((Key.cmd, Key.space))     # click the right stick: Spotlight
    elif button in BUTTON_TAP_HOLD:
        st = tap_hold_state.setdefault(button, {"since": None, "fired": False})
        if down:
            st["since"], st["fired"] = time.perf_counter(), False
        else:
            if not st["fired"]:          # let go before the hold time: it was a tap
                tap_chord(BUTTON_TAP_HOLD[button][0])
            st["since"] = None
    elif button in BUTTON_TO_KEY:
        (press if down else release)(BUTTON_TO_KEY[button])
    elif button in BUTTON_TO_MOUSE:
        mouse_button(BUTTON_TO_MOUSE[button], down)


def handle_axis(axis, value):
    for ax, name in ((C.CONTROLLER_AXIS_LEFTX, "lx"), (C.CONTROLLER_AXIS_LEFTY, "ly"),
                     (C.CONTROLLER_AXIS_RIGHTX, "rx"), (C.CONTROLLER_AXIS_RIGHTY, "ry")):
        if axis == ax:
            raw_sticks[name] = max(-1.0, min(1.0, value / 32768.0))
    if axis in TRIGGER_TO_KEY or axis == ZL_AXIS:
        trigger_vals[axis] = value / 32767.0
    if axis == C.CONTROLLER_AXIS_LEFTX:
        state["lx"] = normalize_stick(value, MOUSE_CURVE)
    elif axis == C.CONTROLLER_AXIS_LEFTY:
        state["ly"] = normalize_stick(value, MOUSE_CURVE)
    elif axis == C.CONTROLLER_AXIS_RIGHTX:
        state["rx"] = normalize_stick(value, SCROLL_CURVE)
    elif axis == C.CONTROLLER_AXIS_RIGHTY:
        state["ry"] = normalize_stick(value, SCROLL_CURVE)
    elif axis == ZL_AXIS:
        pressed = value / 32767.0 > TRIGGER_THRESHOLD
        if pressed and zl_state["since"] is None:
            zl_state["since"], zl_state["fired"] = time.perf_counter(), False
        elif not pressed and zl_state["since"] is not None:
            if zl_state["fired"]:
                release(Key.cmd)              # letting go of ZL picks the highlighted program
            else:
                tap_chord((Key.tab,))
            zl_state["since"] = None
    elif axis in TRIGGER_TO_KEY:
        pressed = value / 32767.0 > TRIGGER_THRESHOLD
        (press if pressed else release)(TRIGGER_TO_KEY[axis])


def _screen_bounds():
    """(left, top, right, bottom) of all displays together, in the pointer's coordinates."""
    try:
        import Quartz as Q
        err, ids, n = Q.CGGetActiveDisplayList(16, None, None)
        rects = [Q.CGDisplayBounds(d) for d in ids[:n]]
        if not rects:
            return None
        return (min(r.origin.x for r in rects), min(r.origin.y for r in rects),
                max(r.origin.x + r.size.width for r in rects) - 1,
                max(r.origin.y + r.size.height for r in rects) - 1)
    except Exception:
        return None


def move_mouse(dx, dy):
    """Move the pointer by (dx, dy), stopping at the screen edge so no overshoot builds up."""
    bounds = _screen_bounds()
    if not bounds:
        mouse.move(dx, dy)
        return
    x, y = mouse.position
    left, top, right, bottom = bounds
    nx, ny = min(max(x + dx, left), right), min(max(y + dy, top), bottom)
    if (nx, ny) != (x, y):
        mouse.position = (nx, ny)


def motion_loop():
    """Continuously turn stick positions into mouse movement / scrolling."""
    mx = my = sx = sy = 0.0  # sub-pixel accumulators
    last = time.perf_counter()
    while True:
        time.sleep(TICK)
        now = time.perf_counter()
        dt, last = now - last, now

        # stick Y: up is negative, which matches screen coordinates
        mx += state["lx"] * MOUSE_SPEED * dt
        my += state["ly"] * MOUSE_SPEED * dt
        dx, dy = int(mx), int(my)
        if dx or dy:
            mx -= dx
            my -= dy
            move_mouse(dx, dy)

        direction = 1 if INVERT_SCROLL else -1
        sx -= state["rx"] * SCROLL_SPEED * dt   # horizontal direction flipped in 0.6.5
        sy += state["ry"] * SCROLL_SPEED * dt * direction
        cx, cy = int(sx), int(sy)
        if cx or cy:
            sx -= cx
            sy -= cy
            mouse.scroll(cx, cy)


def release_all():
    zl_state["since"], zl_state["fired"] = None, False
    for key in list(held_keys):
        release(key)
    for btn in BUTTON_TO_MOUSE.values():
        mouse.release(btn)
    for k in state:
        state[k] = 0.0


def open_pad(device_index):
    if not sdl_controller.is_controller(device_index):
        return
    pad = sdl_controller.Controller(device_index)
    instance_id = pad.as_joystick().get_instance_id()
    if instance_id in pads:  # startup also fires a DEVICEADDED event for pads we already opened
        return
    pads[instance_id] = pad
    print(f"Connected: {pad.name}")


CHEAT_SHEET = """
  Left stick   mouse            Right stick  scroll          D-pad  arrow keys
  A  left click    B  backspace/esc(hold)    X  copy/cut(hold)    Y  space/emoji(hold)    +  enter       -  voice = RIGHT ctrl (Whisper Flow)
  Right stick click  spotlight        Left stick click  ON-SCREEN KEYBOARD (D-pad move, A type, B delete, click again to close, hold L = shift)
  L  shift         R  control      ZL tab/apps    ZR {ALT_NAME}
  Capture  tap=paste, hold=screenshot          Tap Home  cycle overlay solid/see-through/hidden
  HOLD HOME, then one button: Left=undo  Right=redo  A=select all  B=save  Up=find  Down=clear  +=Ctrl+C  X=KILL program   (tap Home to cancel)
  (a small always-on-top overlay shows these and lights up what you press;
   --no-overlay hides it, --map opens the big diagram in your browser.
   Saving a change to the code restarts the program by itself; --no-reload turns that off)
"""


WATCHED_FILES = [os.path.abspath(f) for f in (__file__, os.path.join(os.path.dirname(os.path.abspath(__file__)), "overlay.py"))]


def _mtimes():
    return [os.path.getmtime(f) if os.path.exists(f) else 0 for f in WATCHED_FILES]


def _files_compile():
    """Only reload into code that at least parses, so a half-finished edit can't kill the program."""
    for f in WATCHED_FILES:
        try:
            with open(f) as fh:
                compile(fh.read(), f, "exec")
        except (SyntaxError, ValueError) as exc:
            print(f"(not reloading: {os.path.basename(f)} has an error: {exc})")
            return False
    return True


def restart_program(reason):
    """Start this program again in place (same terminal, same arguments)."""
    print(f"{reason} - restarting...")
    release_all()
    try:
        pygame.quit()
    except Exception:
        pass
    os.execv(sys.executable, [sys.executable, "-u", os.path.abspath(__file__)] + sys.argv[1:])


def open_mapping_page():
    import webbrowser
    webbrowser.open("file://" + os.path.join(os.path.dirname(os.path.abspath(__file__)), "mapping.html"))


def main():
    global home_handled  # the loop below sets it when a Home hold arms command mode
    if "--map" in sys.argv:  # show the controller diagram and exit
        open_mapping_page()
        return
    print(f"Gamepad bridge v{VERSION}")
    print(CHEAT_SHEET.replace("{ALT_NAME}", ALT_NAME))
    pygame.display.init()
    pygame.joystick.init()
    sdl_controller.init()

    overlay = None
    if "--no-overlay" not in sys.argv:
        from overlay import Overlay
        overlay = Overlay(version=VERSION)
        overlay_ref.append(overlay)
        pygame.event.pump()

    for i in range(pygame.joystick.get_count()):
        open_pad(i)
    if overlay:
        overlay.set_connected(bool(pads))   # no controller, no overlay
    if not pads:
        print("No game pad found yet - plug one in (waiting)...")

    threading.Thread(target=motion_loop, daemon=True).start()
    try:
        from ApplicationServices import AXIsProcessTrusted
        if not AXIsProcessTrusted():
            print("Note: no Accessibility permission yet - macOS will ask the first time you use the pad.")
    except ImportError:
        pass
    print("Listening for game pad input... (Ctrl+C to quit)")

    next_draw = 0.0
    menu_shown = False
    auto_reload = "--no-reload" not in sys.argv
    seen_mtimes, next_check = _mtimes(), 0.0
    try:
        while True:
            now = time.perf_counter()
            if quit_requested:
                print("Kill requested from the controller - exiting.")
                raise KeyboardInterrupt
            if auto_reload and now >= next_check:  # saved a change to the code? pick it up
                next_check = now + 1.0
                current = _mtimes()
                if current != seen_mtimes:
                    seen_mtimes = current
                    if _files_compile():
                        restart_program("Code changed")
            if home_down_at is not None and not home_handled and now - home_down_at >= HOME_HOLD_SECONDS:
                home_handled = True          # held long enough: arm command mode (no tap on release)
                set_command_mode(True)
            if overlay and time.perf_counter() >= next_draw:
                next_draw = time.perf_counter() + 1 / 30
                show_menu = layer_active()
                show_osk = osk["open"] and not show_menu
                if (show_menu or show_osk) != menu_shown:  # the overlay becomes the menu / keyboard
                    menu_shown = show_menu or show_osk
                    overlay.set_layer(menu_shown)
                overlay.update_position(mouse.position)  # hop to the other corner if the cursor is near
                menu = None
                if show_menu:
                    menu = [(name, desc, keys, ctl in down_buttons) for name, _, ctl, _, desc, keys in LAYER]
                overlay.draw(down_buttons, raw_sticks, trigger_vals, menu=menu,
                             keyboard=osk_view() if show_osk else None)
            if osk["open"] and osk_nav["btn"] is not None and now >= osk_nav["next"]:
                osk_nav["next"] = now + OSK_REPEAT_RATE          # held D-pad direction keeps moving
                osk_move(*OSK_DPAD[osk_nav["btn"]])
            if osk["open"] and osk_del["next"] is not None and now >= osk_del["next"]:
                osk_del["next"] = now + OSK_REPEAT_RATE          # held B keeps deleting
                tap_chord((Key.backspace,))
            for b, (_, hold_keys) in BUTTON_TAP_HOLD.items():   # a held X turns copy into cut
                st = tap_hold_state.get(b)
                if st and st["since"] is not None and not st["fired"] and now - st["since"] >= TAP_HOLD_SECONDS:
                    st["fired"] = True
                    tap_chord(hold_keys)
            if zl_state["since"] is not None and not zl_state["fired"] and now - zl_state["since"] >= TAP_HOLD_SECONDS:
                zl_state["fired"] = True      # open the app switcher; Cmd stays down until ZL is released
                press(Key.cmd)
                keyboard.press(Key.tab)
                keyboard.release(Key.tab)
            cs = capture_state
            if cs["since"] is not None and not cs["shot"] and time.perf_counter() - cs["since"] >= SHOT_HOLD_SECONDS:
                cs["shot"] = True  # once per hold
                tap_screenshot_chord()
            for ev in pygame.event.get():
                if DEBUG and ev.type != pygame.CONTROLLERAXISMOTION:
                    print("event:", ev)
                elif DEBUG and abs(ev.value) > 8000:
                    print("axis:", ev.axis, ev.value)
                if ev.type == pygame.CONTROLLERBUTTONDOWN or (
                        ev.type == pygame.CONTROLLERAXISMOTION and abs(ev.value) > 8000):
                    ensure_permissions()   # first real input: ask now, not at startup
                if ev.type == pygame.CONTROLLERBUTTONDOWN:
                    handle_button(ev.button, True)
                elif ev.type == pygame.JOYBUTTONDOWN and ev.button in CAPTURE_JOY_BUTTONS:
                    tap_screenshot_chord()
                elif ev.type == pygame.CONTROLLERBUTTONUP:
                    handle_button(ev.button, False)
                elif ev.type == pygame.CONTROLLERAXISMOTION:
                    handle_axis(ev.axis, ev.value)
                elif ev.type == pygame.CONTROLLERDEVICEADDED:
                    open_pad(ev.device_index)
                elif ev.type == pygame.CONTROLLERDEVICEREMOVED:
                    pad = pads.pop(ev.instance_id, None)
                    if pad:
                        pad.quit()
                    release_all()
                    osk_set(False)
                    print("Game pad disconnected.")
            if overlay:
                overlay.set_connected(bool(pads))   # appears on plug-in, disappears on unplug
            time.sleep(0.004)
    except KeyboardInterrupt:
        pass
    finally:
        release_all()
        try:
            pygame.quit()
        except Exception:
            pass


if __name__ == "__main__":
    main()
