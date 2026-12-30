#!/usr/bin/env bash
# Only synthetic files, with a private X server, home and session bus.
set -euo pipefail
case "$1" in thunar) binary=/usr/bin/thunar ;; *) binary=$(realpath "$1") ;; esac
test -x "$binary"
cd "$(dirname "$0")/.."
work=$(mktemp -d)
cleanup() {
    # Allow D-Bus helpers to release their private GVfs mount first.
    for _ in {1..50}; do
        if ! mountpoint -q "$work/run/gvfs"; then
            rm -rf --one-file-system -- "$work" && return
        fi
        sleep .1
    done
    echo "Test session still busy at $work" >&2
    return 1
}
trap cleanup EXIT
export ORIGINAL_DISPLAY="$(printenv DISPLAY || true)" ORIGINAL_BUS="$(printenv DBUS_SESSION_BUS_ADDRESS || true)"
unset I3SOCK DBUS_SESSION_BUS_ADDRESS SESSION_MANAGER XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME GTK_THEME XDG_CONFIG_DIRS
export HOME="$work/test home" XDG_RUNTIME_DIR="$work/run"
mkdir -m 700 "$HOME" "$XDG_RUNTIME_DIR"
export GDK_BACKEND=x11 GTK_A11Y=none NO_AT_BRIDGE=1 GIO_USE_VFS=local GVFS_DISABLE_FUSE=1
if [[ $2 == remote ]]; then
    unset GIO_USE_VFS
    export no_proxy=127.0.0.1 NO_PROXY=127.0.0.1
fi
unset GSK_RENDERER GDK_DISABLE
export GSETTINGS_BACKEND=memory MAGICBOOK_FILES_METRICS=1
xvfb-run -a -s '-screen 0 1280x800x24 -nolisten tcp -noreset' \
    dbus-run-session -- python3 -IB tests/files_session.py "$binary" "$2"
