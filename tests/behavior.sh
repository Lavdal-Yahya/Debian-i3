#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
FIXTURE=$(mktemp -d)
trap 'rm -rf -- "$FIXTURE"' EXIT
export HOME="$FIXTURE/home" TMPDIR="$FIXTURE/tmp"
mkdir -p "$HOME" "$TMPDIR" "$FIXTURE/bin"
fail() { echo "TEST FAILED: $*" >&2; exit 1; }
reject() { if ("$@") > "$FIXTURE/rejected.log" 2>&1; then fail "Expected rejection: $*"; fi; }
# Every installer call includes --dry-run, even invalid CLI tests.
for args in '--bad' '--desktop --shell' ''; do
    read -r -a options <<< "$args"
    reject bash "$ROOT/install.sh" --dry-run "${options[@]}"
done
reject bash "$ROOT/backup.sh" --bad
reject bash "$ROOT/backup.sh" --home
reject bash "$ROOT/backup.sh" --promote "$FIXTURE" --home "$HOME"
reject bash "$ROOT/verify.sh" --bad
reject bash "$ROOT/prepare-repo.sh"
for tool in sudo apt-get systemctl mktemp; do
    printf '#!/bin/sh\necho forbidden >> "$HOME/forbidden"\nexit 99\n' > "$FIXTURE/bin/$tool"
    chmod +x "$FIXTURE/bin/$tool"
done
for profile in desktop shell development all; do
    PATH="$FIXTURE/bin:$PATH" bash "$ROOT/install.sh" --"$profile" --dry-run > "$FIXTURE/$profile.log"
done
PATH="$FIXTURE/bin:$PATH" bash "$ROOT/install.sh" --provenance > "$FIXTURE/provenance.log"
[[ -z "$(find "$HOME" "$TMPDIR" -mindepth 1 -print)" ]] || fail 'Dry-run mutated home/temp'
reject env HOME="$HOME/../escape" bash "$ROOT/install.sh" --shell --dry-run
mkdir -p "$HOME/.local/bin/fd"
reject bash "$ROOT/install.sh" --development --dry-run
rmdir "$HOME/.local/bin/fd" "$HOME/.local/bin" "$HOME/.local"
echo 'PASS: all profiles, invalid CLIs, unsafe types/traversal, diagnostic and dry-run purity'

# Render escaped libconfuse paths, then reverse the exact literal path.
source "$ROOT/lib/safety.sh"
odd="$FIXTURE/sp ace&with\\backslash|and\"quote"
printf 'path = "__HOME__/.cache/i3-awake/enabled"\n' > "$FIXTURE/template"
render_status "$odd" __HOME__ "$odd" < "$FIXTURE/template" > "$FIXTURE/rendered"
render_status "$odd" "$odd/.cache/i3-awake/enabled" '__HOME__/.cache/i3-awake/enabled' < "$FIXTURE/rendered" > "$FIXTURE/restored"
cmp "$FIXTURE/template" "$FIXTURE/restored"
ODD="$odd" /usr/bin/python3 -B - "$FIXTURE/rendered" <<'PY'
import json, os,sys
quoted=open(sys.argv[1]).read().split(' = ',1)[1].strip()
assert json.loads(quoted) == os.environ['ODD']+'/.cache/i3-awake/enabled'
PY
echo 'PASS: template handles spaces, ampersands, backslashes and quotes'

# Failure after one successful replacement: notice points to a working recovery.
mkdir "$FIXTURE/failbin"
cat > "$FIXTURE/failbin/install" <<'SH'
#!/bin/sh
case "$*" in *second*) exit 73 ;; *) exec /usr/bin/install "$@" ;; esac
SH
chmod +x "$FIXTURE/failbin/install"
printf 'old\n' > "$FIXTURE/first"
printf 'other old\n' > "$FIXTURE/second"
printf 'new\n' > "$FIXTURE/source"
reject env PATH="$FIXTURE/failbin:$PATH" bash -c '
set -euo pipefail
source "$1/lib/safety.sh"
DRY_RUN=false; BACKUP_DIR=""; BACKUP_BASE="$2/recovery"
trap '\''recovery_notice "$?"'\'' EXIT
copy_safe "$2/source" "$2/first"
copy_safe "$2/source" "$2/second"
' _ "$ROOT" "$FIXTURE"
grep -q 'File recovery:' "$FIXTURE/rejected.log"
[[ "$(cat "$FIXTURE/first")" == new ]]
recovery=$(find "$FIXTURE/recovery" -name restore.sh -print)
bash "$recovery"
[[ "$(cat "$FIXTURE/first")" == old && "$(cat "$FIXTURE/second")" == 'other old' ]]
echo 'PASS: injected partial failure exposes recovery and restores originals'

# Controlled X11 commands: no real display, state, audio or services accessed.
/usr/bin/python3 -IB "$ROOT/tests/display.py"

cat > "$FIXTURE/bin/xset" <<'SH'
#!/bin/sh
printf '%s\n' "$*" >> "$XSET_CALLS"
if [ "$*" = q ]; then printf "timeout: 600 cycle: 600\nStandby: 0 Suspend: 0 Off: 600\nDPMS is Enabled\n"; fi
[ "${XSET_FAIL:-0}" = 0 ] || exit 1
SH
cat > "$FIXTURE/bin/pkill" <<'SH'
#!/bin/sh
printf '%s\n' "$*" >> "$XSET_CALLS.refresh"
SH
chmod +x "$FIXTURE/bin/xset" "$FIXTURE/bin/pkill"
export XSET_CALLS="$FIXTURE/xset-calls"
awake() { PATH="$FIXTURE/bin:$PATH" sh "$ROOT/scripts/awake-toggle" "$@"; }
reject awake invalid
[[ ! -d "$HOME/.cache" ]]
awake on
[[ -f "$HOME/.cache/i3-awake/enabled" ]]
awake toggle
[[ ! -e "$HOME/.cache/i3-awake/enabled" ]]
grep -q '^dpms 0 0 600$' "$XSET_CALLS"
awake toggle
[[ -f "$HOME/.cache/i3-awake/enabled" ]]
awake off
grep -q '^-USR1 .* -x i3status$' "$XSET_CALLS.refresh"
awake on
: > "$XSET_CALLS.refresh"
: > "$XSET_CALLS"
awake login
[[ ! -e "$HOME/.cache/i3-awake/enabled" && ! -s "$XSET_CALLS.refresh" ]]
grep -qx 's 600' "$XSET_CALLS"
grep -qx 'dpms 0 0 600' "$XSET_CALLS"
export XSET_FAIL=1
reject awake on
[[ ! -e "$HOME/.cache/i3-awake/enabled" ]]
unset XSET_FAIL
ln -s "$FIXTURE/source" "$HOME/.cache/i3-awake/enabled"
reject awake on
echo 'PASS: keep-awake transitions, ten-minute timeout, invalid args, X failures and marker symlinks'

# Startup only in a disposable home. No optional plugin directories exist.
PATH=/usr/bin:/bin zsh -d -f -i -c '
    source "$1"
    zstyle -t ":completion:*" menu select=1 &&
    [[ $(bindkey -M menuselect "^I") == *" menu-complete" ]] &&
    [[ $(bindkey -M menuselect "^[[Z") == *" reverse-menu-complete" ]]
' _ "$ROOT/configs/zsh/zshrc" > "$FIXTURE/menu.log" 2>&1 || fail 'Native Zsh menu bindings missing'
PATH=/usr/bin:/bin zsh -d -f -i -c 'source "$1"; [[ $EDITOR == nvim ]]; (( ! $+functions[_fzf_tab_main] )); [[ "$(command -v nvim)" == /usr/bin/nvim ]]' _ "$ROOT/configs/zsh/zshrc" > "$FIXTURE/zsh.log" 2>&1
if grep -Ei 'command not found|no such file|bad option' "$FIXTURE/zsh.log"; then
    fail 'Zsh reported a startup error'
fi
mkdir -p "$HOME/.local/opt/nvim-linux-x86_64/bin"
printf '#!/bin/sh\nexit 0\n' > "$HOME/.local/opt/nvim-linux-x86_64/bin/nvim"
chmod +x "$HOME/.local/opt/nvim-linux-x86_64/bin/nvim"
PATH=/usr/bin:/bin zsh -d -f -i -c 'source "$1"; [[ "$(command -v nvim)" == "$HOME/.local/opt/nvim-linux-x86_64/bin/nvim" ]]' _ "$ROOT/configs/zsh/zshrc" > "$FIXTURE/zsh-modern.log" 2>&1
echo 'PASS: shell startup without optional plugins; Debian and optional Neovim paths'
# Test the offline plugin in the same disposable account.
mkdir -p "$HOME/.local/share/zsh/plugins"
cp -R "$ROOT/tools/live/fzf-tab" "$HOME/.local/share/zsh/plugins/"
PATH=/usr/bin:/bin zsh -d -f -i -c '
    source "$1"
    [[ $(bindkey -M emacs "^I") == *" fzf-tab-complete" ]] &&
    zstyle -s ":completion:*" menu native && [[ $native == no ]] &&
    zstyle -s ":fzf-tab:*" show-group mode && [[ $mode == quiet ]]
' _ "$ROOT/configs/zsh/zshrc" > "$FIXTURE/fzf.log" 2>&1 || fail 'Searchable completion menu missing'
echo 'PASS: fzf-tab replaces the native Tab binding when bundled'
echo 'All behavior tests passed.'
