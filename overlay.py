"""
Tiny always-on-top controller overlay for gamepad_to_keyboard.py.

Draws a small controller diagram that shows what each control does and lights up
whatever you are pressing. The window ignores the mouse and never takes focus, so it
cannot get in the way of the keys the program is sending to your other apps.

Shapes are drawn at 3x and scaled down for smooth edges; the static artwork is rendered
once, and only the glowing / moving parts are redrawn each frame.
"""
import sys

import pygame

W, H = 360, 226
SS = 3                                  # supersampling factor for smooth edges

BASE = (8, 10, 16)
PANEL_TOP, PANEL_BOT = (22, 27, 42), (11, 13, 22)
BODY_TOP, BODY_BOT = (82, 90, 116), (36, 40, 56)
WELL = (14, 16, 24)
PART = (58, 64, 84)
PART_HI = (92, 100, 128)
TEXT = (226, 232, 246)
DIM = (120, 130, 158)
AMBER = (255, 190, 60)                  # a pressed button
HOLD = (226, 170, 80)                   # the part of a label that needs a long hold
CYAN = (70, 220, 255)                   # a moving stick
FACE = {"X": (90, 150, 255), "Y": (80, 210, 150), "B": (255, 205, 70), "A": (255, 95, 110)}

C = pygame

# What the ZR key is called on this computer: Option on a Mac, Alt everywhere else (Windows).
ALT_NAME = "option" if sys.platform == "darwin" else "alt"


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _gradient(size, top, bottom):
    surf = pygame.Surface(size)
    for y in range(size[1]):
        pygame.draw.line(surf, _lerp(top, bottom, y / max(1, size[1] - 1)), (0, y), (size[0], y))
    return surf


def _body_shape(surf, color, dy=0):
    """The controller silhouette: a rounded slab plus two grips."""
    s = SS
    pygame.draw.rect(surf, color, (14 * s, (48 + dy) * s, 332 * s, 130 * s), border_radius=62 * s)
    pygame.draw.ellipse(surf, color, (24 * s, (118 + dy) * s, 100 * s, 100 * s))
    pygame.draw.ellipse(surf, color, (236 * s, (118 + dy) * s, 100 * s, 100 * s))


def usable_area(point=None):
    """(left, top, right, bottom) of the usable part of a display, in the same top-left-origin
    point coordinates as the mouse pointer. It is the display under `point` (the main display
    if None or if no display contains it), minus the menu bar and the Dock, so the overlay never
    lands underneath them. Measured live every call, so it follows resolution, Dock size/position
    and display changes."""
    try:
        from AppKit import NSScreen
        screens = list(NSScreen.screens())
        main_h = screens[0].frame().size.height   # screens[0] is the one with the menu bar

        def top_left(r):                          # Cocoa is bottom-left origin; flip to top-left
            return (r.origin.x, main_h - (r.origin.y + r.size.height),
                    r.origin.x + r.size.width, main_h - r.origin.y)

        chosen = screens[0]
        if point is not None:
            for sc in screens:
                l, t, r, b = top_left(sc.frame())
                if l <= point[0] < r and t <= point[1] < b:
                    chosen = sc
                    break
        return top_left(chosen.visibleFrame())
    except Exception:
        sw, sh = pygame.display.get_desktop_sizes()[0]
        return (0, 25, sw, sh - 80)               # rough menu bar / Dock allowance

class Overlay:
    def __init__(self, margin=28, version=""):
        self.version = version
        import os
        # first position: bottom-right of the usable area (clear of the Dock), padded
        l, t, r, b = usable_area()
        os.environ["SDL_VIDEO_WINDOW_POS"] = f"{int(r - W - margin)},{int(b - H - margin)}"
        # created hidden: it only appears once a controller is connected (see set_connected)
        self.screen = pygame.display.set_mode((W, H), pygame.NOFRAME | pygame.HIDDEN)
        pygame.display.set_caption("Gamepad overlay")
        self.ns_window = None
        self.connected = False
        import sys
        # one frame only: the panel fills the whole window with square corners. (--round-overlay
        # asks macOS to clip the window to a rounded panel, but that is not reliable here.)
        self.radius = 18 if "--round-overlay" in sys.argv else 0
        self.mode = "solid"
        self.peeking = False
        self.margin = margin
        self.last_hop = float("-inf")
        from pygame._sdl2.video import Window
        self.win = Window.from_display_module()
        self._place(None)
        pygame.font.init()
        self.small = pygame.font.SysFont("helvetica", 11)
        self.bold = pygame.font.SysFont("helvetica", 12, bold=True)
        self._float_above_everything()
        self._build_static()

    MODES = ("solid", "faded", "hidden")
    ALPHA = {"solid": 1.0, "faded": 0.35}

    @property
    def visible(self):
        """Shown on screen (a controller is plugged in and you haven't hidden it)."""
        return self.connected and self.mode != "hidden"

    def _apply(self):
        """Put the window on screen, or take it off, to match the current state."""
        shown = self.visible or (self.peeking and self.connected)
        alpha = 1.0 if self.peeking else self.ALPHA.get(self.mode, 1.0)
        if self.ns_window is not None:
            if shown:
                self.ns_window.setAlphaValue_(alpha)
                self.ns_window.orderFrontRegardless()
            else:
                self.ns_window.orderOut_(None)
        elif shown:
            try:
                self.win.opacity = alpha
            except Exception:
                pass
            self.win.show()
        else:
            self.win.hide()

    def set_connected(self, connected):
        """No controller, no overlay: it only appears while a controller is plugged in."""
        if connected != self.connected:
            self.connected = connected
            self._apply()

    def set_layer(self, active):
        """While the command-mode menu is up, show it solid even if the overlay is faded/hidden."""
        self.peeking = active
        self._apply()

    def toggle(self):
        """Cycle solid -> see-through -> hidden -> solid ..."""
        self.mode = self.MODES[(self.MODES.index(self.mode) + 1) % len(self.MODES)]
        self._apply()

    def _place(self, cursor):
        """Put the overlay in the corner of the usable screen area that is FARTHEST from the
        cursor, `margin` points in from the edges (the menu bar and Dock are excluded)."""
        l, t, r, b = usable_area(cursor)
        m = self.margin
        xs = (l + m, max(l + m, r - W - m))
        ys = (t + m, max(t + m, b - H - m))
        corners = [(x, y) for x in xs for y in ys]
        if cursor is None:
            self.pos = (xs[1], ys[1])                          # bottom-right to start
        else:
            def dist2(c):                                      # distance from cursor to overlay centre
                return (c[0] + W / 2 - cursor[0]) ** 2 + (c[1] + H / 2 - cursor[1]) ** 2
            self.pos = max(corners, key=dist2)
        self.pos = (int(self.pos[0]), int(self.pos[1]))
        self.win.position = self.pos

    def update_position(self, cursor):
        """Hop to the corner farthest from the cursor when the cursor comes near the overlay."""
        import time
        if not (self.visible or self.peeking):
            return
        now = time.perf_counter()
        x, y = self.pos
        near = 60
        inside = (x - near <= cursor[0] <= x + W + near) and (y - near <= cursor[1] <= y + H + near)
        if inside and now - self.last_hop > 0.6:
            self.last_hop = now
            self._place(cursor)
        if now - getattr(self, "_raised", 0) > 1.0:  # keep it above windows that get raised later
            self._raised = now
            try:
                self.ns_window.orderFrontRegardless() if self.ns_window else None
            except Exception:
                pass

    def _float_above_everything(self):
        """macOS: float above other windows, ignore the mouse, hide from the Dock."""
        try:
            import objc
            from AppKit import NSApplication
            NSApplication.sharedApplication().setActivationPolicy_(1)  # accessory: no Dock icon
            import ctypes
            ptr = pygame.display.get_wm_info()["window"]
            if not isinstance(ptr, int):  # SDL hands the NSWindow over as a PyCapsule
                get_name = ctypes.pythonapi.PyCapsule_GetName
                get_name.restype = ctypes.c_char_p
                get_name.argtypes = [ctypes.py_object]
                get_ptr = ctypes.pythonapi.PyCapsule_GetPointer
                get_ptr.restype = ctypes.c_void_p
                get_ptr.argtypes = [ctypes.py_object, ctypes.c_char_p]
                ptr = get_ptr(ptr, get_name(ptr))
            win = objc.objc_object(c_void_p=ptr)
            win.setLevel_(25)                       # status-window level: above normal windows
            win.setIgnoresMouseEvents_(True)
            win.setCollectionBehavior_((1 << 0) | (1 << 8))  # every Space, and over full-screen apps
            win.setAlphaValue_(self.ALPHA[self.mode])
            win.setHidesOnDeactivate_(False)
            # drop the window's own square frame and shadow; round the window to the panel instead
            from AppKit import NSColor
            win.setOpaque_(False)
            win.setBackgroundColor_(NSColor.clearColor())
            win.setHasShadow_(False)
            if self.radius:
                view = win.contentView()
                view.setWantsLayer_(True)
                view.layer().setCornerRadius_(float(self.radius))
                view.layer().setMasksToBounds_(True)
            self.ns_window = win
        except Exception as exc:  # the overlay still works, it just may sit behind other windows
            print(f"(overlay could not float above other windows: {exc})")

    # -- artwork ------------------------------------------------------------ #
    def _build_static(self):
        s = SS
        big = pygame.Surface((W * s, H * s), pygame.SRCALPHA)
        big.fill((*BASE, 255))

        # rounded glass panel
        panel = _gradient((W * s, H * s), PANEL_TOP, PANEL_BOT).convert_alpha()
        mask = pygame.Surface((W * s, H * s), pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, W * s, H * s), border_radius=self.radius * s)
        panel.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        big.blit(panel, (0, 0))
        pygame.draw.rect(big, (64, 74, 108), (0, 0, W * s, H * s), width=s, border_radius=self.radius * s)
        self.panel = pygame.transform.smoothscale(big, (W, H))  # just the glass, for the menu

        # body: soft shadow, a lighter copy nudged up (the rim light), then the shaded shape
        shadow = pygame.Surface((W * s, H * s), pygame.SRCALPHA)
        _body_shape(shadow, (0, 0, 0, 110), dy=5)
        big.blit(shadow, (0, 0))
        _body_shape(big, (130, 142, 176), dy=-1)
        shaded = _gradient((W * s, H * s), BODY_TOP, BODY_BOT).convert_alpha()
        shape = pygame.Surface((W * s, H * s), pygame.SRCALPHA)
        _body_shape(shape, (255, 255, 255, 255))
        shaded.blit(shape, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        big.blit(shaded, (0, 0))

        # recessed wells that the controls sit in
        for cx, cy, r in ((88, 92, 27), (232, 152, 27), (128, 152, 30)):
            pygame.draw.circle(big, WELL, (cx * s, cy * s), r * s)
            pygame.draw.circle(big, (30, 34, 48), (cx * s, cy * s), r * s, width=s)
        for rect in ((22, 6, 82, 17), (22, 26, 82, 15), (256, 6, 82, 17), (256, 26, 82, 15)):
            pygame.draw.rect(big, WELL, tuple(v * s for v in rect), border_radius=7 * s)

        self.static = pygame.transform.smoothscale(big, (W, H))

    # -- drawing helpers ---------------------------------------------------- #
    def _text(self, s, x, y, color=TEXT, font=None, center=True):
        surf = (font or self.small).render(s, True, color)
        rect = surf.get_rect()
        if center:
            rect.center = (x, y)
        else:
            rect.topleft = (x, y)
        self.screen.blit(surf, rect)

    def _glow(self, d, cx, cy, r, color, strength=1.0):
        """A soft halo: faint rings from the outside in."""
        for i in range(7, 0, -1):
            alpha = int(26 * strength * (1 - i / 8.0) + 4)
            pygame.draw.circle(d, (*color, alpha), (cx * SS, cy * SS), int((r + i * 2.2) * SS))

    def _pill_shape(self, d, rect, on, fill):
        x, y, w, h = (v * SS for v in rect)
        pygame.draw.rect(d, AMBER if on else PART, (x, y, w, h), border_radius=h // 2 + 1)
        if not on and fill > 0.02:  # analog trigger: shows how far it is pulled
            pygame.draw.rect(d, PART_HI, (x, y, int(w * fill), h), border_radius=h // 2 + 1)
        if not on:
            pygame.draw.rect(d, PART_HI, (x, y, w, h), width=SS, border_radius=h // 2 + 1)

    def _glow_rect(self, d, rect, color):
        x, y, w, h = rect
        for i in range(3, 0, -1):          # small halo: the rows are only 3px apart
            alpha = int(40 * (1 - i / 4.0)) + 6
            pad = i
            pygame.draw.rect(d, (*color, alpha),
                             ((x - pad) * SS, (y - pad) * SS, (w + 2 * pad) * SS, (h + 2 * pad) * SS),
                             border_radius=(h // 2 + pad) * SS)

    def _label(self, name, key, rect, on):
        x, y, w, h = rect
        self._text(f"{name} {key}", x + w // 2, y + h // 2, (24, 18, 4) if on else TEXT)

    def _stacked(self, tap, hold, x, y, on, anchor="center"):
        """Two-job button label: the tap action on top, the long-hold action (orange) below."""
        for text, dy, color in ((tap, 0, TEXT if on else DIM), (hold, 11, HOLD)):
            surf = self.small.render(text, True, color)
            self.screen.blit(surf, surf.get_rect(**{anchor: (x, y + dy)}))

    def _version_tag(self):
        if self.version:
            surf = self.small.render(f"v{self.version}", True, DIM)
            self.screen.blit(surf, surf.get_rect(bottomright=(W - 10, H - 6)))

    def _tap_hold_text(self, tap, hold, x, y, on, anchor="center"):
        """A label for a button with two jobs: 'tap|hold', the long-hold part in its own colour."""
        a = self.small.render(tap, True, TEXT if on else DIM)
        bar = self.small.render("|", True, DIM)
        b = self.small.render(hold, True, HOLD)
        w = a.get_width() + bar.get_width() + b.get_width()
        left = x - w // 2 if anchor == "center" else x
        for part in (a, bar, b):
            self.screen.blit(part, part.get_rect(midleft=(left, y)))
            left += part.get_width()

    # -- main entry --------------------------------------------------------- #
    # arrow shapes for the D-pad badges (pointing up; rotated for the other directions)
    ARROW = [(0, -7), (6, 0), (2.5, 0), (2.5, 7), (-2.5, 7), (-2.5, 0), (-6, 0)]
    ARROW_ROT = {"Up": 0, "Rt": 90, "Dn": 180, "Lf": 270}

    def _arrow_points(self, name, cx, cy):
        import math
        a = math.radians(self.ARROW_ROT[name])
        ca, sa = math.cos(a), math.sin(a)
        return [((cx + px * ca - py * sa) * SS, (cy + px * sa + py * ca) * SS) for px, py in self.ARROW]

    def _draw_menu(self, menu):
        """The command-mode menu: two columns filled left to right, the pressed one lit up.
        D-pad directions are drawn as arrows instead of letters."""
        s = SS
        self.screen.blit(self.panel, (0, 0))
        d = pygame.Surface((W * s, H * s), pygame.SRCALPHA)
        top, row_h, col_w = 40, (30 if len(menu) <= 10 else 21), 172

        def cell(i):
            row, col = divmod(i, 2)
            return 10 + col * col_w, top + row * row_h

        for i, (name, _, _, on) in enumerate(menu):
            x, y = cell(i)
            if on:
                pygame.draw.rect(d, (*AMBER, 255), (x * s, y * s, (col_w - 12) * s, (row_h - 3) * s), border_radius=6 * s)
            pygame.draw.rect(d, (58, 64, 84, 255) if not on else (255, 226, 150, 255),
                             ((x + 3) * s, (y + 2) * s, 30 * s, (row_h - 7) * s), border_radius=5 * s)
            if name in self.ARROW_ROT:
                pygame.draw.polygon(d, (20, 22, 30, 255) if on else (*TEXT, 255),
                                    self._arrow_points(name, x + 18, y + 2 + (row_h - 7) / 2))
        self.screen.blit(pygame.transform.smoothscale(d, (W, H)), (0, 0))
        self._text("COMMAND MODE", 14, 10, AMBER, self.bold, center=False)
        hint = self.small.render("press one  -  tap Home to cancel", True, DIM)
        self.screen.blit(hint, hint.get_rect(topright=(W - 14, 12)))
        self._version_tag()
        for i, (name, desc, keys, on) in enumerate(menu):
            x, y = cell(i)
            cy = y + (row_h - 3) // 2
            if name not in self.ARROW_ROT:
                self._text(name, x + 18, cy, (20, 22, 30) if on else TEXT, self.bold)
            kill = desc.startswith("KILL")
            dsurf = self.small.render(desc, True, (24, 18, 4) if on else (255, 120, 120) if kill else TEXT)
            self.screen.blit(dsurf, dsurf.get_rect(midleft=(x + 40, cy)))
            surf = self.small.render(keys, True, (24, 18, 4) if on else DIM)
            self.screen.blit(surf, surf.get_rect(midright=(x + col_w - 18, cy)))
        pygame.display.flip()

    def _draw_keyboard(self, rows):
        """The on-screen keyboard: rows of (label, width in columns, highlighted), ten columns
        across. The highlighted key is amber."""
        s = SS
        self.screen.blit(self.panel, (0, 0))
        d = pygame.Surface((W * s, H * s), pygame.SRCALPHA)
        pitch, key_h, row_pitch, top, gap = 34, 30, 34, 30, 2
        x0 = (W - (10 * pitch - gap)) // 2
        keys = []
        for r, row in enumerate(rows):
            col = 0
            for label, span, selected in row:
                rect = (x0 + col * pitch, top + r * row_pitch, span * pitch - gap, key_h)
                keys.append((rect, label, selected))
                col += span
        for (x, y, w, h), _, selected in keys:
            color = AMBER if selected else (58, 64, 84)
            pygame.draw.rect(d, (*color, 255), (x * s, y * s, w * s, h * s), border_radius=6 * s)
        self.screen.blit(pygame.transform.smoothscale(d, (W, H)), (0, 0))
        for (x, y, w, h), label, selected in keys:
            self._text(label, x + w // 2, y + h // 2, (24, 18, 4) if selected else TEXT,
                       self.bold if len(label) == 1 else self.small)
        self._text("KEYBOARD", 14, 10, AMBER, self.bold, center=False)
        hint = self.small.render("D-pad move  A type  B exit  hold L shift", True, DIM)
        self.screen.blit(hint, hint.get_rect(topright=(W - 14, 12)))
        self._version_tag()
        pygame.display.flip()

    def draw(self, down, sticks, triggers, menu=None, keyboard=None):
        """down: set of pressed controller buttons; sticks: lx/ly/rx/ry in -1..1;
        triggers: axis -> 0..1; menu: rows for the command-layer menu (name, what, shortcut,
        pressed), shown in place of the controller while Home is held."""
        if not (self.visible or self.peeking):
            return
        if menu:
            self._draw_menu(menu)
            return
        if keyboard:
            self._draw_keyboard(keyboard)
            return
        if not self.visible:
            return
        s = SS
        d = pygame.Surface((W * s, H * s), pygame.SRCALPHA)   # solid shapes
        g = pygame.Surface((W * s, H * s), pygame.SRCALPHA)   # glows: drawn under every shape, so
        # one control's halo can never paint over (and black out) its neighbour
        zl = triggers.get(C.CONTROLLER_AXIS_TRIGGERLEFT, 0)
        zr = triggers.get(C.CONTROLLER_AXIS_TRIGGERRIGHT, 0)

        pills = (
            ((22, 6, 82, 17), zl > 0.4, "ZL", "tab/apps", zl),
            ((22, 26, 82, 15), C.CONTROLLER_BUTTON_LEFTSHOULDER in down, "L", "shift", 0),
            ((256, 6, 82, 17), zr > 0.4, "ZR", ALT_NAME, zr),
            ((256, 26, 82, 15), C.CONTROLLER_BUTTON_RIGHTSHOULDER in down, "R", "ctrl", 0),
        )
        # glows first, then every pill body on top: drawing on a transparent surface replaces
        # pixels, so a neighbour's glow would otherwise paint over a pill and clip it
        for rect, on, _, _, _ in pills:
            if on:
                self._glow_rect(g, rect, AMBER)
        for rect, on, _, _, fill in pills:
            self._pill_shape(d, rect, on, fill)

        # sticks: the cap follows the real stick and glows cyan once you move it
        for cx, cy, dx, dy in ((88, 92, sticks["lx"], sticks["ly"]), (232, 152, sticks["rx"], sticks["ry"])):
            active = abs(dx) > 0.15 or abs(dy) > 0.15
            kx, ky = cx + dx * 11, cy + dy * 11
            if active:
                self._glow(g, kx, ky, 11, CYAN, 1.2)
            pygame.draw.circle(d, CYAN if active else (74, 82, 108), (int(kx * s), int(ky * s)), 12 * s)

        # d-pad
        cx, cy = 128, 152
        arms = (
            (C.CONTROLLER_BUTTON_DPAD_UP, (cx - 8, cy - 26, 16, 22)),
            (C.CONTROLLER_BUTTON_DPAD_DOWN, (cx - 8, cy + 4, 16, 22)),
            (C.CONTROLLER_BUTTON_DPAD_LEFT, (cx - 26, cy - 8, 22, 16)),
            (C.CONTROLLER_BUTTON_DPAD_RIGHT, (cx + 4, cy - 8, 22, 16)),
        )
        pygame.draw.rect(d, PART, ((cx - 8) * s, (cy - 8) * s, 16 * s, 16 * s))
        for btn, (x, y, w, h) in arms:
            on = btn in down
            if on:
                self._glow(g, x + w / 2, y + h / 2, 8, AMBER, 1.0)
            pygame.draw.rect(d, AMBER if on else PART, (x * s, y * s, w * s, h * s), border_radius=4 * s)

        # face buttons, tinted like a real Switch controller; the lit one glows
        faces = (("X", 270, 66, C.CONTROLLER_BUTTON_Y in down), ("B", 270, 106, C.CONTROLLER_BUTTON_A in down),
                 ("Y", 250, 86, C.CONTROLLER_BUTTON_X in down), ("A", 290, 86, C.CONTROLLER_BUTTON_B in down))
        for letter, fx, fy, on in faces:
            if on:
                self._glow(g, fx, fy, 10, AMBER, 1.4)
            col = AMBER if on else _lerp(FACE[letter], (30, 34, 48), 0.62)
            pygame.draw.circle(d, col, (fx * s, fy * s), 10 * s)

        # - / + / capture / home
        def dot(cx, cy, on, r=7):
            if on:
                self._glow(g, cx, cy, r, AMBER, 1.2)
            pygame.draw.circle(d, AMBER if on else PART, (cx * s, cy * s), r * s)
            if not on:
                pygame.draw.circle(d, PART_HI, (cx * s, cy * s), r * s, width=s)

        dot(158, 68, C.CONTROLLER_BUTTON_BACK in down)
        dot(202, 68, C.CONTROLLER_BUTTON_START in down)
        shot_on = 15 in down
        if shot_on:
            self._glow_rect(g, (158, 108, 12, 12), AMBER)
        pygame.draw.rect(d, AMBER if shot_on else PART, (158 * s, 108 * s, 12 * s, 12 * s), border_radius=3 * s)
        dot(204, 114, C.CONTROLLER_BUTTON_GUIDE in down)

        self.screen.blit(self.static, (0, 0))
        self.screen.blit(pygame.transform.smoothscale(g, (W, H)), (0, 0))
        self.screen.blit(pygame.transform.smoothscale(d, (W, H)), (0, 0))

        # labels last, at 1x so the text stays crisp
        for rect, on, name, key, _ in pills:
            self._label(name, key, rect, on)
        self._text("mouse", 88, 126, DIM)
        self._text("click: keys", 88, 137, TEXT if C.CONTROLLER_BUTTON_LEFTSTICK in down else DIM)
        self._text("scroll", 232, 184, DIM)
        self._text("click = spotlight", 232, 195, TEXT if C.CONTROLLER_BUTTON_RIGHTSTICK in down else DIM)
        self._text("arrows", 128, 188, DIM)
        self._stacked("bksp", "esc", 270, 118, C.CONTROLLER_BUTTON_A in down)
        # buttons with two jobs: the tap label on top, the long-hold one (orange) stacked below
        self._stacked("copy", "cut", 283, 61, C.CONTROLLER_BUTTON_Y in down, anchor="midleft")
        self._stacked("space", "emoji", 240, 103, C.CONTROLLER_BUTTON_X in down, anchor="center")
        self._text("click", 316, 86, TEXT if C.CONTROLLER_BUTTON_B in down else DIM)
        for letter, fx, fy, _ in faces:
            self._text(letter, fx, fy, (20, 22, 30), self.bold)
        self._text("voice", 158, 83, TEXT if C.CONTROLLER_BUTTON_BACK in down else DIM)
        self._text("enter", 202, 83, TEXT if C.CONTROLLER_BUTTON_START in down else DIM)
        self._stacked("paste", "shot", 164, 127, 15 in down)
        self._stacked("view", "cmd", 204, 127, C.CONTROLLER_BUTTON_GUIDE in down)
        self._text("orange = long hold", W // 2, H - 10, HOLD)
        self._version_tag()

        pygame.display.flip()
