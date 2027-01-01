"""Check staged desktop decisions without using the host's application list."""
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
    assert packages.count("xwallpaper") == 1
    assert "librsvg2-bin" in (root/"tools/live/build.list").read_text().split()
    assert 'exec --no-startup-id ~/.local/bin/risha-display\n' in text.split("bindsym $mod+Shift+m")[0]
    assert 'bindsym $mod+Shift+m exec --no-startup-id ~/.local/bin/risha-display\n' in text
    assert text.count("~/.local/bin/risha-display") == 2
    display = home/".local/bin/risha-display"
    assert display.stat().st_mode & 0o111
    # Test with a fake display helper and setter. Never contact the host X server.
    probe = work/"probe"
    probe.mkdir()
    image = "/usr/share/backgrounds/risha/vanes-dark-1920x1080.png"
    script = probe/"display"
    script.write_text(display.read_text().replace(image, '"$HOME/image"'))
    (probe/".local/bin").mkdir(parents=True)
    monitor = probe/".local/bin/monitor-setup"
    monitor.write_text('#!/bin/sh\necho "monitor $*"\nexit "${FAIL:-0}"\n')
    monitor.chmod(0o755)
    setter = probe/"xwallpaper"
    setter.write_text('#!/bin/sh\necho "$*"\n')
    setter.chmod(0o755)
    def invoke(*args, **env):
        return sp.run(["/bin/sh", script, *args], capture_output=True, text=True,
                      env={"HOME": str(probe), "PATH": str(probe), "DISPLAY": ":test", **env})
    assert invoke().stdout.splitlines() == ["monitor "]
    (probe/"image").touch()
    assert invoke().stdout.splitlines() == ["monitor ", f"--zoom {probe}/image"]
    assert invoke("--dry-run").stdout.splitlines() == ["monitor --dry-run"]
    assert invoke(DISPLAY="").stdout.splitlines() == ["monitor "]
    failed = invoke(FAIL="7")
    assert failed.returncode == 7 and failed.stdout.splitlines() == ["monitor "]
    (probe/".config/risha").mkdir(parents=True)
    (probe/".config/risha/no-wallpaper").touch()
    assert invoke().stdout.splitlines() == ["monitor "]
    print("PASS dark Vanes after display setup, dry run, failure, missing image and opt-out")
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
eligible = installer["eligible"]
disk = dict(name="nvme0n1", size=18*1024**3, serial="TEST01", type="disk", tran="nvme",
            rm=False, hotplug=False, ro=False, mountpoints=[])
assert eligible(disk, "sda")
assert not eligible(disk, "nvme0n1")
for update in (dict(name="nvme0n1p1"), dict(type="part"), dict(name="../sda"),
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
    target = dict(disk, model="Test NVMe")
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
