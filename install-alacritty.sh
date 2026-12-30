#!/usr/bin/env bash
# Optional user trial from the reviewed Debian 13 amd64 archive.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")" && pwd)
source "$ROOT/lib/safety.sh"
(( EUID != 0 )) || die 'Run as the desktop user'
[[ $# == 2 && ( $1 == --dry-run || $1 == --apply ) ]] ||
    die 'Usage: ./install-alacritty.sh --dry-run|--apply /path/to/alacritty_0.15.1-3_amd64.deb'
DRY_RUN=true
if [[ $1 == --apply ]]; then DRY_RUN=false; fi
[[ $(dpkg --print-architecture) == amd64 ]] || die 'Only the Debian amd64 trial is supported'
[[ ${XDG_CONFIG_HOME:-$HOME/.config} == "$HOME/.config" &&
   ${XDG_DATA_HOME:-$HOME/.local/share} == "$HOME/.local/share" ]] ||
    die 'This trial expects the default XDG directories'
infocmp alacritty >/dev/null || die 'Missing alacritty terminfo (ncurses-term)'
[[ $(fc-match -f '%{family}' 'Terminess Nerd Font Mono') == 'Terminess Nerd Font Mono' ]] ||
    die 'Missing Terminess Nerd Font Mono'
BACKUP_BASE="$HOME/.local/share/magicbook-backups"
BACKUP_DIR=""
tmp=$(mktemp -d)
trap 'rc=$?; rm -rf -- "$tmp"; recovery_notice "$rc"' EXIT
cp -- "$2" "$tmp/trial.deb"
expected=0566e9c94869c0adae79bb8968087f157ef6bd4166bb48be85cfbd4f2f1d5623
[[ $(sha256sum "$tmp/trial.deb") == "$expected "* ]] || die 'Unexpected Debian archive checksum'
dpkg-deb -x "$tmp/trial.deb" "$tmp/extracted"
usr="$tmp/extracted/usr"
"$usr/bin/alacritty" --version
binary="$HOME/.local/bin/alacritty"
entry="$tmp/local.magicbook.Alacritty.desktop"
python3 -IB - "$binary" >"$entry" <<'PY'
import sys
path = sys.argv[1]
if any(ord(c) < 32 for c in path):
    raise SystemExit("Invalid launcher path")
quoted = ''.join(('\\' if c in '"$\\\x60' else '') + c for c in path)
print("[Desktop Entry]")
print("Type=Application")
print("Name=Alacritty (trial)")
print("Comment=Open the MagicBook terminal trial")
print('Exec="' + quoted.replace('\\', '\\\\').replace('%', '%%') + '"')
print("Icon=local.magicbook.Alacritty")
print("Terminal=false")
print("StartupWMClass=Alacritty")
print("Categories=System;TerminalEmulator;")
PY
desktop-file-validate "$entry"
sources=("$usr/bin/alacritty" "$ROOT/configs/alacritty/alacritty.toml" "$usr/share/doc/alacritty/copyright"
    "$usr/share/icons/hicolor/scalable/apps/Alacritty.svg" "$entry")
destinations=("$binary" "$HOME/.config/alacritty/alacritty.toml" "$HOME/.local/share/doc/magicbook-alacritty/copyright"
    "$HOME/.local/share/icons/hicolor/scalable/apps/local.magicbook.Alacritty.svg"
    "$HOME/.local/share/applications/local.magicbook.Alacritty.desktop")
modes=(755 644 644 644 644)
for i in "${!sources[@]}"; do
    require_file "${sources[i]}"
    dest=${destinations[i]}
    regular_destination "$dest"
    if [[ -e "$dest" ]] && ! cmp -s "${sources[i]}" "$dest"; then
        die "Refusing to replace an existing file: $dest"
    fi
done
for i in "${!sources[@]}"; do
    copy_safe "${sources[i]}" "${destinations[i]}" "${modes[i]}"
done
[[ -z $BACKUP_DIR ]] || printf 'File recovery directory: %s\n' "$BACKUP_DIR"
