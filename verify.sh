#!/usr/bin/env bash
set -uo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
errors=0
warnings=0

pass() { printf '[PASS] %s\n' "$1"; }
fail() { printf '[FAIL] %s\n' "$1"; errors=$((errors + 1)); }
warn() { printf '[WARN] %s\n' "$1"; warnings=$((warnings + 1)); }

check_file() {
    if [[ -f "$ROOT/$1" ]]; then
        pass "$1 exists"
    else
        fail "$1 missing"
    fi
}

echo "=== Repository files ==="

for file in \
    install.sh \
    configs/i3/config \
    configs/i3status/config \
    configs/picom/picom.conf \
    configs/zsh/zshrc \
    configs/xorg/90-magicbook-touchpad.conf \
    configs/zram/zramswap \
    scripts/awake-toggle \
    scripts/monitor-setup
do
    check_file "$file"
done

echo
echo "=== Script syntax ==="

if bash -n "$ROOT/install.sh"; then
    pass "Installer syntax"
else
    fail "Installer syntax"
fi

if sh -n "$ROOT/scripts/awake-toggle"; then
    pass "Keep-awake script syntax"
else
    fail "Keep-awake script syntax"
fi

if bash -n "$ROOT/scripts/monitor-setup"; then
    pass "Monitor script syntax"
else
    fail "Monitor script syntax"
fi

echo
echo "=== Configuration integration ==="

if grep -Fq 'awake-toggle' "$ROOT/configs/i3/config"; then
    pass "Keep-awake shortcut referenced"
else
    fail "Keep-awake shortcut missing"
fi

if grep -Fq 'i3status -c' "$ROOT/configs/i3/config"; then
    pass "Custom i3status configuration referenced"
else
    fail "Custom i3status configuration not referenced"
fi

if grep -Fq '__HOME__/.cache/i3-awake/enabled' \
    "$ROOT/configs/i3status/config"; then
    pass "Portable keep-awake indicator path"
else
    fail "Portable keep-awake indicator path missing"
fi

if grep -Fq 'monitor-setup' "$ROOT/configs/i3/config"; then
    pass "Monitor script referenced"
else
    fail "Monitor script not referenced"
fi

echo

if [[ -f "$ROOT/configs/zram/zramswap" ]] &&
   grep -Eq '^ALGO=lz4$' "$ROOT/configs/zram/zramswap" &&
   grep -Eq '^PERCENT=50$' "$ROOT/configs/zram/zramswap" &&
   grep -Eq '^PRIORITY=100$' "$ROOT/configs/zram/zramswap"; then
    pass "zram settings preserved"
else
    fail "zram configuration missing or unexpected"
fi

echo "=== Installed applications ==="

for app in \
    i3 i3status picom \
    zsh starship fzf zoxide \
    scrot grabc xclip \
    pactl xrandr
do
    if command -v "$app" >/dev/null 2>&1; then
        pass "$app"
    else
        warn "$app not found"
    fi
done

echo
echo "=== FontAwesome ==="

if command -v fc-match >/dev/null 2>&1 &&
   fc-list -f '%{family}\n' 2>/dev/null |
       grep -Fxq 'FontAwesome'; then
    pass "FontAwesome installed"
else
    warn "FontAwesome missing or not detected"
fi

echo
echo "=== Live i3 configuration ==="

if command -v i3 >/dev/null 2>&1; then
    if i3 -C >/dev/null 2>&1; then
        pass "Live i3 configuration valid"
    else
        fail "Live i3 configuration invalid"
    fi
else
    warn "i3 not installed"
fi

echo
echo "=== Docker startup policy ==="

if command -v systemctl >/dev/null 2>&1; then
    for unit in docker.service docker.socket containerd.service; do
        state="$(systemctl is-enabled "$unit" 2>/dev/null || true)"
        case "$state" in
            disabled|masked|not-found)
                pass "$unit not enabled at boot"
                ;;
            enabled)
                warn "$unit enabled at boot"
                ;;
            *)
                warn "$unit state: ${state:-unknown}"
                ;;
        esac
    done
fi

echo
echo "================================="
echo "Verification complete"
echo "Failures: $errors"
echo "Warnings: $warnings"
echo "================================="

if (( errors > 0 )); then
    exit 1
fi
