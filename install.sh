#!/usr/bin/env bash
set -euo pipefail

# MagicBook Debian 13 configuration installer.
# Run as an ordinary user. Preview with: ./install.sh --all --dry-run

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
TARGET_HOME="$HOME"
BACKUP_DIR=""
DRY_RUN=false
PROFILE=""

usage() {
    cat <<'HELP'
Usage: ./install.sh {--desktop|--shell|--development|--all} [--dry-run]
Run as your normal user, not with sudo.
HELP
}

for arg in "$@"; do
    case "$arg" in
        --desktop|--shell|--development|--all)
            if [[ -n "$PROFILE" ]]; then
                printf 'Choose only one profile.\n' >&2
                exit 1
            fi
            PROFILE="${arg#--}"
            ;;
        --dry-run) DRY_RUN=true ;;
        -h|--help) usage; exit 0 ;;
        *) printf 'Unknown option: %s\n' "$arg" >&2; usage; exit 1 ;;
    esac
done

if [[ -z "$PROFILE" ]]; then usage; exit 1; fi
if (( EUID == 0 )); then echo 'Run as your normal user, not root.' >&2; exit 1; fi
if [[ ! -f /etc/os-release ]]; then echo 'Requires Debian 13.' >&2; exit 1; fi
# shellcheck disable=SC1091
. /etc/os-release
if [[ "${ID:-}" != debian || "${VERSION_ID:-}" != 13 ]]; then
    echo 'This installer targets Debian 13.' >&2
    exit 1
fi

if [[ "$DRY_RUN" == true ]]; then
    echo 'DRY RUN: no changes will be made.'
else
    BACKUP_DIR="$TARGET_HOME/.local/share/magicbook-backups/$(date +%Y%m%d-%H%M%S)-$$"
    mkdir -p "$BACKUP_DIR"
fi

log() { printf '\n==> %s\n' "$*"; }

install_packages() {
    log "APT packages: $*"
    if [[ "$DRY_RUN" == false ]]; then
        sudo apt-get install -y "$@"
    fi
}

copy_file() {
    local source="$1" destination="$2" mode="${3:-644}"
    if [[ ! -f "$source" ]]; then
        printf 'Missing source: %s\n' "$source" >&2
        exit 1
    fi
    if [[ "$DRY_RUN" == true ]]; then
        printf 'WOULD INSTALL: %s -> %s\n' "$source" "$destination"
        return
    fi
    mkdir -p "$(dirname "$destination")"
    if [[ -e "$destination" || -L "$destination" ]]; then
        local relative="${destination#"$TARGET_HOME"/}"
        mkdir -p "$BACKUP_DIR/$(dirname "$relative")"
        cp -a -- "$destination" "$BACKUP_DIR/$relative"
    fi
    install -m "$mode" -- "$source" "$destination"
    printf 'Installed: %s\n' "$destination"
}

copy_system_file() {
    local source="$1" destination="$2"
    if [[ ! -f "$source" ]]; then
        printf 'Missing source: %s\n' "$source" >&2
        exit 1
    fi
    if [[ "$DRY_RUN" == true ]]; then
        printf 'WOULD INSTALL SYSTEM FILE: %s\n' "$destination"
        return
    fi
    sudo install -d -m 755 "$(dirname "$destination")"
    if sudo test -e "$destination"; then
        sudo cp -a -- "$destination" \
            "$destination.magicbook-backup-$(date +%Y%m%d-%H%M%S)-$$"
    fi
    sudo install -m 644 "$source" "$destination"
}

install_desktop() {
    log 'Installing desktop packages'
    install_packages \
        xorg xserver-xorg-input-libinput \
        i3 i3status i3lock xss-lock \
        lightdm lightdm-gtk-greeter \
        xfce4-terminal thunar \
        firefox-esr dmenu suckless-tools \
        dex network-manager network-manager-gnome \
        mate-polkit dbus-user-session \
        pipewire-audio pulseaudio-utils pavucontrol \
        picom scrot grabc xclip \
        fonts-font-awesome fonts-dejavu-core \
        x11-xserver-utils x11-utils xinput \
        rfkill brightnessctl brightness-udev \
        tlp zram-tools util-linux

    log 'Restoring desktop configuration'
    copy_file "$ROOT/configs/i3/config" "$TARGET_HOME/.config/i3/config"
    copy_file "$ROOT/configs/picom/picom.conf" "$TARGET_HOME/.config/picom/picom.conf"
    copy_file "$ROOT/scripts/awake-toggle" "$TARGET_HOME/.local/bin/awake-toggle" 755
    copy_file "$ROOT/scripts/monitor-setup" "$TARGET_HOME/.local/bin/monitor-setup" 755

    # Only write a temporary file during a real installation, never in dry-run.
    if [[ "$DRY_RUN" == true ]]; then
        echo "WOULD RENDER: $ROOT/configs/i3status/config -> $TARGET_HOME/.config/i3status/config (replace __HOME__)"
    else
        local temp
        temp="$(mktemp)"
        # Clean temp file even if rendering or copying fails.
        if ! sed "s|__HOME__|$TARGET_HOME|g" "$ROOT/configs/i3status/config" > "$temp"; then
            rm -f "$temp"
            return 1
        fi
        if ! copy_file "$temp" "$TARGET_HOME/.config/i3status/config"; then
            rm -f "$temp"
            return 1
        fi
        rm -f "$temp"
    fi

    copy_system_file \
        "$ROOT/configs/xorg/90-magicbook-touchpad.conf" \
        /etc/X11/xorg.conf.d/90-magicbook-touchpad.conf

    copy_system_file \
        "$ROOT/configs/zram/zramswap" \
        "/etc/default/zramswap"

    if [[ "$DRY_RUN" == false ]]; then
        sudo systemctl enable NetworkManager
        sudo systemctl enable lightdm
        sudo systemctl enable tlp
        sudo systemctl enable fstrim.timer
        sudo systemctl enable zramswap.service
        mkdir -p "$TARGET_HOME/Pictures/Screenshots"
    fi
    log 'Desktop setup complete'
}

install_shell() {
    install_packages zsh git curl starship fzf zoxide \
        zsh-autosuggestions zsh-syntax-highlighting
    copy_file "$ROOT/configs/zsh/zshrc" "$TARGET_HOME/.zshrc"

    local plugins="$TARGET_HOME/.local/share/zsh/plugins"
    if [[ "$DRY_RUN" == true ]]; then
        echo 'WOULD ENSURE: fzf-tab and zsh-completions'
        return
    fi
    mkdir -p "$plugins"
    if [[ ! -d "$plugins/fzf-tab/.git" ]]; then
        if [[ -e "$plugins/fzf-tab" ]]; then
            echo 'Existing fzf-tab directory requires manual review.'
        else
            git clone --depth 1 https://github.com/Aloxaf/fzf-tab.git "$plugins/fzf-tab"
        fi
    fi
    if [[ ! -d "$plugins/zsh-completions/.git" ]]; then
        if [[ -e "$plugins/zsh-completions" ]]; then
            echo 'Existing zsh-completions directory requires manual review.'
        else
            git clone --depth 1 https://github.com/zsh-users/zsh-completions.git "$plugins/zsh-completions"
        fi
    fi
    echo 'After testing, change your login shell manually: chsh -s /usr/bin/zsh'
}

install_development() {
    install_packages git curl wget unzip build-essential \
        python3 python3-pip python3-venv \
        nodejs npm neovim ripgrep fd-find
    if [[ "$DRY_RUN" == false ]]; then
        mkdir -p "$TARGET_HOME/.local/bin"
        if [[ ! -e "$TARGET_HOME/.local/bin/fd" ]]; then
            ln -s /usr/bin/fdfind "$TARGET_HOME/.local/bin/fd"
        fi
    fi
    echo 'Base development tools installed.'
    echo 'Modern Neovim, Docker and release binaries require separate verified installation steps.'
}

case "$PROFILE" in
    desktop) install_desktop ;;
    shell) install_shell ;;
    development) install_development ;;
    all) install_desktop; install_shell; install_development ;;
esac

printf '\n============================================\n'
echo 'MagicBook installer finished.'
echo "Profile: $PROFILE"
echo "Dry run: $DRY_RUN"
if [[ "$DRY_RUN" == false ]]; then
    echo "User configuration backups: $BACKUP_DIR"
fi
echo '============================================'
