"""Check staged desktop decisions without using the host's application list."""
from pathlib import Path
import subprocess as sp
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    sp.run(["/usr/bin/python3", "-IB", root/"tools/live/profile.py", work], check=True)
    home = work/"staging/profile"
    config = home/".config/i3/config"
    sp.run(["i3", "-C", "-c", config], check=True)
    text = config.read_text()
    assert "bindsym $mod+Ctrl+e exec --no-startup-id ~/.local/bin/desktop-launch files" in text
    assert "inode/directory=thunar.desktop;" in (home/".config/mimeapps.list").read_text()
    assert (work/"source/rust/files/Cargo.lock").read_bytes() == (root/"rust/files/Cargo.lock").read_bytes()
    assert text == (work/"source/configs/i3/config").read_text()
    assert not any(x in text for x in ("lazydocker", "lazyssh", "desktop-launch code",
                                       "intel_backlight", "--min-value=1200"))
    assert "set $filemanager thunar" in text and "bindsym $mod+e exec --no-startup-id $filemanager" in text
    assert 'backend = "xrender"' in (home/".config/picom/picom.conf").read_text()
    assert not list(work.rglob("*charge.conf"))
    print("PASS portable profile, Thunar, XRender and staged i3 syntax")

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
wait_power = installer["wait_for_power"]
with patch.dict(wait_power.__globals__, power_ready=iter([False, False, True]).__next__,
                step=lambda *_: None), patch("builtins.input", side_effect=["", ""]):
    assert wait_power()
with patch.dict(wait_power.__globals__, power_ready=lambda: False, step=lambda *_: None), \
        patch("builtins.input", return_value="q"):
    assert not wait_power()
print("PASS battery, charger, missing status, device scope, retry and cancellation")
