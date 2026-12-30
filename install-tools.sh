#!/usr/bin/env bash
# Install reviewed release artifacts as the current user. Never change i3 here.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$ROOT/lib/safety.sh"
(( EUID != 0 )) || die 'Run as a normal desktop user'
[[ $# == 1 ]] || die 'Usage: ./install-tools.sh --dry-run | --apply'
case $1 in
    --dry-run) DRY_RUN=true ;;
    --apply) DRY_RUN=false ;;
    *) die 'Usage: ./install-tools.sh --dry-run | --apply' ;;
esac
release="${CARGO_TARGET_DIR:-$ROOT/rust/target}/release"
BACKUP_BASE="$HOME/.local/share/magicbook-backups"
BACKUP_DIR=""
safe_path "$BACKUP_BASE"
sources=("$release/i3-battery-icons" "$release/magicbook" "$ROOT/scripts/battery-filter")
destinations=("$HOME/.local/libexec/magicbook/i3-battery-icons"
    "$HOME/.local/bin/magicbook" "$HOME/.local/bin/battery-filter")
[[ ! -e "$HOME/.local/state/magicbook/crt.json" && ! -e "$HOME/.cache/crt-session/enabled" ]] ||
    die 'Restore the normal profile with the old controller before upgrading'
for i in "${!sources[@]}"; do
    require_file "${sources[i]}"
    [[ -x "${sources[i]}" ]] || die "Missing executable bit: ${sources[i]}"
    regular_destination "${destinations[i]}"
done
trap 'recovery_notice "$?"' EXIT
for i in "${!sources[@]}"; do
    copy_safe "${sources[i]}" "${destinations[i]}" 755
done
[[ -z "$BACKUP_DIR" ]] || printf 'File recovery directory: %s\n' "$BACKUP_DIR"
