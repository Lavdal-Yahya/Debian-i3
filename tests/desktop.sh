#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
fixture=$(mktemp -d)
trap 'rm -rf -- "$fixture"' EXIT
export HOME="$fixture/other home" TMPDIR="$fixture/temp"
mkdir -p "$HOME" "$TMPDIR" "$fixture/system"
source "$root/lib/safety.sh"
load_desktop_files "$root"
for file in "${DESKTOP_FILES[@]}"; do
    destination="$HOME/$(desktop_path "$file")"
    mkdir -p "$(dirname "$destination")"
    if [[ "$file" == configs/i3status/config ]]; then
        render_status "$HOME" __HOME__ "$HOME" < "$root/$file" > "$destination"
    else
        cp "$root/$file" "$destination"
    fi
done
bash "$root/install.sh" --desktop --dry-run > "$fixture/plan"
for file in "${DESKTOP_FILES[@]}"; do
    grep -Fq "UNCHANGED: $HOME/$(desktop_path "$file")" "$fixture/plan"
done
bash "$root/backup.sh" --home "$HOME" --system-root "$fixture/system" > "$fixture/capture"
snapshot=$(sed -n 's/^Validated private snapshot: //p' "$fixture/capture")
for file in "${DESKTOP_FILES[@]}"; do
    cmp "$root/$file" "$snapshot/$file"
done
reject() {
    if /usr/bin/python3 -IB "$root/lib/check_desktop.py" "$snapshot" >/dev/null 2>&1; then
        echo 'Invalid desktop unexpectedly passed' >&2
        exit 1
    fi
}
echo 'bindsym F7 exec ~/.local/bin/not-in-profile' >> "$snapshot/configs/i3/config"
reject
cp "$root/configs/i3/config" "$snapshot/configs/i3/config"
echo 'def broken(' >> "$snapshot/scripts/keybindings"
reject
printf '%s\n' '#!/bin/sh' 'echo fallback' > "$HOME/.local/bin/i3-battery-icons"
[[ "$("$HOME/.local/bin/battery-filter")" == fallback ]]
mkdir -p "$HOME/.local/libexec/magicbook"
printf '%s\n' '#!/bin/sh' 'echo native' > "$HOME/.local/libexec/magicbook/i3-battery-icons"
chmod +x "$HOME/.local/libexec/magicbook/i3-battery-icons"
[[ "$("$HOME/.local/bin/battery-filter")" == native ]]
/usr/bin/python3 -IB - "$root" <<'PYTEST'
from pathlib import Path
import re, runpy, sys
root = Path(sys.argv[1])
text = (root / "configs/i3/config").read_text()
startup = [line.split() for line in text.splitlines() if line.strip().startswith(("exec ", "exec_always "))]
assert sum("dex" in line and "--autostart" in line for line in startup) == 1
assert not any({"picom", "nm-applet"} & set(line) for line in startup)
assert sum(line[-2:] == ["~/.local/bin/awake-toggle", "login"] for line in startup) == 1
assert not any("~/.local/bin/awake-toggle" in line and line[-1] != "login" for line in startup)
guide = runpy.run_path(str(root / "scripts/keybindings"))
rows = list(guide["rows"](text, lambda command: True))
limited = "\n".join(guide["rows"](text, lambda c: "desktop-launch" not in c and "lazy" not in c))
assert not any(app in limited for app in ("MagicBook Files", "Visual Studio Code", "LazySSH", "Lazydocker"))
assert sum(r.split("  ", 1)[0].count(" / ")+1 for r in rows) == len(re.findall(r"^\s*bindsym ", text, re.M))
assert "Custom command" not in "\n".join(rows)
for key, action in [("Super+K","Show keybindings"),("Super+Down","Focus down"),
                    ("Super+P","Copy area screenshot"),("Super+0","Switch to workspace 10"),
                    ("K / Down","Resize mode  /  Grow height"),("Super+Shift+K","Move down")]:
    assert any(r.startswith(key+" ") and r.endswith(action) for r in rows), (key, action)
for key, label in [("Super+M", "MagicBook Control Center"), ("Super+T", "Choose desktop theme"),
                   ("Super+Ctrl+E", "MagicBook Files"), ("Super+C", "Visual Studio Code"),
                   ("Super+Esc", "Power menu"), ("Super+Delete", "Caffeinate")]:
    assert sum(row.startswith(key + " ") and label in row for row in rows) == 1, key
assert not re.search(r"(?im)^\s*bindsym .*\b(nvim|neovim|alacritty)\b", text)
assert "crt-session" not in text and "Shift+F12" not in text
assert "private" not in next(guide["rows"]("bindsym F7 exec private"))
print("PASS shortcut guide, aliases, release and mode bindings")
PYTEST
echo 'PASS: desktop plan, capture, missing references, syntax and battery fallback'
