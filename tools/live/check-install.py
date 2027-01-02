#!/usr/bin/python3
"""Exercise the actual EFI menu on a new disposable raw NVMe. No host disks."""
import argparse
import re
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess as sp
import tempfile
import time

parser = argparse.ArgumentParser()
parser.add_argument("--power", action="store_true", help="Simulate battery and charger with iasl")
simulate = parser.parse_args().power
asl = Path(__file__).resolve().with_name("test-power.asl")
work = Path(os.environ["W"]).resolve()
iso = work/"magicbook.iso"
if not iso.is_file() or iso.is_symlink():
    raise RuntimeError("Expected a regular build ISO")
out = Path(tempfile.mkdtemp(prefix="install-", dir=work))
os.chdir(out)
if simulate:
    sp.run(["iasl", "-p", "power", asl], check=True)
print(out, flush=True)
disk = out/"test.raw"
with disk.open("xb") as f:
    f.truncate(18 * 1024**3)
    f.write(b"preserve until confirmed")
password = secrets.token_hex(4)
firmware = work/"tools/usr/share/OVMF"
os.environ["QEMU_MODULE_DIR"] = str(work/"tools/usr/lib/x86_64-linux-gnu/qemu")


def start(label, media=True, nvme=True):
    global vm, monitor, stage
    stage = label
    shutil.copyfile(firmware/"OVMF_VARS_4M.fd", "vars.fd")
    args = ["qemu-system-x86_64", "-machine", "pc,accel=kvm", "-cpu", "host", "-m", "2304",
            "-smp", "2", "-nodefaults", "-no-reboot", "-nic", "none", "-display", "none",
            "-device", "VGA", "-L", str(work/"tools/usr/share/seabios"), "-L", str(work/"tools/usr/share/qemu"),
            "-drive", f"if=pflash,format=raw,readonly=on,file={firmware}/OVMF_CODE_4M.fd",
            "-drive", "if=pflash,format=raw,file=vars.fd",
            "-monitor", "unix:hmp,server=on,wait=off", "-serial", f"file:{label}.serial"]
    if media:
        args += ["-device", "qemu-xhci,id=xhci", "-drive",
                 f"file={iso},if=none,id=stick,readonly=on,format=raw",
                 "-device", "usb-storage,bus=xhci.0,drive=stick,removable=on,bootindex=1"]
    if nvme:
        args += ["-drive", "file=test.raw,if=none,id=disk,format=raw",
                 "-device", "nvme,drive=disk,serial=MBTEST0001,bootindex=2"]
    if simulate and label in ("battery", "install"):
        args += ["-parallel", "null", "-acpitable", "file=power.aml"]
    print("Boot", label, flush=True)
    vm = sp.Popen(args)
    monitor = socket.socket(socket.AF_UNIX)
    monitor.settimeout(8)
    for _ in range(100):
        try:
            monitor.connect("hmp")
            break
        except (ConnectionRefusedError, FileNotFoundError):
            time.sleep(.1)
    hmp("")
    if media:
        time.sleep(4.5)
        key("down")
        key("down")
        if simulate and label in ("battery", "install"):
            hmp("o /b 0x378 0")
        shot("menu")
        key("ret")


def hmp(cmd):
    if cmd:
        monitor.sendall((cmd+"\n").encode())
    buf = b""
    while b"(qemu) " not in buf:
        chunk = monitor.recv(4096)
        if not chunk:
            raise RuntimeError("QEMU disconnected")
        buf += chunk
    if b"invalid" in buf.lower() or b"unknown key" in buf.lower():
        raise RuntimeError("QEMU input error")


def shot(name):
    time.sleep(.3)
    hmp(f"screendump {stage}-{name}.png -f png")


def key(k):
    hmp("sendkey "+k+" 45")
    time.sleep(.085)


def enter(text):
    for ch in text:
        key({" ": "spc", "-":"minus", "/":"slash", ".":"dot", "_":"shift-minus",
             "&":"shift-7", ">":"shift-dot", ";":"semicolon", "'":"apostrophe", "=":"equal",
             "|":"shift-backslash", "+":"shift-equal", ":":"shift-semicolon"}.get(
                 ch, "shift-"+ch.lower() if ch.isupper() else ch))
    key("ret")
    time.sleep(.35)


def wait(text, timeout=100, count=1):
    end = time.monotonic()+timeout
    while time.monotonic()<end and vm.poll() is None:
        log = Path(stage+".serial").read_text(errors="replace")
        if log.count(text) >= count:
            print(stage, text, flush=True)
            return
        if "MB_INSTALL ERROR" in log:
            break
        time.sleep(.4)
    raise RuntimeError("Did not reach "+text)


def power():
    key("ret")
    if vm.wait(timeout=60):
        raise RuntimeError("Shutdown failed")
    monitor.close()


def setup(confirm):
    wait("MB_INSTALL SELECT")
    shot("select")
    key("ret")
    if simulate and confirm:
        wait("MB_INSTALL POWER")
        hmp("o /b 0x378 1")
        key("ret")
    wait("MB_INSTALL LOGIN")
    enter("tester")
    wait("MB_INSTALL PASSWORD")
    if not confirm:
        enter("short")
        wait("MB_INSTALL INVALID_PASSWORD", 6)
        enter(password)
        enter("mismatch9")
        wait("MB_INSTALL MISMATCH", 6)
        shot("mismatch")
    enter(password)
    enter(password)
    wait("MB_INSTALL REVIEW", 8)
    shot("review")
    key("ret")
    wait("MB_INSTALL CONFIRM", 8)
    shot("warning")
    if not confirm:
        key("ret")  # Cancel is the default.
        wait("MB_INSTALL CANCELLED", 5)
        wait("MB_INSTALL REVIEW", 5, 2)
        shot("returned")
        key("ret")
        wait("MB_INSTALL CONFIRM", 5, 2)
        key("esc")
        wait("MB_INSTALL REVIEW", 5, 3)
        key("up")
        power()
        return
    if simulate:
        before = disk.stat().st_mtime_ns
        hmp("o /b 0x378 0")
    key("right")
    key("ret")
    if simulate:
        wait("MB_INSTALL POWER", 25, 2)
        shot("power-final")
        if disk.stat().st_mtime_ns != before:
            raise RuntimeError("Disk changed while on battery")
        hmp("o /b 0x378 1")
        key("ret")
        wait("MB_INSTALL REVIEW", 10, 2)
        if disk.stat().st_mtime_ns != before:
            raise RuntimeError("Power retry bypassed confirmation")
        key("ret")
        wait("MB_INSTALL CONFIRM", 8, 2)
        key("right")
        shot("yes")
        key("ret")
    wait("MB_INSTALL DONE", 450)
    shot("result")
    power()


def installed():
    for label in ("first", "second"):
        start(label, media=False)
        time.sleep(24)
        shot("greeter")
        key("ctrl-alt-f3")
        time.sleep(3)
        enter("tester")
        time.sleep(1)
        enter(password)
        time.sleep(2)
        shot("login")
        enter("sudo -s")
        time.sleep(1)
        enter(password)
        time.sleep(1)
        enter("exec >/dev/ttyS0")
        enter("echo ADMIN")
        wait("ADMIN", 7)
        enter("id; findmnt -n /; findmnt -n /boot/efi; cat /proc/cmdline")
        enter("cat /etc/machine-id; systemctl --no-pager --failed --no-legend; dpkg --audit")
        enter("getent passwd tester; passwd -S root; ls /home; cat /etc/fstab")
        # Artwork is a release check, never a reason to abort a user's installation.
        enter("grep -qF /grub/themes/risha/theme.txt /boot/grub/grub.cfg && "
              "pgrep -x risha-greeter && test -s /usr/share/risha/feather.png && "
              "test -s /usr/share/backgrounds/risha/greeter.png && "
              "test -s /usr/share/backgrounds/risha/lock.png && echo RISHA_ART")
        wait("RISHA_ART")
        enter("runuser -u tester -- magicbook drift")
        if label == "first":
            enter("echo durable > /home/tester/persistence")
        else:
            enter("cat /home/tester/persistence")
            wait("durable")
        enter("cd /usr/lib/firmware")
        enter("test -s intel/ibt-17-16-1.sfi && test -s iwlwifi-9000-pu-b0-jf-b0-46.ucode && test -s nvidia/gp108/sec2/image.bin && echo FIRMWARE")
        wait("FIRMWARE")
        enter("echo CHECKED")
        wait("CHECKED")
        log = Path(stage+".serial").read_text(errors="replace")
        for pattern in ("uid=0", "/dev/nvme0n1p2", "/dev/nvme0n1p1", "ext4", "root L",
                        "tester:x:1000", "17 results, 0 warning(s), 0 error(s)."):
            if pattern not in log:
                raise RuntimeError("Missing installed evidence: "+pattern)
        if "boot=live" in log or "overlay" in log:
            raise RuntimeError("Live root still active")
        machine = re.search(r"(?m)^[0-9a-f]{32}$", log)
        if not machine or (label == "second" and machine[0] != identity):
            raise RuntimeError("Missing or unstable machine ID")
        identity = machine[0]
        key("ctrl-alt-f7")
        time.sleep(1)
        # The sole local account should be selected on both boots.
        enter(password)
        time.sleep(9)
        shot("desktop")
        key("meta_l-ret")
        time.sleep(2)
        shot("terminal")
        key("ctrl-alt-f3")
        time.sleep(1)
        enter("pgrep -u tester -x i3 && pgrep -u tester -x picom && echo DESKTOP")
        wait("DESKTOP", 8)
        enter("pgrep -x risha-greeter || echo GREETER_GONE")
        wait("GREETER_GONE", 8)
        enter("systemctl poweroff")
        if vm.wait(timeout=50):
            raise RuntimeError("Installed poweroff failed")
        monitor.close()
    print("PASS independent cold boots, persistence, administrator, desktop and shutdown")


def test():
    start("empty", nvme=False)
    wait("MB_INSTALL NO_DISK")
    shot("refusal")
    key("down")
    power()
    start("cancel")
    before = disk.stat().st_mtime_ns
    setup(False)
    if before != disk.stat().st_mtime_ns:
        raise RuntimeError("Cancellation changed the disk")
    if simulate:
        start("battery")
        wait("MB_INSTALL SELECT")
        key("ret")
        wait("MB_INSTALL POWER")
        shot("retry")
        key("esc")
        wait("MB_INSTALL SELECT", 12, 2)
        key("up")
        power()
        if before != disk.stat().st_mtime_ns:
            raise RuntimeError("Battery cancellation changed the disk")
    start("install")
    setup(True)
    installed()


if __name__ == "__main__":
    vm = None
    try:
        test()
    finally:
        if vm and vm.poll() is None:
            try:
                shot("failure")
            finally:
                vm.terminate()
                vm.wait(timeout=10)
