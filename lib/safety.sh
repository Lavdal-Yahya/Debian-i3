#!/usr/bin/env bash
# Shared by the installer, snapshot promotion, and fixture tests.
SAFETY_LIBRARY="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/safety.sh"
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# Reject symlinks in every existing component, including dangling links.
# This protects against accidental redirection, not concurrent hostile renames.
safe_path() {
    local path="$1" part current=""; local -a parts
    [[ "$path" == /* && "$path" != *$'\n'* ]] || die "Unsafe path: $path"
    IFS=/ read -r -a parts <<< "$path"
    for part in "${parts[@]}"; do
        [[ -z "$part" ]] && continue
        [[ "$part" != . && "$part" != .. ]] || die "Non-canonical path: $path"
        current+="/$part"
        [[ ! -L "$current" ]] || die "Symlink refused: $current"
        if [[ "$current" != "$path" && -e "$current" && ! -d "$current" ]]; then
            die "Not a directory: $current"
        fi
    done
}

root_destination() {
    sudo bash -c 'source "$1"; regular_destination "$2"' _ "$SAFETY_LIBRARY" "$1"
}

regular_destination() {
    safe_path "$1"
    [[ ! -e "$1" || -f "$1" ]] || die "Not a regular destination: $1"
}

require_file() {
    safe_path "$1"
    [[ -f "$1" && -r "$1" ]] || die "Missing or unreadable file: $1"
}

# i3status uses quoted libconfuse strings. Escape literal backslashes/quotes.
status_escape() {
    local value="$1"
    value="${value//\\/\\\\}"
    value="${value//\"/\\\"}"
    printf '%s' "$value"
}
render_status() {
    local line home="$1" from="$2" to="$3"
    [[ "$home" != *$'\n'* && "$home" != *$'\r'* ]] || die 'Home contains a newline'
    if [[ "$from" == __HOME__ ]]; then
        to=$(status_escape "$to")
    else
        from=$(status_escape "$from")
    fi
    while IFS= read -r line || [[ -n "$line" ]]; do
        printf '%s\n' "${line//"$from"/"$to"}"
    done
}

recovery_notice() {
    local result="${1:-$?}"
    if (( result != 0 )); then
        printf 'FAILED (exit %s): some earlier actions may have completed.\n' "$result" >&2
        if [[ -n "${BACKUP_DIR:-}" ]]; then
            printf 'File recovery: review %s/manifest.tsv and run bash %q/restore.sh\n' "$BACKUP_DIR" "$BACKUP_DIR" >&2
        fi
        echo 'Packages and service state are not rolled back automatically.' >&2
    fi
    return "$result"
}

# Create a private, unique recovery directory lazily, only for actual changes.
init_backup() {
    [[ -n "${BACKUP_DIR:-}" ]] && return 0
    safe_path "$BACKUP_BASE"
    [[ ! -e "$BACKUP_BASE" || -d "$BACKUP_BASE" ]] || die "Not a backup directory: $BACKUP_BASE"
    if [[ -e "$BACKUP_BASE" ]]; then
        [[ -O "$BACKUP_BASE" && $(( 8#$(stat -c %a "$BACKUP_BASE") & 8#022 )) == 0 ]] || die 'Backup base must be owned by you and not writable by group/others'
    fi
    (umask 077; mkdir -p -- "$BACKUP_BASE")
    BACKUP_DIR=$(mktemp -d "$BACKUP_BASE/change-XXXXXXXX")
    printf '#!/usr/bin/env bash\nset -euo pipefail\n# Review before running; system entries require sudo.\n' > "$BACKUP_DIR/restore.sh"
    declare -f die safe_path regular_destination >> "$BACKUP_DIR/restore.sh"
    chmod 700 "$BACKUP_DIR/restore.sh"
    printf 'action\tscope\tbackup\tdestination (shell-quoted)\n' > "$BACKUP_DIR/manifest.tsv"
    chmod 600 "$BACKUP_DIR/manifest.tsv"
}

# DRY_RUN must be set by caller. System writes run via sudo.
copy_safe() {
    local source="$1" destination="$2" mode="${3:-644}" scope="${4:-user}" entry
    local -a privileged=()
    [[ "$scope" == system ]] && privileged=(sudo)
    require_file "$source"
    safe_path "$destination"
    [[ ! -e "$destination" || -f "$destination" ]] || die "Not a regular destination: $destination"
    if [[ -f "$destination" ]] && cmp -s -- "$source" "$destination"; then
        printf 'UNCHANGED: %s\n' "$destination"
        return 0
    fi
    if [[ "$DRY_RUN" == true ]]; then
        printf 'WOULD INSTALL: %s -> %s\n' "$source" "$destination"
        return 0
    fi
    if [[ "$scope" == system ]]; then root_destination "$destination"; fi
    init_backup
    BACKUP_COUNT=$((${BACKUP_COUNT:-0} + 1))
    entry="$BACKUP_DIR/file-$BACKUP_COUNT"
    printf 'regular_destination %q\n' "$destination" >> "$BACKUP_DIR/restore.sh"
    if "${privileged[@]}" test -e "$destination"; then
        "${privileged[@]}" cp -a -- "$destination" "$entry"
        printf 'safe_path %q\n' "$entry" >> "$BACKUP_DIR/restore.sh"
        # cp -a retains permissions, ownership, and timestamps for restoration.
        printf 'restore\t%s\t%q\t%q\n' "$scope" "$entry" "$destination" >> "$BACKUP_DIR/manifest.tsv"
        printf '%q ' "${privileged[@]}" cp -a -- "$entry" "$destination" >> "$BACKUP_DIR/restore.sh"
    else
        printf 'remove\t%s\t-\t%q\n' "$scope" "$destination" >> "$BACKUP_DIR/manifest.tsv"
        printf '%q ' "${privileged[@]}" rm -f -- "$destination" >> "$BACKUP_DIR/restore.sh"
    fi
    printf '\n' >> "$BACKUP_DIR/restore.sh"
    "${privileged[@]}" mkdir -p -- "$(dirname "$destination")"
    safe_path "$destination"
    if [[ "$scope" == system ]]; then root_destination "$destination"; fi
    "${privileged[@]}" install -m "$mode" -- "$source" "$destination"
    printf 'Installed: %s\n' "$destination"
}

# Always read the tool's manifest, even when validating an untrusted snapshot.
load_desktop_files() {
    local file
    DESKTOP_FILES=()
    require_file "$1/lib/desktop-files"
    while IFS= read -r file || [[ -n "$file" ]]; do
        [[ "$file" =~ ^scripts/[a-zA-Z0-9_-]+$ || "$file" =~ ^configs/(i3|i3status|picom)/[a-zA-Z0-9_-]+([.][a-z]+)?$ ]] ||
            die 'Invalid desktop manifest entry'
        DESKTOP_FILES+=("$file")
    done < "$1/lib/desktop-files"
    (( ${#DESKTOP_FILES[@]} )) || die 'Empty desktop manifest'
}

desktop_path() {
    case "$1" in
        scripts/*) printf '.local/bin/%s' "${1#scripts/}" ;;
        configs/*) printf '.config/%s' "${1#configs/}" ;;
        *) die 'Invalid desktop path' ;;
    esac
}
