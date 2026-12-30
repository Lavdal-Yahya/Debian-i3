#!/usr/bin/env bash
# Optional user-only navigator. Never register it as a directory handler.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")" && pwd)
source "$ROOT/lib/safety.sh"
(( EUID != 0 )) || die 'Run as the desktop user'
[[ $# == 1 && ( $1 == --apply || $1 == --dry-run ) ]] || die 'Usage: ./install-files.sh --dry-run | --apply'
DRY_RUN=true
if [[ $1 == --apply ]]; then DRY_RUN=false; fi
release="${CARGO_TARGET_DIR:-$ROOT/rust/files/target}/release/magicbook-files"
binary="$HOME/.local/bin/magicbook-files"
launcher="$HOME/.local/share/applications/local.magicbook.Files.desktop"
BACKUP_BASE="$HOME/.local/share/magicbook-backups"
BACKUP_DIR=""
safe_path "$BACKUP_BASE"
require_file "$release"
[[ -x "$release" ]] || die 'Release binary must be executable'
regular_destination "$binary"
regular_destination "$launcher"
# X sessions can lack ~/.local/bin in PATH. Quote the absolute path as a
# Desktop Entry Exec token, then escape the key-file backslashes.
entry=$(python3 -IB - "$binary" <<'PY'
import sys
path = sys.argv[1]
if any(ord(c) < 32 for c in path):
    raise SystemExit("Invalid desktop launcher path")
quoted = ''.join(('\\' if c in '"$\\\x60' else '') + c for c in path)
print("[Desktop Entry]")
print("Type=Application")
print("Name=MagicBook Files")
print("Comment=Manage local files, undo changes and browse network folders")
print('Exec="' + quoted.replace('\\', '\\\\').replace('%', '%%') + '"')
print("Icon=folder")
print("Terminal=false")
print("Categories=Utility;FileTools;")
print("StartupNotify=true")
PY
)
if [[ $DRY_RUN == true ]]; then
    copy_safe "$release" "$binary" 755
    if cmp -s <(printf '%s\n' "$entry") "$launcher"; then
        printf 'UNCHANGED: %s\n' "$launcher"
    else
        printf 'WOULD INSTALL: %s\n' "$launcher"
    fi
    exit 0
fi
tmp=$(mktemp -d)
trap 'result=$?; rm -rf -- "$tmp"; recovery_notice "$result"' EXIT
desktop="$tmp/local.magicbook.Files.desktop"
printf '%s\n' "$entry" > "$desktop"
desktop-file-validate "$desktop"
copy_safe "$release" "$binary" 755
copy_safe "$desktop" "$launcher" 644
[[ -z $BACKUP_DIR ]] || printf 'File recovery directory: %s\n' "$BACKUP_DIR"
