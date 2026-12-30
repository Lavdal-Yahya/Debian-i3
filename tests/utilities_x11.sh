#!/usr/bin/env bash
# Run capture, clipboard and screen saver operations only in a private X session.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export ORIGINAL_DISPLAY="${DISPLAY-}" HOME="$work/test % home" XDG_RUNTIME_DIR="$work/runtime"
unset I3SOCK DBUS_SESSION_BUS_ADDRESS XDG_CONFIG_HOME XDG_CACHE_HOME ENV BASH_ENV
mkdir -m 700 "$HOME" "$XDG_RUNTIME_DIR" "$work/bin"
printf '#!/bin/sh\nexit 0\n' > "$work/bin/pkill"
chmod 700 "$work/bin/pkill"
export PATH="$work/bin:$PATH"
xvfb-run -a -s '-screen 0 800x600x24 -noreset -nolisten tcp' \
    timeout -k 2 20 bash -eu <<'X11'
[[ "$DISPLAY" != "$ORIGINAL_DISPLAY" && "$XAUTHORITY" = */Xauthority ]]
[[ $(command -v pkill) == "$(dirname "$HOME")/bin/pkill" ]]
export LC_ALL=C
scripts/awake-toggle on
[[ -f "$HOME/.cache/i3-awake/enabled" ]]
xset q | grep -Eq 'timeout: +0 +cycle:'
scripts/awake-toggle off
[[ ! -e "$HOME/.cache/i3-awake/enabled" ]]
xset q | grep -Eq 'timeout: +600 +cycle:'
echo 'PASS virtual screen saver on/off without DPMS'
# xclip owns the selection in a child process until the next owner takes over.
dir="$HOME/Pictures/Screenshots"
scripts/screenshot-copy full
xclip -o -selection clipboard -target image/png > "$HOME/full"
cmp "$HOME/full" "$dir"/*.png
scripts/screenshot-copy area &
capture=$!
sleep .4
xdotool mousemove 40 40 mousedown 1 sleep .1 mousemove 160 120 sleep .1 mouseup 1
wait "$capture"
xclip -o -selection clipboard -target image/png > "$HOME/area"
python3 -IB - <<'PY'
from pathlib import Path
import struct
home = Path.home()
full, area = [(home / name).read_bytes() for name in ("full", "area")]
assert struct.unpack(">II", full[16:24]) == (800, 600)
assert struct.unpack(">II", area[16:24]) == (120, 80)
assert {p.read_bytes() for p in (home / "Pictures/Screenshots").iterdir()} == {full, area}
PY
scripts/color-picker-copy &
picker=$!
sleep .4
xdotool mousemove 50 50 click 1
wait "$picker"
[[ $(xclip -o -selection clipboard) =~ ^#[[:xdigit:]]{6}$ ]]
echo 'PASS virtual full/area captures, PNG clipboard round trip and color selection'
X11
