#!/usr/bin/env bash
# Repository-only checks: no desktop commands, services, or configuration execution.
set -uo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
TOOL_ROOT="$ROOT"
source "$TOOL_ROOT/lib/safety.sh"
HOST=false
while (($#)); do
    case "$1" in
        --root) [[ $# -ge 2 ]] || die 'Missing --root value'; ROOT="$2"; shift 2 ;;
        --host) HOST=true; shift ;;
        -h|--help) echo 'Usage: verify.sh [--root CONFIG_SNAPSHOT] [--host]'; exit 0 ;;
        *) die "Unknown option: $1" ;;
    esac
done
safe_path "$ROOT"
errors=0
pass() { printf '[PASS] %s\n' "$*"; }
fail() { printf '[FAIL] %s\n' "$*" >&2; errors=$((errors + 1)); }

for file in configs/i3/config configs/i3status/config configs/picom/picom.conf \
    configs/zsh/zshrc configs/xorg/90-magicbook-touchpad.conf configs/zram/zramswap \
    scripts/awake-toggle scripts/monitor-setup; do
    if (require_file "$ROOT/$file"); then pass "$file exists"; else fail "$file missing or unsafe"; fi
done
for file in configs/zsh/zprofile configs/zsh/zshenv configs/starship/starship.toml; do
    if [[ -e "$ROOT/$file" || -L "$ROOT/$file" ]]; then
        if (require_file "$ROOT/$file"); then pass "$file safe"; else fail "$file unsafe"; fi
    fi
done
for file in "$TOOL_ROOT/"*.sh "$TOOL_ROOT/lib/"*.sh "$TOOL_ROOT/tests/"*.sh; do
    [[ -f "$file" ]] || continue
    file=${file#"$TOOL_ROOT/"}
    if bash -n "$TOOL_ROOT/$file"; then pass "$file syntax"; else fail "$file syntax"; fi
done
if sh -n "$ROOT/scripts/awake-toggle"; then pass 'Keep-awake syntax'; else fail 'Keep-awake syntax'; fi
if bash -n "$ROOT/scripts/monitor-setup"; then pass 'Monitor syntax'; else fail 'Monitor syntax'; fi
if command -v zsh >/dev/null 2>&1; then
    for file in configs/zsh/zshrc configs/zsh/zprofile configs/zsh/zshenv; do
        [[ -f "$ROOT/$file" ]] || continue
        if zsh -f -n "$ROOT/$file"; then pass "$file syntax"; else fail "$file syntax"; fi
    done
else
    fail 'zsh required for syntax validation (nothing installed automatically)'
fi
if command -v i3 >/dev/null 2>&1; then
    if i3 -C -c "$ROOT/configs/i3/config"; then pass 'Repository i3 configuration'; else fail 'Repository i3 configuration'; fi
else
    fail 'i3 required for configuration validation (nothing installed automatically)'
fi
# Ignore comments when checking required integration.
for token in awake-toggle monitor-setup 'i3status -c'; do
    if sed '/^[[:space:]]*#/d' "$ROOT/configs/i3/config" | grep -F -- "$token" >/dev/null; then
        pass "$token referenced"
    else fail "$token missing"; fi
done
if sed 's/__HOME__//g' "$ROOT/configs/i3status/config" | grep -E '__[A-Z_]+__' >/dev/null; then
    fail 'Unknown i3status placeholder'
fi
if [[ -f "$ROOT/configs/starship/starship.toml" ]]; then
    if /usr/bin/python3 -B -c 'import sys,tomllib; tomllib.load(open(sys.argv[1],"rb"))' "$ROOT/configs/starship/starship.toml"; then
        pass 'Starship TOML syntax'
    else fail 'Starship TOML syntax'; fi
fi
if grep -F '__HOME__/.cache/i3-awake/enabled' "$ROOT/configs/i3status/config" >/dev/null; then
    pass 'Portable keep-awake path'
else fail 'Portable keep-awake path missing'; fi
for setting in ALGO=lz4 PERCENT=50 PRIORITY=100; do
    if grep -Fx "$setting" "$ROOT/configs/zram/zramswap" >/dev/null; then pass "$setting"; else fail "$setting missing"; fi
done
if /usr/bin/python3 -B "$TOOL_ROOT/lib/scan.py" "$ROOT"; then pass 'Secret/path scan'; else fail 'Secret/path scan'; fi
for file in "$TOOL_ROOT/lib/"*.py "$TOOL_ROOT/tests/"*.py; do
    [[ -f "$file" ]] || continue
    if /usr/bin/python3 -B -c 'import ast,sys; ast.parse(open(sys.argv[1]).read(), filename=sys.argv[1])' "$file"; then
        pass "${file#"$TOOL_ROOT/"} Python syntax"
    else fail "$file Python syntax"; fi
done
if [[ "$HOST" == true ]]; then
    echo '=== Optional read-only host checks ==='
    for app in i3 i3status picom zsh starship fzf zoxide pactl xrandr nvim; do
        if command -v "$app" >/dev/null 2>&1; then pass "$app available"; else echo "[WARN] $app missing"; fi
    done
    for unit in docker.service docker.socket containerd.service; do
        state=$(systemctl is-enabled "$unit" 2>/dev/null || true)
        case "$state" in
            disabled|masked|not-found) pass "$unit disabled at boot" ;;
            enabled|enabled-runtime) fail "$unit enabled" ;;
            *) echo "[WARN] $unit state: ${state:-unknown}" ;;
        esac
    done
    if [[ "$(dpkg-query -W -f='${db:Status-Status}' fonts-font-awesome 2>/dev/null || true)" == installed ]]; then
        pass 'Debian FontAwesome package installed'
    else echo '[WARN] fonts-font-awesome missing'; fi
fi
echo '[UNTESTED] Live audio, display, suspend lock, network, power, and swap behavior require a disposable VM/hardware test.'
printf 'Failures: %s\n' "$errors"
((errors == 0))
