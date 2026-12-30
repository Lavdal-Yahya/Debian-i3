#!/usr/bin/env bash
# A separate X server, i3 socket, home and session bus are required for this test.
set -euo pipefail
binary=$(realpath "$1")
cd "$(dirname "$0")/.."
fixture=$(mktemp -d)
trap 'rm -rf -- "$fixture"' EXIT
export ORIGINAL_DISPLAY="$(printenv DISPLAY || true)"
export ORIGINAL_BUS="$(printenv DBUS_SESSION_BUS_ADDRESS || true)"
unset I3SOCK SWAYSOCK DBUS_SESSION_BUS_ADDRESS SESSION_MANAGER XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME GTK_THEME XDG_CONFIG_DIRS
export HOME="$fixture/test home" XDG_RUNTIME_DIR="$fixture/runtime"
mkdir -m 700 "$XDG_RUNTIME_DIR"
mkdir -p "$HOME"/{.config/{i3,i3status,gtk-3.0,gtk-4.0},.local/bin}
cp scripts/dmenu scripts/keybindings "$HOME/.local/bin/"
cp configs/i3status/config "$HOME/.config/i3status/"
export GDK_BACKEND=x11 GTK_A11Y=none NO_AT_BRIDGE=1
xvfb-run -a -s '-screen 0 800x600x24 -nolisten tcp -noreset' \
    dbus-run-session -- python3 -IB tests/theme_session.py "$binary"
