#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$ROOT/lib/safety.sh"
umask 077

usage() {
    echo 'Usage: backup.sh [--home DIR] [--system-root DIR]'
    echo '       backup.sh --promote SNAPSHOT'
    echo 'Capture validates a private temporary snapshot; promotion is a separate action.'
}
CAPTURE_HOME="$HOME"
SYSTEM_ROOT=""
PROMOTE=""
CAPTURE_OPTIONS=false
while (($#)); do
    case "$1" in
        --home|--system-root|--promote)
            (($# >= 2)) || die "Missing value for $1"
            case "$1" in
                --home) CAPTURE_HOME="$2"; CAPTURE_OPTIONS=true ;;
                --system-root) SYSTEM_ROOT="${2%/}"; CAPTURE_OPTIONS=true ;;
                --promote) PROMOTE="$2" ;;
            esac
            shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) die "Unknown option: $1" ;;
    esac
done

files=(configs/i3/config configs/i3status/config configs/picom/picom.conf
    configs/zsh/zshrc configs/xorg/90-magicbook-touchpad.conf configs/zram/zramswap
    scripts/awake-toggle scripts/monitor-setup)
optional=(configs/starship/starship.toml configs/zsh/zprofile configs/zsh/zshenv)
show_changes() {
    local file status
    for file in "${files[@]}" "${optional[@]}"; do
        [[ -f "$SNAPSHOT/$file" ]] || continue
        if [[ -f "$ROOT/$file" ]]; then
            if diff -u -- "$ROOT/$file" "$SNAPSHOT/$file"; then :
            else
                status=$?
                [[ "$status" == 1 ]] || die "Cannot compare $file"
            fi
        else
            diff -u -- /dev/null "$SNAPSHOT/$file" || [[ $? == 1 ]]
        fi
    done
}

if [[ -n "$PROMOTE" ]]; then
    [[ "$CAPTURE_OPTIONS" == false ]] || die 'Do not combine promotion with capture options'
    safe_path "$PROMOTE"
    SNAPSHOT="$(cd -- "$PROMOTE" && pwd -P)"
    safe_path "$PROMOTE"
    [[ -O "$SNAPSHOT" && "$(stat -c %a "$SNAPSHOT")" == 700 ]] || die 'Snapshot must be owned by you with mode 700'
    # Validate with the repository verifier, never execute scripts from a snapshot.
    bash "$ROOT/verify.sh" --root "$SNAPSHOT"
    for file in "${files[@]}" "${optional[@]}"; do
        [[ -e "$SNAPSHOT/$file" || -L "$SNAPSHOT/$file" ]] || continue
        require_file "$SNAPSHOT/$file"
        safe_path "$ROOT/$file"
        [[ ! -e "$ROOT/$file" || -f "$ROOT/$file" ]] || die "Not a regular destination: $file"
    done
    show_changes
    DRY_RUN=false
    BACKUP_DIR=""
    BACKUP_BASE="$ROOT/local-backups"
    trap 'recovery_notice "$?"' EXIT
    for file in "${files[@]}" "${optional[@]}"; do
        [[ -f "$SNAPSHOT/$file" ]] || continue
        mode=644
        [[ "$file" == scripts/* ]] && mode=755
        copy_safe "$SNAPSHOT/$file" "$ROOT/$file" "$mode"
    done
    printf 'Promotion complete. Recovery directory: %s\n' "$BACKUP_DIR"
    exit 0
fi

safe_path "$CAPTURE_HOME"
[[ -z "$SYSTEM_ROOT" ]] || safe_path "$SYSTEM_ROOT"
SNAPSHOT=$(mktemp -d "${TMPDIR:-/tmp}/magicbook-snapshot-XXXXXXXX")
complete=false
trap 'if [[ "$complete" != true ]]; then rm -rf -- "$SNAPSHOT"; fi' EXIT
# Seed a complete candidate, retaining files absent from the live setup.
for file in "${files[@]}" "${optional[@]}"; do
    [[ -e "$ROOT/$file" || -L "$ROOT/$file" ]] || continue
    require_file "$ROOT/$file"
    mkdir -p -- "$SNAPSHOT/$(dirname "$file")"
    cp -p -- "$ROOT/$file" "$SNAPSHOT/$file"
done
capture() {
    local source="$1" destination="$2"
    if [[ ! -e "$source" && ! -L "$source" ]]; then
        printf '[SKIP] Missing: %s (repository version retained)\n' "$source"
        return 0
    fi
    require_file "$source"
    mkdir -p -- "$SNAPSHOT/$(dirname "$destination")"
    cp -p -- "$source" "$SNAPSHOT/$destination"
}
capture "$CAPTURE_HOME/.config/i3/config" configs/i3/config
capture "$CAPTURE_HOME/.config/picom/picom.conf" configs/picom/picom.conf
capture "$CAPTURE_HOME/.zshrc" configs/zsh/zshrc
capture "$CAPTURE_HOME/.config/starship.toml" configs/starship/starship.toml
capture "$CAPTURE_HOME/.zprofile" configs/zsh/zprofile
capture "$CAPTURE_HOME/.zshenv" configs/zsh/zshenv
capture "$CAPTURE_HOME/.local/bin/awake-toggle" scripts/awake-toggle
capture "$CAPTURE_HOME/.local/bin/monitor-setup" scripts/monitor-setup
capture "$SYSTEM_ROOT/etc/X11/xorg.conf.d/90-magicbook-touchpad.conf" configs/xorg/90-magicbook-touchpad.conf
capture "$SYSTEM_ROOT/etc/default/zramswap" configs/zram/zramswap
STATUS="$CAPTURE_HOME/.config/i3status/config"
if [[ -e "$STATUS" || -L "$STATUS" ]]; then
    require_file "$STATUS"
    render_status "$CAPTURE_HOME" "$CAPTURE_HOME/.cache/i3-awake/enabled" '__HOME__/.cache/i3-awake/enabled' \
        < "$STATUS" > "$SNAPSHOT/configs/i3status/config"
fi
bash "$ROOT/verify.sh" --root "$SNAPSHOT"
show_changes
complete=true
printf '\nValidated private snapshot: %s\nReview it, then explicitly promote with:\n' "$SNAPSHOT"
printf '  %q --promote %q\n' "$ROOT/backup.sh" "$SNAPSHOT"
echo 'Repository and live configuration were not modified. Remove the snapshot when finished.'
