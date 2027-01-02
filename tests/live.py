"""Check staged desktop decisions without using the host's application list."""
from configparser import ConfigParser
from pathlib import Path
import subprocess as sp
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    sp.run(["/usr/bin/python3", "-IB", root/"tools/live/profile.py", work], check=True)
    home = work/"staging/profile"
    rule = "55-magicbook-fallbacks.conf"
    assert (home/".config/fontconfig/conf.d"/rule).read_bytes() == (root/"tools/live"/rule).read_bytes()
    packages = (root/"tools/live/live.list").read_text().splitlines()
    for pkg in ("fontconfig", "fonts-noto-core", "fonts-noto-color-emoji", "fonts-noto-cjk", "fonts-unifont"):
        assert packages.count(pkg) == 1, pkg
    print("PASS live font packages and staged fallback rules")
    import xml.etree.ElementTree as ET
    for pkg in ("intel-microcode", "iucode-tool", "intel-media-va-driver", "vainfo", "libavcodec61",
                "zsh", "zsh-autosuggestions", "zsh-syntax-highlighting", "fzf", "zoxide",
                "starship", "neovim", "git"):
        assert packages.count(pkg) == 1, pkg
    assert (home/".zshrc").read_bytes() == (root/"configs/zsh/zshrc").read_bytes()
    plugin = home/".local/share/zsh/plugins/fzf-tab"
    for path in ("fzf-tab.plugin.zsh", "fzf-tab.zsh", "lib/-ftb-fzf", "lib/ftb-switch-group",
                 "lib/zsh-ls-colors/ls-colors.zsh", "LICENSE", "lib/zsh-ls-colors/LICENSE"):
        assert (plugin/path).read_bytes() == (root/"tools/live/fzf-tab"/path).read_bytes()
    print("PASS staged fzf-tab runtime and licenses")
    terminal = home/".config/xfce4/xfconf/xfce-perchannel-xml/xfce4-terminal.xml"
    prefs = {p.get("name"): p.get("value") for p in ET.parse(terminal).getroot()}
    assert prefs["custom-command"] == "/usr/bin/zsh" and prefs["run-custom-command"] == "true"
    print("PASS Intel packages, Zsh profile and Xfce Terminal settings")
    config = home/".config/i3/config"
    sp.run(["i3", "-C", "-c", config], check=True)
    text = config.read_text()
    locker = "i3lock --color=191714 --image=/usr/share/backgrounds/risha/lock.png"
    assert "xss-lock --transfer-sleep-lock -- "+locker+" --nofork" in text
    assert "Lock) set -- "+locker+" ;;" in (home/".local/bin/power-menu").read_text()
    assert (work/"source/scripts/power-menu").read_bytes() == (home/".local/bin/power-menu").read_bytes()
    branding = root/"tools/live/branding"
    assert "background=/usr/share/backgrounds/risha/greeter.png" in (branding/"greeter.conf").read_text()
    assert "GRUB_THEME=/usr/share/grub/themes/risha/theme.txt" in (branding/"grub.cfg").read_text()
    grub = (root/"tools/live/grub.cfg").read_text()
    assert grub.count("menuentry '") == 4 and "Install Risha Linux" in grub.split('if [ "$grub_platform" = efi ]')[1]
    assert "if terminal_output gfxterm" in grub and "set default=0" in grub
    print("PASS Risha login, session and power-menu locking, GRUB fallback and UEFI-only installer")
    assert "xwallpaper" not in packages
    assert not (home/".local/bin/risha-display").exists()
    assert text.count("exec --no-startup-id ~/.local/bin/monitor-setup\n") == 2
    assert "risha-display" not in text and "xwallpaper" not in text
    assert {"fonts-inter", "fonts-jetbrains-mono"} <= set(packages)
    assert "JetBrains Mono" in (home/".local/bin/dmenu").read_text()
    assert text.count("font pango:JetBrains Mono") == 2
    assert prefs["font-name"] == "JetBrains Mono 10" and prefs["font-use-system"] == "false"
    for version in (3, 4):
        assert "gtk-font-name=Inter 10" in (home/f".config/gtk-{version}.0/settings.ini").read_text()
    assert "font-name=Inter 11" in (branding/"greeter.conf").read_text()
    assert "inter.pf2" in grub
    assert "Noto Kufi Arabic" in (home/".config/fontconfig/conf.d"/rule).read_text()
    print("PASS plain desktop, direct monitor setup, Inter, JetBrains Mono and Arabic fallback")
    assert "bindsym $mod+Ctrl+e exec --no-startup-id ~/.local/bin/desktop-launch files" in text
    assert "inode/directory=thunar.desktop;" in (home/".config/mimeapps.list").read_text()
    assert (work/"source/rust/files/Cargo.lock").read_bytes() == (root/"rust/files/Cargo.lock").read_bytes()
    assert text == (work/"source/configs/i3/config").read_text()
    assert not any(x in text for x in ("lazydocker", "lazyssh", "desktop-launch code",
                                       "intel_backlight", "--min-value=1200"))
    assert "set $filemanager thunar" in text and "bindsym $mod+e exec --no-startup-id $filemanager" in text
    picom = (home/".config/picom/picom.conf").read_text()
    assert picom == (root/"configs/picom/picom.conf").read_text()
    assert 'backend = "glx";' in picom and 'vsync = true;' in picom
    assert "Exec=/usr/local/bin/magicbook-picom" in (home/".config/autostart/picom.desktop").read_text()
    for name, body in {"picom": 'echo "$*"', "glxinfo": 'echo "$RENDERER"'}.items():
        executable = work/name
        executable.write_text("#!/bin/sh\n"+body+"\n")
        executable.chmod(0o755)
    for renderer, expected in [("Accelerated: yes", ""), ("llvmpipe", "--backend xrender --no-vsync")]:
        args = sp.check_output(["/bin/sh", work/"staging/magicbook-picom"],
                               env={"PATH": str(work)+":/usr/bin", "RENDERER": renderer}, text=True)
        assert args.strip() == expected
    assert not list(work.rglob("*charge.conf"))
    print("PASS portable profile, Thunar, GLX/VSync, software fallback and staged i3 syntax")

import runpy
make = runpy.run_path(str(root/"tools/live/identity.py"))["identity"]
old = "0.1.0~live1"
for height in (9, 10):
    build = make("a"*40, height, "2026-12-28T00:00:00Z")
    new = build["packages"]["magicbook-core"]
    sp.run(["dpkg", "--compare-versions", old, "lt", new], check=True)
    old = new
assert build["commit"] == "a"*40 and build["base"].startswith("Debian 13")
print("PASS private version ordering and build identity")

check_health = runpy.run_path(str(root/"tools/live/health.py"))["check_health"]
offline = dict(level="warn", section="network", key="NetworkManager", detail="offline",
               data=dict(state="disconnected", connectivity="unknown"))
report = dict(command="doctor", schema=1, errors=0, warnings=1, items=[offline])
check_health(report, False)
check_health(dict(report, items=[dict(offline, data=dict(state="connected (site only)",
                                                        connectivity="limited"))]), True)
for unexpected in (dict(report, errors=1), dict(report, warnings=0),
                   dict(report, items=[dict(offline, data=None)]),
                   dict(report, items=[dict(offline, section="power")]),
                   dict(report, items=[dict(offline, level="fail")])):
    try:
        check_health(unexpected, False)
    except RuntimeError:
        continue
    raise AssertionError("Unexpected diagnostics accepted")
print("PASS explicit offline exceptions and unexpected warning failures")

check_teardown = runpy.run_path(str(root/"tools/live/health.py"))["check_teardown"]
for action in ("poweroff", "reboot"):
    marker = f"MagicBook: live root, loop and medium released ({action})".encode()
    check_teardown(marker, action)
    for bad in (b"reboot: Power down", marker + b"Could not detach loopback /dev/loop0",
                marker + b"Failed to unmount", marker + b"Unable to finalize",
                marker + b"live shutdown cleanup failed", marker.replace(action.encode(), b"halt")):
        try:
            check_teardown(bad, action)
        except RuntimeError:
            continue
        raise AssertionError("Incomplete teardown accepted")
print("PASS required shutdown evidence and rejection of residual mounts")

retry = b"Could not detach loopback /dev/loop0: Device or resource busy\r\n"
pivot = b"Successfully changed into root pivot.\r\nsystemd-shutdown[1]: Entering exitrd...\r\n"
check_teardown(retry + pivot + marker, "reboot")
for bad in (retry + marker, pivot + retry + marker, retry + pivot,
            retry.replace(b"loop0", b"loop1") + pivot + marker,
            retry + b"Unable to finalize" + pivot + marker):
    try:
        check_teardown(bad, "reboot")
    except RuntimeError:
        continue
    raise AssertionError("Unresolved or unrelated busy device accepted")
print("PASS distinguish pre-pivot live retries from final shutdown errors")

installer = runpy.run_path(str(root/"tools/live/installer.py"))
login = ConfigParser()
login.read_string(installer["INSTALLED_SEAT"])
seat = login["Seat:*"]
assert seat["greeter-session"] == "risha-greeter"
assert "Exec=/usr/libexec/risha-greeter" in (root/"tools/live/greeter/risha-greeter.desktop").read_text()
assert seat["user-session"] == "i3" and not seat.getboolean("allow-guest")
assert not seat.getboolean("greeter-hide-users") and seat.getboolean("greeter-show-manual-login")
assert not seat.getboolean("xserver-share") and "autologin-user" not in seat
print("PASS installed account chooser and separate greeter display")
eligible = installer["eligible"]
disk = dict(model="Test NVMe", name="nvme0n1", size=18*1024**3, serial="TEST01", type="disk", tran="nvme",
            rm=False, hotplug=False, ro=False, mountpoints=[])
assert eligible(disk, "sda")
assert not eligible(disk, "nvme0n1")
for update in (dict(name="nvme0n1p1"), dict(type="part"), dict(name="../sda"),
               dict(model=None), dict(model=""), dict(model="  "), dict(model="X"*61),
               dict(serial="bad\nserial"), dict(serial=" "), dict(serial="X"*61), dict(serial=123),
               dict(tran=None), dict(tran="unknown"), dict(mountpoints=None), dict(ro=None),
               dict(tran="usb"), dict(rm=True), dict(serial=None), dict(ro=True),
               dict(mountpoints=["/"]), dict(size=1024), dict(hotplug=True)):
    assert not eligible(dict(disk, **update), "sda"), update
assert "systemd.unit=magicbook-install.service" in (root/"tools/live/grub.cfg").read_text()
assert "systemd.unit=" not in (root/"tools/live/grub.cfg").read_text().split("if [")[0]
print("PASS installer target exclusions and explicit menu opt-in")

from unittest.mock import patch
ready = installer["power_ready"]
with tempfile.TemporaryDirectory() as tmp:
    supplies = Path(tmp)
    assert ready(supplies)
    battery = supplies/"BAT1"
    battery.mkdir()
    (battery/"type").write_text("Battery\n")
    assert not ready(supplies)
    ac = supplies/"ACAD"
    ac.mkdir()
    (ac/"type").write_text("Mains\n")
    assert not ready(supplies)
    (ac/"online").write_text("0\n")
    assert not ready(supplies)
    (ac/"online").write_text("1\n")
    assert ready(supplies)
    (ac/"scope").write_text("Device\n")
    assert not ready(supplies)
    (ac/"scope").write_text("System\n")
    (ac/"type").write_text("USB_PD\n")
    assert ready(supplies)
from unittest.mock import Mock
Wizard = installer["Wizard"]
ui = object.__new__(Wizard)
candidates = installer["candidates"]
virtual = dict(disk, name="vda", model=None, tran=None, serial="VIRT01")
assert candidates([disk, virtual], "sda") == [disk, virtual]
assert not candidates([disk, dict(disk, name="sda", serial=" test01 ")], "sda")
assert not candidates([dict(disk, model=None, tran=None)], "sda")
assert not eligible(dict(virtual, tran="usb"), "sda")
assert eligible(dict(disk, name="sdb", tran="sata"), "sda")
with patch.dict(Wizard.choose.__globals__, step=Mock(), inventory=lambda: {"vda": virtual}):
    ui.menu = Mock(return_value=0)
    assert ui.choose() == virtual
    assert "VirtIO" in ui.menu.call_args.args[2][0]
# Drive the real confirmation UI at the minimum console size, including Enter.
large = dict(disk, serial="S"*60, model="M"*60)
ui.screen = Mock()
ui.screen.getmaxyx.return_value = (23, 76)
ui.screen.getch.side_effect = [10, 9, 10]
with patch("curses.has_colors", return_value=False), patch("curses.flushinp") as flush, \
        patch.dict(Wizard.confirm.__globals__, step=Mock()):
    del ui.menu
    assert not ui.confirm(large)
    assert ui.confirm(large)
    assert flush.call_count == 2
    rendered = [call.args[2][:call.args[3]] for call in ui.screen.addnstr.call_args_list]
    assert all(line in rendered for line in installer["disk_info"](large))
    assert any("All partitions" in line for line in rendered)
# A last-moment replacement must stop before even the first partition command.
partition = installer["partition"]
with patch.object(Path, "read_text", return_value="52"), patch.dict(partition.__globals__, run=Mock()):
    try:
        partition(dict(disk, sequence="51"))
    except RuntimeError as exc:
        assert "replaced before partitioning" in str(exc)
    else:
        raise AssertionError("Changed disk reached partitioning")
    partition.__globals__["run"].assert_not_called()
print("PASS missing models, duplicate serials, virtual disk, full identity, Cancel and disk sequence")
ui.menu = Mock(side_effect=[0, 0, None])
with patch.dict(Wizard.power.__globals__, power_ready=iter([False, False, True, False]).__next__,
                step=lambda *_: None):
    assert ui.power()
    assert not ui.power()
check = installer["valid_password"]
assert check("12345678") and check("x"*128)
for bad in ("", "1234567", " "*10, "a:b123456", "x"*129, "12345678\n"):
    assert not check(bad)
assert not installer["valid_login"]("root")
assert not installer["valid_login"]("not a login")
with patch("curses.flushinp"), patch.dict(Wizard.confirm.__globals__, step=lambda *_: None):
    ui.menu = Mock(side_effect=[None, 0, 1])
    target = disk
    assert not ui.confirm(target)
    assert not ui.confirm(target)
    assert ui.confirm(target)
print("PASS charger retry, back, password bounds, account validation and explicit Yes")

# Simulate a device swap after confirmation. Never call the real install backend.
ui.screen = Mock()
ui.page = Mock()
ui.choose = Mock(side_effect=[target, False])
ui.power = Mock(return_value=True)
ui.account = Mock(return_value=("tester", "12345678"))
ui.menu = Mock(return_value=0)
ui.confirm = Mock(return_value=True)
write = Mock()
with patch.dict(Wizard.run.__globals__, guard=Mock(), step=Mock(), sp=Mock(), install=write,
                inventory=lambda: {target["name"]: dict(target, serial="OTHER")}):
    assert not ui.run()
write.assert_not_called()
print("PASS replaced target refused before writes")
