#!/usr/bin/env bash

set -euo pipefail

PROJECT="$HOME/magicbook-setup"
STAMP="$(date +%Y%m%d-%H%M%S)"
DEST="$PROJECT/snapshots/$STAMP"

# Explicit directories — no brace expansion required
mkdir -p \
    "$DEST/configs" \
    "$DEST/packages" \
    "$DEST/system" \
    "$DEST/reports" \
    "$DEST/scripts"

echo "Collecting configuration into:"
echo "$DEST"

# ---------------------------------------------------
# Helper: copy existing files without changing them
# ---------------------------------------------------

copy_config() {
    local source="$1"
    local destination="$2"

    if [ -f "$source" ]; then
        mkdir -p "$(dirname "$DEST/$destination")"
        cp -p "$source" "$DEST/$destination"
        echo "Captured: $source"
    fi
}

# ---------------------------------------------------
# Desktop configuration
# ---------------------------------------------------

copy_config "$HOME/.config/i3/config" \
    "configs/i3/config"

copy_config "$HOME/.config/i3status/config" \
    "configs/i3status/config"

copy_config "$HOME/.config/picom/picom.conf" \
    "configs/picom/picom.conf"

copy_config "$HOME/.config/starship.toml" \
    "configs/starship/starship.toml"

# ---------------------------------------------------
# Shell configuration
# ---------------------------------------------------

copy_config "$HOME/.zshrc" \
    "configs/zsh/zshrc"

copy_config "$HOME/.zprofile" \
    "configs/zsh/zprofile"

copy_config "$HOME/.zshenv" \
    "configs/zsh/zshenv"

# ---------------------------------------------------
# Hardware and monitor configuration
# ---------------------------------------------------

copy_config \
    "/etc/X11/xorg.conf.d/90-magicbook-touchpad.conf" \
    "configs/xorg/90-magicbook-touchpad.conf"

copy_config \
    "$HOME/.local/bin/monitor-setup" \
    "scripts/monitor-setup"

# ---------------------------------------------------
# Keep-awake functionality
# ---------------------------------------------------

copy_config \
    "$HOME/.local/bin/awake-toggle" \
    "scripts/awake-toggle"

# ---------------------------------------------------
# Installed packages
# ---------------------------------------------------

apt-mark showmanual \
    > "$DEST/packages/apt-manual.txt"

dpkg-query -W \
    -f='${binary:Package}\t${Version}\n' \
    > "$DEST/packages/installed-versions.tsv"

# ---------------------------------------------------
# Enabled system services
# ---------------------------------------------------

systemctl list-unit-files \
    --type=service,socket,timer \
    --state=enabled \
    --no-pager --no-legend \
    > "$DEST/system/enabled-units.txt"

systemctl --user list-unit-files \
    --type=service,socket,timer \
    --state=enabled \
    --no-pager --no-legend \
    > "$DEST/system/user-enabled-units.txt"

# ---------------------------------------------------
# Installed utilities
# ---------------------------------------------------

TOOLS=(
    i3 i3status picom
    zsh starship fzf zoxide
    nvim rg fd fdfind
    lazydocker lazyssh
    scrot grabc xclip
    docker
)

for app in "${TOOLS[@]}"; do
    if command -v "$app" >/dev/null 2>&1; then
        printf '%s\t%s\n' \
            "$app" "$(command -v "$app")"
    else
        printf '%s\tMISSING\n' "$app"
    fi
done > "$DEST/reports/tool-paths.tsv"

# ---------------------------------------------------
# Hardware and display inventory
# ---------------------------------------------------

lspci -nnk \
    > "$DEST/reports/hardware.txt"

xrandr --query \
    > "$DEST/reports/displays.txt" 2>&1 || true

# ---------------------------------------------------
# i3 custom commands
# ---------------------------------------------------

if [ -f "$HOME/.config/i3/config" ]; then
    grep -nE \
        'exec|bindsym|status_command' \
        "$HOME/.config/i3/config" \
        > "$DEST/reports/i3-commands.txt" || true
fi

# ---------------------------------------------------
# Finish
# ---------------------------------------------------

echo
echo "Snapshot completed successfully."
echo "Location: $DEST"
echo
echo "Your active system configuration was not modified."
echo "Review the files before uploading to GitHub."
