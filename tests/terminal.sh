#!/usr/bin/env bash
# Use only a private X server, i3 instance, clipboard, home and session bus.
set -euo pipefail
candidate=$(realpath "${1:-$HOME/.local/bin/alacritty}")
[[ -x "$candidate" ]] || exit 1
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
fontdir=$(dirname "$(fc-match -f '%{file}' 'Terminess Nerd Font Mono')")
export ORIGINAL_DISPLAY="${DISPLAY-}" ORIGINAL_BUS="${DBUS_SESSION_BUS_ADDRESS-}"
unset I3SOCK SWAYSOCK XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME
unset DBUS_SESSION_BUS_ADDRESS SESSION_MANAGER GTK_THEME WAYLAND_DISPLAY XDG_CONFIG_DIRS
export HOME="$work/home" XDG_RUNTIME_DIR="$work/runtime"
mkdir -m 700 "$XDG_RUNTIME_DIR"
mkdir -p "$HOME"/{.config/alacritty,.local/share/fonts}
cp "$fontdir"/TerminessNerdFontMono*.ttf "$HOME/.local/share/fonts/"
cp configs/alacritty/alacritty.toml "$HOME/.config/alacritty/"
export GDK_BACKEND=x11 GTK_A11Y=none NO_AT_BRIDGE=1 GIO_USE_VFS=local LIBGL_ALWAYS_SOFTWARE=1
export SHELL=/usr/bin/zsh TMPDIR="$work"
xvfb-run -a -s '-screen 0 1280x800x24 -dpi 96 +extension GLX -nolisten tcp -noreset' \
    dbus-run-session -- python3 -IB tests/terminal_session.py "$candidate" "${2:-bench}"
