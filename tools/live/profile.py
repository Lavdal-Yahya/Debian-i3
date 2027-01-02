#!/usr/bin/python3
"""Stage a private live profile, including the build-time drift baseline."""
from pathlib import Path
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[2]
work = Path(sys.argv[1]).resolve()
assert not work.is_relative_to(root)
src = work / "source"
home = work / "staging/profile"
home.mkdir(parents=True, exist_ok=False)
entries = (root / "lib/desktop-files").read_text().splitlines()
for name in entries + ["lib/desktop-files", "configs/xorg/90-magicbook-touchpad.conf",
                       "configs/zram/zramswap", "rust/Cargo.toml", "rust/Cargo.lock", "rust/build.rs"]:
    (src / name).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / name, src / name)
for name in ["rust/files/Cargo.toml", "rust/files/Cargo.lock"]:
    (src/name).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root/name, src/name)
for name in ["rust/src", "rust/themes", "rust/files/src"]:
    shutil.copytree(root / name, src / name)
i3 = src / "configs/i3/config"
# Stage only bindings delivered by this profile, regardless of host PATH.
text = i3.read_text().replace("Terminess Nerd Font Mono", "JetBrains Mono")
for command in ("desktop-launch code", "sudo lazydocker", "lazyssh"):
    text, count = re.subn(r"(?m)^# Key: [^\n]*\nbindsym [^\n]*" + re.escape(command) + r'[^\n]*\n', "", text)
    if count != 1:
        raise ValueError(f"Review optional binding for {command}")
if text.count("exec --no-startup-id ~/.local/bin/monitor-setup\n") != 2:
    raise ValueError("Review i3 login and display refresh commands")
# Preserve the sleep-inhibitor handoff and i3lock's native indicator.
locker = "i3lock --color=191714 --image=/usr/share/backgrounds/risha/lock.png"
power = src/"scripts/power-menu"
power_text = power.read_text()
if text.count("xss-lock --transfer-sleep-lock -- i3lock --nofork") != 1 or power_text.count("Lock) set -- i3lock ;;") != 1:
    raise ValueError("Review i3lock launch paths")
text = text.replace("i3lock --nofork", locker+" --nofork")
power.write_text(power_text.replace("Lock) set -- i3lock ;;", "Lock) set -- "+locker+" ;;"))
i3.write_text(text)
(home/".config").mkdir()
shutil.copyfile(Path(__file__).with_name("magicbook-picom"), work/"staging/magicbook-picom")
autostart = home/".config/autostart"
autostart.mkdir()
(autostart/"picom.desktop").write_text("""[Desktop Entry]
Type=Application
Name=Picom
Exec=/usr/local/bin/magicbook-picom
Terminal=false
""")
shutil.copyfile(root/"configs/zsh/zshrc", home/".zshrc")
shutil.copytree(Path(__file__).with_name("fzf-tab"), home/".local/share/zsh/plugins/fzf-tab")
fonts = home/".config/fontconfig/conf.d"
fonts.mkdir(parents=True)
shutil.copyfile(Path(__file__).with_name("55-magicbook-fallbacks.conf"),
                fonts/"55-magicbook-fallbacks.conf")
(home/".config/mimeapps.list").write_text("[Default Applications]\ninode/directory=thunar.desktop;\n")
menu = src / "scripts/dmenu"
menu.write_text(menu.read_text().replace("Terminess Nerd Font Mono", "JetBrains Mono"))
for name in entries:
    kind, rel = name.split("/", 1)
    dest = home / (".config" if kind == "configs" else ".local/bin") / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text((src/name).read_text().replace("__HOME__", "/home/live"))
    dest.chmod(0o755 if kind == "scripts" else 0o644)
for version in [3, 4]:
    dest = home / f".config/gtk-{version}.0/settings.ini"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("[Settings]\ngtk-application-prefer-dark-theme=true\ngtk-font-name=Inter 10\n")
p = json.loads((src/"rust/themes/muted-gold.json").read_text())
channel = ET.Element("channel", name="xfce4-terminal", version="1.0")
ET.SubElement(channel, "property", name="font-name", type="string", value="JetBrains Mono 10")
ET.SubElement(channel, "property", name="font-use-system", type="bool", value="false")
# Keep Bash for login and recovery consoles.
ET.SubElement(channel, "property", name="custom-command", type="string", value="/usr/bin/zsh")
ET.SubElement(channel, "property", name="run-custom-command", type="bool", value="true")
for name in ["use-theme", "cursor-use-default", "selection-use-default"]:
    ET.SubElement(channel, "property", name="color-"+name, type="bool", value="false")
for name, key in {"background":"background","foreground":"foreground","cursor":"foreground",
                  "cursor-foreground":"background","selection":"background",
                  "selection-background":"accent","palette":"ansi"}.items():
    value = p[key] if key != "ansi" else ";".join(p[key])
    ET.SubElement(channel, "property", name="color-"+name, type="string", value=value)
dest = home / ".config/xfce4/xfconf/xfce-perchannel-xml/xfce4-terminal.xml"
dest.parent.mkdir(parents=True, exist_ok=True)
ET.ElementTree(channel).write(dest, encoding="utf-8", xml_declaration=True)
for name in ["configs/xorg/90-magicbook-touchpad.conf","configs/zram/zramswap"]:
    shutil.copyfile(src / name, work/"staging"/Path(name).name)
