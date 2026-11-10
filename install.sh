#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$ROOT/lib/safety.sh"
TARGET_HOME="$HOME"
BACKUP_BASE="$TARGET_HOME/.local/share/magicbook-backups"
BACKUP_DIR=""
DRY_RUN=false
PROFILE=""
SYSTEM_CONFIG=false
ENABLE_SERVICES=false
DIAGNOSE=false
usage() {
    cat <<'HELP'
Usage: ./install.sh {--desktop|--shell|--development|--all} [--dry-run]
                    [--apply-system-config] [--enable-services]
       ./install.sh --provenance
Real desktop/all installations require both explicit system-action flags.
Run as your normal user. --provenance is a local read-only readiness diagnostic.
HELP
}
for arg in "$@"; do
    case "$arg" in
        --desktop|--shell|--development|--all)
            [[ -z "$PROFILE" ]] || die 'Choose only one profile'
            PROFILE="${arg#--}" ;;
        --dry-run) DRY_RUN=true ;;
        --apply-system-config) SYSTEM_CONFIG=true ;;
        --enable-services) ENABLE_SERVICES=true ;;
        --provenance) DIAGNOSE=true ;;
        -h|--help) usage; exit 0 ;;
        *) die "Unknown option: $arg" ;;
    esac
done
if [[ "$DIAGNOSE" == true ]]; then
    [[ -z "$PROFILE" && "$SYSTEM_CONFIG" == false && "$ENABLE_SERVICES" == false ]] || die 'Use --provenance separately'
    exec /usr/bin/python3 -B "$ROOT/lib/apt_policy.py" --diagnose
fi
[[ -n "$PROFILE" ]] || { usage; exit 1; }
(( EUID != 0 )) || die 'Run as your normal user, not root'
[[ -f /etc/os-release ]] || die 'Requires Debian 13'
source /etc/os-release
[[ "${ID:-}" == debian && "${VERSION_ID:-}" == 13 ]] || die 'Requires Debian 13'

safe_path "$TARGET_HOME"
safe_path "$BACKUP_BASE"
[[ ! -e "$BACKUP_BASE" || -d "$BACKUP_BASE" ]] || die 'Backup base is not a directory'
if [[ -e "$BACKUP_BASE" ]]; then
    [[ -O "$BACKUP_BASE" && $(( 8#$(stat -c %a "$BACKUP_BASE") & 8#022 )) == 0 ]] || die 'Unsafe backup base permissions'
fi
# One plan, one package resolution, then configuration application.
sources=() destinations=() modes=() scopes=() packages=()
plan_file() { sources+=("$ROOT/$1"); destinations+=("$2"); modes+=("${3:-644}"); scopes+=("${4:-user}"); }
if [[ "$PROFILE" == desktop || "$PROFILE" == all ]]; then
    packages+=(xorg xserver-xorg-input-libinput i3 i3status i3lock xss-lock lightdm lightdm-gtk-greeter
        xfce4-terminal thunar firefox-esr suckless-tools dex network-manager network-manager-gnome
        mate-polkit dbus-user-session pipewire-audio rtkit pulseaudio-utils pavucontrol picom scrot grabc xclip
        fonts-font-awesome fonts-dejavu-core x11-xserver-utils x11-utils xinput rfkill brightnessctl
        brightness-udev tlp zram-tools util-linux procps psmisc neovim)
    plan_file configs/i3/config "$TARGET_HOME/.config/i3/config"
    plan_file configs/picom/picom.conf "$TARGET_HOME/.config/picom/picom.conf"
    plan_file scripts/awake-toggle "$TARGET_HOME/.local/bin/awake-toggle" 755
    plan_file scripts/monitor-setup "$TARGET_HOME/.local/bin/monitor-setup" 755
    plan_file configs/i3status/config "$TARGET_HOME/.config/i3status/config"
    plan_file configs/xorg/90-magicbook-touchpad.conf /etc/X11/xorg.conf.d/90-magicbook-touchpad.conf 644 system
    plan_file configs/zram/zramswap /etc/default/zramswap 644 system
    safe_path "$TARGET_HOME/Pictures/Screenshots"
    [[ ! -e "$TARGET_HOME/Pictures/Screenshots" || -d "$TARGET_HOME/Pictures/Screenshots" ]] || die 'Screenshots destination is not a directory'
    if [[ "$DRY_RUN" == false ]]; then
        [[ "$SYSTEM_CONFIG" == true && "$ENABLE_SERVICES" == true ]] || die 'Desktop installation requires --apply-system-config --enable-services; preview first'
    fi
    echo 'System plan: touchpad and zram configuration; enable NetworkManager, lightdm, tlp, fstrim.timer, zramswap.service.'
    echo 'WARNING: Debian package maintainer scripts may start services during installation.'
    echo 'WARNING: Picom GLX/vsync requires compatible graphics; see README for an explicit fallback.'
    # Read-only package checks; never stop or replace a conflicting service silently.
    echo 'Touchpad plan matches all libinput touchpads; zram plan is LZ4, 50%, priority 100.'
    if [[ -r /etc/network/interfaces ]] && grep -E '^iface[[:space:]]+[^[:space:]]+' /etc/network/interfaces | grep -Ev '^iface[[:space:]]+lo[[:space:]]' >/dev/null; then
        echo 'WARNING: ifupdown has non-loopback interfaces; NetworkManager may leave them unmanaged. Review README.'
    fi
    for conflict in power-profiles-daemon systemd-zram-generator zram-config; do
        state=$(dpkg-query -W -f='${db:Status-Status}' "$conflict" 2>/dev/null || true)
        [[ "$state" != installed ]] || die "Conflicting package: $conflict; resolve manually before installation"
    done
    if [[ -L /etc/systemd/system/display-manager.service ]]; then
        manager=$(readlink /etc/systemd/system/display-manager.service)
        [[ "$manager" == */lightdm.service ]] || die "Existing display manager: $manager"
    fi
fi
if [[ "$PROFILE" == shell || "$PROFILE" == all ]]; then
    packages+=(zsh git curl starship fzf zoxide zsh-autosuggestions zsh-syntax-highlighting neovim)
    plan_file configs/zsh/zshrc "$TARGET_HOME/.zshrc"
    for pair in 'configs/starship/starship.toml:.config/starship.toml' 'configs/zsh/zprofile:.zprofile' 'configs/zsh/zshenv:.zshenv'; do
        src=${pair%%:*}; dest=${pair#*:}
        if [[ -e "$ROOT/$src" || -L "$ROOT/$src" ]]; then plan_file "$src" "$TARGET_HOME/$dest"; fi
    done
fi
if [[ "$PROFILE" == development || "$PROFILE" == all ]]; then
    packages+=(git curl wget unzip build-essential python3 python3-pip python3-venv nodejs npm neovim ripgrep fd-find)
    if [[ -L "$TARGET_HOME/.local/bin/fd" && "$(readlink -- "$TARGET_HOME/.local/bin/fd")" == /usr/bin/fdfind ]]; then
        safe_path "$TARGET_HOME/.local/bin"
    else
        safe_path "$TARGET_HOME/.local/bin/fd"
        [[ ! -e "$TARGET_HOME/.local/bin/fd" || -f "$TARGET_HOME/.local/bin/fd" ]] || die 'Unexpected fd destination type'
    fi
fi
require_file "$ROOT/lib/apt_policy.py"
/usr/bin/python3 -B "$ROOT/lib/apt_policy.py" --diagnose
for i in "${!sources[@]}"; do
    require_file "${sources[i]}"
    safe_path "${destinations[i]}"
    [[ ! -e "${destinations[i]}" || -f "${destinations[i]}" ]] || die "Unexpected destination type: ${destinations[i]}"
    if [[ "$DRY_RUN" == false && "${scopes[i]}" == system ]]; then root_destination "${destinations[i]}"; fi
done
if [[ "$PROFILE" == desktop || "$PROFILE" == all ]]; then
    grep -Fq '__HOME__/.cache/i3-awake/enabled' "$ROOT/configs/i3status/config" || die 'Missing i3status placeholder'
    if render_status "$TARGET_HOME" __HOME__ "$TARGET_HOME" < "$ROOT/configs/i3status/config" | grep -E '__[A-Z_]+__' >/dev/null; then
        die 'Unresolved i3status placeholder'
    fi
fi
# Syntax/configuration validation is local, never loads shell configuration.
bash "$ROOT/verify.sh" > /dev/null
TEMP_FILE=""
trap 'result=$?; [[ -z "$TEMP_FILE" ]] || rm -f -- "$TEMP_FILE"; recovery_notice "$result"' EXIT
printf 'APT package plan: %s\n' "${packages[*]}"
if [[ "$DRY_RUN" == false ]]; then
    # Refuse boot-enabled Docker instead of silently changing a user's policy.
    for unit in docker.service docker.socket containerd.service; do
        state=$(systemctl is-enabled "$unit" 2>/dev/null || true)
        case "$state" in
            disabled|masked|not-found) ;;
            '') [[ ! -e "/usr/lib/systemd/system/$unit" && ! -e "/etc/systemd/system/$unit" && ! -e "/run/systemd/system/$unit" ]] || die "Cannot determine $unit boot policy" ;;
            *) die "$unit state is $state; require disabled/masked before installation" ;;
        esac
    done
    sudo /usr/bin/python3 -B "$ROOT/lib/apt_policy.py" --install "${packages[@]}"
fi
for i in "${!sources[@]}"; do
    source_file=${sources[i]}
    if [[ "$source_file" == "$ROOT/configs/i3status/config" ]]; then
        if [[ "$DRY_RUN" == true ]]; then
            if cmp -s <(render_status "$TARGET_HOME" __HOME__ "$TARGET_HOME" < "$source_file") "${destinations[i]}"; then
                echo "UNCHANGED: ${destinations[i]}"
            else echo "WOULD RENDER: $source_file -> ${destinations[i]}"; fi
            continue
        fi
        TEMP_FILE=$(mktemp)
        render_status "$TARGET_HOME" __HOME__ "$TARGET_HOME" < "$source_file" > "$TEMP_FILE"
        source_file="$TEMP_FILE"
    fi
    copy_safe "$source_file" "${destinations[i]}" "${modes[i]}" "${scopes[i]}"
    if [[ -n "$TEMP_FILE" ]]; then rm -f -- "$TEMP_FILE"; TEMP_FILE=""; fi
done
if [[ "$PROFILE" == development || "$PROFILE" == all ]]; then
    if [[ ! -e "$TARGET_HOME/.local/bin/fd" && ! -L "$TARGET_HOME/.local/bin/fd" ]]; then
        if [[ "$DRY_RUN" == true ]]; then echo 'WOULD CREATE: ~/.local/bin/fd -> /usr/bin/fdfind'
        else
            safe_path "$TARGET_HOME/.local/bin/fd"
            init_backup
            printf 'safe_path %q\nrm -f -- %q\n' "$TARGET_HOME/.local/bin" "$TARGET_HOME/.local/bin/fd" >> "$BACKUP_DIR/restore.sh"
            printf 'remove-link\tuser\t-\t%q\n' "$TARGET_HOME/.local/bin/fd" >> "$BACKUP_DIR/manifest.tsv"
            mkdir -p "$TARGET_HOME/.local/bin"
            ln -s /usr/bin/fdfind "$TARGET_HOME/.local/bin/fd"
        fi
    fi
fi
if [[ "$PROFILE" == desktop || "$PROFILE" == all ]]; then
    if [[ "$DRY_RUN" == false ]]; then
        for unit in NetworkManager lightdm tlp fstrim.timer zramswap.service; do sudo systemctl enable "$unit"; done
        safe_path "$TARGET_HOME/Pictures/Screenshots"
        mkdir -p "$TARGET_HOME/Pictures/Screenshots"
    fi
fi
printf 'Finished profile=%s dry-run=%s\n' "$PROFILE" "$DRY_RUN"
[[ -z "$BACKUP_DIR" ]] || printf 'File recovery directory: %s\n' "$BACKUP_DIR"
echo 'Optional external tools were not installed. See README before changing your login shell.'
