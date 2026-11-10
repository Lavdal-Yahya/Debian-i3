#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
FIXTURE=$(mktemp -d)
trap 'rm -rf -- "$FIXTURE"' EXIT
export TMPDIR="$FIXTURE/tmp"
mkdir -p "$TMPDIR" "$FIXTURE/home" "$FIXTURE/system" "$FIXTURE/bin"
export HOME="$FIXTURE/home"
# Fail loudly if a dry-run ever attempts privileged or temporary-file operations.
for command in sudo apt-get systemctl mktemp; do
    printf '#!/bin/sh\necho "Forbidden command: %s" >&2\nexit 99\n' "$command" > "$FIXTURE/bin/$command"
    chmod +x "$FIXTURE/bin/$command"
done
REAL_PATH="$PATH"
expect_failure() {
    if ("$@") > "$FIXTURE/failure.log" 2>&1; then
        echo "Expected failure: $*" >&2; exit 1
    fi
}
# Copy the repository without Git state or machine-specific ignored artifacts.
copy_repo() {
    local destination="$1"
    mkdir -p "$destination"
    cp -a "$ROOT/"{install.sh,backup.sh,verify.sh,collect.sh,prepare-repo.sh,configs,scripts,lib} "$destination/"
}
copy_repo "$FIXTURE/repo"
REPO="$FIXTURE/repo"
# No installer invocation in these tests is allowed without --dry-run.
PATH="$FIXTURE/bin:$REAL_PATH" bash "$REPO/install.sh" --all --dry-run > "$FIXTURE/dry.log"
[[ -z "$(find "$HOME" "$TMPDIR" -mindepth 1 -print)" ]]
rm "$REPO/configs/zram/zramswap"
expect_failure env PATH="$FIXTURE/bin:$REAL_PATH" bash "$REPO/install.sh" --all --dry-run
grep -q 'Missing or unreadable' "$FIXTURE/failure.log"
cp "$ROOT/configs/zram/zramswap" "$REPO/configs/zram/zramswap"
printf '\n# __UNKNOWN__\n' >> "$REPO/configs/i3status/config"
expect_failure bash "$REPO/install.sh" --desktop --dry-run
cp "$ROOT/configs/i3status/config" "$REPO/configs/i3status/config"
ln -s "$FIXTURE/system" "$HOME/.config"
expect_failure bash "$REPO/install.sh" --desktop --dry-run
grep -q 'Symlink refused' "$FIXTURE/failure.log"
rm "$HOME/.config"
mkdir -p "$HOME/.config/i3"
ln -s "$FIXTURE/missing" "$HOME/.config/i3/config"
expect_failure bash "$REPO/install.sh" --desktop --dry-run
rm "$HOME/.config/i3/config"
echo 'PASS: dry-run has no writes; missing files and symlinks fail preflight'

# Exercise file writes only through the shared helper, entirely inside fixtures.
source "$ROOT/lib/safety.sh"
DRY_RUN=false
BACKUP_DIR=""
BACKUP_BASE="$FIXTURE/recovery"
printf 'old\n' > "$FIXTURE/destination"
printf 'new\n' > "$FIXTURE/source"
chmod 600 "$FIXTURE/destination"
touch -t 202001010101 "$FIXTURE/destination"
before=$(stat -c '%a:%Y:%u:%g' "$FIXTURE/destination")
copy_safe "$FIXTURE/source" "$FIXTURE/destination" > /dev/null
[[ "$(stat -c %a "$BACKUP_DIR")" == 700 ]]
[[ "$(cat "$BACKUP_DIR/file-1")" == old ]]
mtime=$(stat -c '%y:%i' "$FIXTURE/destination")
copy_safe "$FIXTURE/source" "$FIXTURE/destination" > /dev/null
[[ "$(stat -c '%y:%i' "$FIXTURE/destination")" == "$mtime" ]]
copy_safe "$FIXTURE/source" "$FIXTURE/new-file" > /dev/null
bash "$BACKUP_DIR/restore.sh"
[[ ! -e "$FIXTURE/new-file" && "$(cat "$FIXTURE/destination")" == old ]]
[[ "$(stat -c '%a:%Y:%u:%g' "$FIXTURE/destination")" == "$before" ]]
ln -s "$FIXTURE/destination" "$FIXTURE/link"
expect_failure copy_safe "$FIXTURE/source" "$FIXTURE/link"
[[ "$(cat "$FIXTURE/destination")" == old ]]
echo 'PASS: changed-file recovery, metadata, identical files, and symlink refusal'

# Literal rendering round-trip includes characters special to sed and shell.
odd_home="$FIXTURE/a & b|c"
printf '%s\n' 'path = "__HOME__/.cache/i3-awake/enabled"' > "$FIXTURE/template"
render_status "$odd_home" __HOME__ "$odd_home" < "$FIXTURE/template" > "$FIXTURE/rendered"
render_status "$odd_home" "$odd_home/.cache/i3-awake/enabled" '__HOME__/.cache/i3-awake/enabled' < "$FIXTURE/rendered" > "$FIXTURE/roundtrip"
cmp "$FIXTURE/template" "$FIXTURE/roundtrip"
echo 'PASS: literal home substitution round-trip'

# Optional files are captured and restored by the shell profile when present.
mkdir -p "$HOME/.config"
printf '# optional profile\n' > "$HOME/.zprofile"
printf '# optional environment\n' > "$HOME/.zshenv"
printf 'add_newline = false\n' > "$HOME/.config/starship.toml"
# Snapshot validation uses real parsers but never executes captured configuration.
printf '# fixture change\n' > "$HOME/.config/i3/config"
cat "$ROOT/configs/i3/config" >> "$HOME/.config/i3/config"
cp "$REPO/configs/i3/config" "$FIXTURE/original"
bash "$REPO/backup.sh" --home "$HOME" --system-root "$FIXTURE/system" > "$FIXTURE/capture.log"
cmp "$REPO/configs/i3/config" "$FIXTURE/original"
snapshot=$(sed -n 's/^Validated private snapshot: //p' "$FIXTURE/capture.log")
[[ -d "$snapshot" && "$(stat -c %a "$snapshot")" == 700 ]]
bash "$REPO/backup.sh" --promote "$snapshot" > "$FIXTURE/promote.log"
cmp "$REPO/configs/i3/config" "$HOME/.config/i3/config"
for file in configs/zsh/zprofile configs/zsh/zshenv configs/starship/starship.toml; do
    [[ -f "$REPO/$file" ]]
done
bash "$REPO/install.sh" --shell --dry-run > "$FIXTURE/optional.log"
grep -q '\.zprofile' "$FIXTURE/optional.log"
grep -q '\.zshenv' "$FIXTURE/optional.log"
grep -q 'starship.toml' "$FIXTURE/optional.log"
before_count=$(find "$REPO/local-backups" -name restore.sh | wc -l)
bash "$REPO/backup.sh" --promote "$snapshot" > "$FIXTURE/repeat.log"
[[ "$(find "$REPO/local-backups" -name restore.sh | wc -l)" == "$before_count" ]]
! grep -q '^Installed:' "$FIXTURE/repeat.log"
[[ -n "$(find "$REPO/local-backups" -name restore.sh -print)" ]]
# Invalid captures must neither promote nor leave a private snapshot behind.
printf 'bindsym\n' > "$HOME/.config/i3/config"
expect_failure bash "$REPO/backup.sh" --home "$HOME" --system-root "$FIXTURE/system"
[[ "$(find "$TMPDIR" -mindepth 1 -maxdepth 1 -type d | wc -l)" == 1 ]]
echo 'PASS: private capture, explicit promotion, validation failure cleanup'

# Repository validation catches invalid captured syntax without loading it.
printf 'if then\n' > "$snapshot/configs/zsh/zshrc"
expect_failure bash "$REPO/verify.sh" --root "$snapshot"
cp "$ROOT/configs/zsh/zshrc" "$snapshot/configs/zsh/zshrc"
printf 'bindsym\n' > "$snapshot/configs/i3/config"
expect_failure bash "$REPO/verify.sh" --root "$snapshot"
grep -q 'Repository i3 configuration' "$FIXTURE/failure.log"
# Promotion must refuse destination symlinks without touching their targets.
cp "$ROOT/configs/i3/config" "$snapshot/configs/i3/config"
rm "$REPO/configs/picom/picom.conf"
ln -s "$FIXTURE/destination" "$REPO/configs/picom/picom.conf"
expect_failure bash "$REPO/backup.sh" --promote "$snapshot"
[[ "$(cat "$FIXTURE/destination")" == old ]]
# High-confidence secret fixtures fail validation without exposing values.
printf 'export API_KEY="%s"\n' 'fixture-secret-value' > "$snapshot/configs/zsh/zshenv"
expect_failure bash "$REPO/verify.sh" --root "$snapshot"
grep -q 'possible secret' "$FIXTURE/failure.log"
! grep -q 'fixture-secret-value' "$FIXTURE/failure.log"
echo 'PASS: invalid Zsh/i3, unsafe promotion, and secret rejection'
echo 'All fixture tests passed.'
