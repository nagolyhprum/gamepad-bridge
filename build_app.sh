#!/bin/zsh
# Builds a SELF-CONTAINED "Gamepad Bridge.app" in ~/Applications.
#
# Everything the app needs (the program, its overlay and the mapping page, plus the
# pygame / pynput / pyobjc libraries) is copied INSIDE the app, and hot-reload is turned
# off. The built app never reads this project folder, so macOS has no reason to ask for
# Desktop access. After changing the code, re-run this script to update the app.
set -e

PROJECT="${0:A:h}"
APP_NAME="Gamepad Bridge"
APP="$HOME/Applications/$APP_NAME.app"
VENV_PY="$PROJECT/.venv/bin/python"
SITE=("$PROJECT"/.venv/lib/python3.*/site-packages)

[[ -x "$VENV_PY" ]] || { echo "Can't find $VENV_PY - create the venv first."; exit 1; }
# The real interpreter (outside the project) that the venv points at.
REAL_PY="${VENV_PY:A}"
[[ -x "$REAL_PY" ]] || { echo "Can't resolve the Python interpreter."; exit 1; }

pkill -f "$APP/Contents/MacOS" 2>/dev/null || true
pkill -f "$APP/Contents/Resources" 2>/dev/null || true

# Fresh Resources each build (the executable and Info.plist are rewritten in place,
# so the bundle keeps its identity).
mkdir -p "$APP/Contents/MacOS"
rm -rf "$APP/Contents/Resources"
mkdir -p "$APP/Contents/Resources"
cp "$PROJECT/gamepad_to_keyboard.py" "$PROJECT/overlay.py" "$PROJECT/mapping.html" "$APP/Contents/Resources/"
[[ -f "$PROJECT/icon.icns" ]] || "$VENV_PY" "$PROJECT/make_icon.py"   # draws the app icon if it is missing
cp "$PROJECT/icon.icns" "$APP/Contents/Resources/"
mkdir -p "$APP/Contents/Resources/lib"
# Only the libraries the program uses (skip pip / setuptools).
for pkg in pygame pynput six.py objc AppKit ApplicationServices Cocoa CoreFoundation CoreText \
           Foundation HIServices PrintCore PyObjCTools Quartz; do
  [[ -e "$SITE[1]/$pkg" ]] && cp -R "$SITE[1]/$pkg" "$APP/Contents/Resources/lib/"
done
find "$APP/Contents/Resources" -name "__pycache__" -type d -prune -exec rm -rf {} +

cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>$APP_NAME</string>
  <key>CFBundleDisplayName</key><string>$APP_NAME</string>
  <key>CFBundleIdentifier</key><string>local.gamepad-bridge</string>
  <key>CFBundleExecutable</key><string>gamepad-bridge</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSInputMonitoringUsageDescription</key><string>Reads your game pad and turns it into keyboard and mouse input.</string>
</dict></plist>
EOF

# Tiny launcher: runs the bundled copy of the program (no hot reload) as a child and waits,
# so THIS app stays the "responsible" process that macOS checks for permissions.
cat > "$PROJECT/.launcher.c" <<EOF
#include <mach-o/dyld.h>
#include <limits.h>
#include <libgen.h>
#include <stdio.h>
#include <stdlib.h>
#include <spawn.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
static pid_t child;
static void fwd(int s) { if (child > 0) kill(child, s); }
int main(void) {
    char exe[PATH_MAX]; uint32_t n = sizeof exe;
    if (_NSGetExecutablePath(exe, &n) != 0) return 1;
    char real[PATH_MAX]; if (!realpath(exe, real)) return 1;
    char *macos = dirname(real);                     /* .../Contents/MacOS */
    char res[PATH_MAX], lib[PATH_MAX], script[PATH_MAX];
    snprintf(res, sizeof res, "%s/../Resources", macos);
    snprintf(lib, sizeof lib, "%s/lib", res);
    snprintf(script, sizeof script, "%s/gamepad_to_keyboard.py", res);
    setenv("PYTHONPATH", lib, 1);
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);
    chdir("/");
    char *argv[] = {"$REAL_PY", "-u", script, "--no-reload", NULL};
    signal(SIGTERM, fwd); signal(SIGINT, fwd);
    if (posix_spawn(&child, argv[0], NULL, NULL, argv, environ) != 0) return 1;
    int st; waitpid(child, &st, 0);
    return WIFEXITED(st) ? WEXITSTATUS(st) : 1;
}
EOF
clang -O2 -o "$APP/Contents/MacOS/gamepad-bridge" "$PROJECT/.launcher.c"
rm "$PROJECT/.launcher.c"

# Ad-hoc sign so the app has a stable identity for the permission lists.
codesign --force --deep --sign - "$APP"

echo "Installed: $APP"
open -R "$APP"
