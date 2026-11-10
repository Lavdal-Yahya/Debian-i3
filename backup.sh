#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

cd "$ROOT"

copy_live() {
    local source="$1"
    local destination="$2"

    if [[ ! -f "$source" ]]; then
        echo "[SKIP] Missing: $source"
        return
    fi

    mkdir -p "$(dirname "$destination")"

    if [[ -f "$destination" ]] && cmp -s "$source" "$destination"; then
        echo "[OK] Unchanged: $destination"
        return
    fi

    cp -p "$source" "$destination"
    echo "[UPDATE] $destination"
}

echo "=== Updating portable configuration ==="

copy_live "$HOME/.config/i3/config" \
    "configs/i3/config"

copy_live "$HOME/.config/picom/picom.conf" \
    "configs/picom/picom.conf"

copy_live "$HOME/.zshrc" \
    "configs/zsh/zshrc"

copy_live "$HOME/.config/starship.toml" \
    "configs/starship/starship.toml"

copy_live "$HOME/.zprofile" \
    "configs/zsh/zprofile"

copy_live "$HOME/.zshenv" \
    "configs/zsh/zshenv"

copy_live "$HOME/.local/bin/awake-toggle" \
    "scripts/awake-toggle"

copy_live "$HOME/.local/bin/monitor-setup" \
    "scripts/monitor-setup"

copy_live \
    "/etc/X11/xorg.conf.d/90-magicbook-touchpad.conf" \
    "configs/xorg/90-magicbook-touchpad.conf"

# Preserve compressed-swap configuration.
copy_live \
    "/etc/default/zramswap" \
    "configs/zram/zramswap"

# Convert live i3status config into portable form.
STATUS_SOURCE="$HOME/.config/i3status/config"
STATUS_DEST="$ROOT/configs/i3status/config"

if [[ -f "$STATUS_SOURCE" ]]; then
    mkdir -p "$(dirname "$STATUS_DEST")"

    temp="$(mktemp)"
    trap 'rm -f "$temp"' EXIT

    sed \
        "s|$HOME/.cache/i3-awake/enabled|__HOME__/.cache/i3-awake/enabled|g" \
        "$STATUS_SOURCE" > "$temp"

    if ! grep -Fq \
        '__HOME__/.cache/i3-awake/enabled' "$temp"; then
        echo "[ERROR] Keep-awake path not found in i3status." >&2
        exit 1
    fi

    if cmp -s "$temp" "$STATUS_DEST"; then
        echo "[OK] Unchanged: configs/i3status/config"
    else
        cp "$temp" "$STATUS_DEST"
        echo "[UPDATE] configs/i3status/config"
    fi
fi

echo
echo "=== Changes since last Git commit ==="
git status --short

echo
echo "Review changes with:"
echo "  git diff"
echo
echo "No files were committed or uploaded."
echo "Your live desktop configuration was not modified."
