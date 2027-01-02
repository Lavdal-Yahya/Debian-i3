#!/usr/bin/python3
"""Boot a disposable read-only CD guest. All keys go to its private QEMU monitor."""
import argparse
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import time

work = Path(os.environ["W"]).resolve()
parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["bios", "uefi"])
parser.add_argument("--basic", action="store_true")
parser.add_argument("--video", choices=["std", "virtio", "vmware"], default="std")
parser.add_argument("--memory", choices=["1024", "1536", "2048"], default="2048")
parser.add_argument("--extended", action="store_true")
parser.add_argument("--sections", action="store_true")
args = parser.parse_args()
mode, basic = args.mode, args.basic
label = f"{mode}-{'basic' if basic else 'normal'}-{args.video}-{args.memory}"
if args.extended:
    label += "-extended"
if args.sections:
    label += "-sections"
print(f"BOOT {label}", flush=True)
started = time.monotonic()
if mode not in ("bios", "uefi") or not (work / "magicbook.iso").is_file():
    raise SystemExit("Expected bios or uefi and a built ISO")
launch_script = Path(__file__).resolve().with_name("test-boot.sh")
os.chdir(work)
vm = subprocess.Popen(["bash", launch_script, mode, args.video, args.memory,
                       "extended" if args.extended else "offline"])


def connect(suffix):
    sock = socket.socket(socket.AF_UNIX)
    sock.settimeout(1)
    for _ in range(100):
        if vm.poll() is not None:
            break
        try:
            sock.connect(f"{mode}{suffix}")
            return sock
        except (FileNotFoundError, ConnectionRefusedError):
            time.sleep(0.1)
    raise RuntimeError(f"Missing QEMU socket {suffix}")


def read(sock, pattern, timeout=12):
    deadline = time.monotonic() + timeout
    data = b""
    while time.monotonic() < deadline:
        try:
            block = sock.recv(8192)
        except socket.timeout:
            continue
        if not block:
            break
        data += block
        if pattern in data:
            return data
    raise RuntimeError(f"Timed out waiting for {pattern}: {data[-400:]}")


def command(cmd, timeout=20):
    # The marker bytes cannot match the console's echoed command.
    serial.sendall((cmd + r"""; printf '\036%s\037' "$?" """ + "\r").encode())
    data = read(serial, b"\x1f", timeout)
    output, code = data.rsplit(b"\x1e", 1)
    text = output.decode(errors="replace").replace("\r", "").strip()
    if not code.startswith(b"0\x1f"):
        raise RuntimeError(f"{cmd} failed\n{text}")
    print(text, flush=True)
    return text


def monitor(line):
    control.sendall((line + "\n").encode())
    data = read(control, b"(qemu) ")
    if any(e in data.lower() for e in (b"error:", b"unknown command", b"invalid parameter", b"unknown key", b"invalid key")):
        raise RuntimeError(data[-400:])
    return data


def key(name):
    monitor(f"sendkey {name} 60")
    time.sleep(0.25)


def window(name):
    # Software rendering and a cold Python helper can take longer than one keypress.
    command(f"for i in $(seq 1 40); do xwininfo -root -tree 2>/dev/null | grep -qi {name} && break; sleep 0.1; done; xwininfo -root -tree | grep -i {name}")


def screenshot(name):
    time.sleep(0.4)
    monitor(f"screendump logs/{label}-{name}.png -f png")


def shutdown():
    # Use the guest's active session, with the real confirmation prompt.
    key("meta_l-esc")
    window("dmenu")
    for word in ("shut", "confirm"):
        for symbol in word:
            key(symbol)
        key("ret")
        if word == "shut":
            window("dmenu")
    deadline = time.monotonic() + 75
    output = bytearray()
    while time.monotonic() < deadline:
        try:
            block = serial.recv(8192)
        except socket.timeout:
            if vm.poll() is not None:
                break
            continue
        if not block:
            break
        output.extend(block)
    (work/"logs"/f"{label}-shutdown.txt").write_bytes(output)
    if vm.wait(timeout=5) != 0:
        raise RuntimeError("Unclean poweroff")
    check_teardown(output, "poweroff")
    print("PASS guest poweroff", flush=True)


def extended():
    command("ip -4 -o address show scope global | grep -E '10[.]0[.]2[.][0-9]+/24 .*dynamic' && ip route")
    command("cat /proc/asound/cards; pactl list short sinks | grep alsa_output")
    command("head -c 48000 /dev/zero | timeout 6 pacat --playback --raw --rate=24000 --channels=1 --format=s16le")
    print("PASS restricted DHCP and silent HDA playback", flush=True)
    key("ctrl-shift-n")
    time.sleep(.5)
    for symbol in "mbtest":
        key(symbol)
    key("ret")
    time.sleep(.6)
    command("test -d ~/mbtest")
    key("ctrl-z")
    time.sleep(.7)
    command("test ! -e ~/mbtest")
    print("PASS Files create and undo", flush=True)
    key("ctrl-q")
    time.sleep(.5)
    command("! pgrep -x magicbook-files")
    key("meta_l-m")
    window("dmenu")
    for item in ("applications", "files"):
        for symbol in item:
            key(symbol)
        key("ret")
        if item == "applications":
            window("dmenu")
            screenshot("applications")
    window("MagicBook.Files")
    command("pgrep -x magicbook-files")
    print("PASS Control Center Files launch", flush=True)
    key("meta_l-l")
    time.sleep(1)
    command("pgrep -x i3lock")
    command("test -r /usr/share/backgrounds/risha/lock.png && pgrep -ax i3lock | grep -F -- '--image=/usr/share/backgrounds/risha/lock.png'")
    screenshot("locked")
    unlock()
    if "mem" in command("cat /sys/power/state").split():
        key("ctrl-meta_l-shift-s")
        for _ in range(30):
            time.sleep(.5)
            if b"suspended" in monitor("info status"):
                break
        else:
            raise RuntimeError("Guest did not enter S3")
        monitor("system_wakeup")
        time.sleep(3)
        command("pgrep -x i3lock")
        unlock()
        print("PASS S3 wake and suspend lock", flush=True)
    else:
        print("UNSUPPORTED guest suspend", flush=True)
    command("touch ~/before-reboot")
    command("i3-msg 'exec --no-startup-id systemctl --no-block reboot'")
    output = read(serial, b"magicbook login:", 140)
    (work/"logs"/f"{label}-reboot.txt").write_bytes(output)
    check_teardown(output, "reboot")
    serial.sendall(b"live\r")
    read(serial, b"Password:")
    serial.sendall(b"live\r")
    read(serial, b"$ ", 30)
    command("stty -echo; PS1=; export TERM=dumb DISPLAY=:0")
    command("test ! -e ~/before-reboot")
    command("for i in $(seq 1 45); do i3-msg -t get_version >/dev/null 2>&1 && break; sleep 1; done; i3-msg -t get_version && magicbook drift", 55)
    time.sleep(3)
    print("PASS reboot into fresh i3 session", flush=True)
    shutdown()


def unlock():
    for symbol in "live":
        key(symbol)
    key("ret")
    time.sleep(1)
    command("! pgrep -x i3lock")
    print("PASS lock and unlock", flush=True)


health_checks = runpy.run_path(str(launch_script.with_name("health.py")))
check_health = health_checks["check_health"]
check_teardown = health_checks["check_teardown"]

try:
    control = connect(".sock")
    serial = connect(".serial.sock")
    read(control, b"(qemu) ")
    if basic:
        time.sleep(4 if mode == "uefi" else 2)
        key("down")
        key("ret")
    read(serial, b"magicbook login:", 110)
    serial.sendall(b"live\r")
    read(serial, b"Password:")
    serial.sendall(b"live\r")
    read(serial, b"$ ", 25)
    command("stty -echo; PS1=; export TERM=dumb NO_COLOR=1 DISPLAY=:0 XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus")
    command(("grep" if basic else "! grep") + " -w nomodeset /proc/cmdline")
    command("test -d /sys/firmware/efi" if mode == "uefi" else "test ! -d /sys/firmware/efi")
    command('uname -r; test "$(findmnt -no FSTYPE /)" = overlay && test ! -e /dev/vda && test ! -e /dev/sda')
    command("findmnt -rn -M /run/live/medium -t iso9660 -O ro && findmnt -rn -M /run/live/rootfs/filesystem.squashfs -t squashfs -O ro")
    command('loop=$(findmnt -rn -M /run/live/rootfs/filesystem.squashfs -o SOURCE) && test "$(cat /sys/block/${loop##*/}/ro)" = 1 && cat /sys/block/${loop##*/}/loop/backing_file')
    override = "/etc/lightdm/lightdm.conf.d/95-live-svga.conf"
    if args.video == "vmware" and not basic:
        command(f"grep -Fx logind-check-graphical=false {override}")
    elif args.video != "vmware":
        command(f"test ! -e {override}")
    command("for i in $(seq 1 45); do i3-msg -t get_version >/dev/null 2>&1 && break; sleep 1; done; i3-msg -t get_version", 55)
    time.sleep(4)
    command('test -z "$(systemctl --failed --no-legend)" && dpkg-query -W magicbook-core')
    print(f"Desktop ready by {time.monotonic()-started:.1f}s including GRUB and settling", flush=True)
    command("dpkg-query -W firmware-iwlwifi firmware-nvidia-graphics firmware-intel-graphics bluez wpasupplicant")
    command("systemctl is-enabled bluetooth && systemctl is-active NetworkManager")
    command("(for f in iwlwifi-9000-pu-b0-jf-b0-46.ucode intel/ibt-17-16-1.sfi intel/ibt-17-16-1.ddc "
            "i915/kbl_dmc_ver1_04.bin nvidia/gp108/sec2/desc.bin nvidia/gp108/sec2/image.bin "
            "nvidia/gp108/sec2/sig.bin; do test -s /usr/lib/firmware/$f || exit 1; done) "
            "&& echo FIRMWARE_OK")
    command("magicbook status desktop && magicbook drift")
    command("magicbook status system && magicbook status power && magicbook status display")
    command("magicbook status system | grep -F 'MagicBook Linux' && test ! -e /etc/tlp.d/90-magicbook-charge.conf")
    command("cmp /usr/share/magicbook/build.json /run/live/medium/live/build.json")
    command("dpkg-query -W magicbook-files && test -x /usr/libexec/gvfsd-dav")
    command("""grep -Fx 'backend = "glx";' ~/.config/picom/picom.conf && grep -Fx 'vsync = true;' ~/.config/picom/picom.conf && pgrep -ax picom""")
    command("! ~/.local/bin/keybindings --list | grep -Ei 'lazydocker|lazyssh|visual studio|brightness'")
    command("~/.local/bin/keybindings --list | grep 'MagicBook Files'")
    command('test "$(xdg-mime query default inode/directory)" = thunar.desktop')
    command("magicbook brightness set 5 --dry-run | grep 'No unambiguous' && magicbook display apply --dry-run")
    command("echo IDLE; free -k; ps -eo comm,rss --sort=-rss | head; cat /proc/loadavg")
    command("if glxinfo -B > /tmp/gl 2>&1; then grep -E 'renderer|direct rendering' /tmp/gl; else echo GLX_UNAVAILABLE; tail -4 /tmp/gl; fi")
    command("magicbook theme status | grep muted-gold")
    command("systemctl is-active tlp && systemctl is-active NetworkManager")
    command("dpkg-query -W openssl libssl3t64 openssl-provider-legacy")
    command("test -f /run/live/medium/live/filesystem.squashfs")
    key("meta_l-m")
    window("dmenu")
    screenshot("center")
    key("esc")
    key("meta_l-k")
    window("dmenu")
    screenshot("guide")
    key("esc")
    key("meta_l-t")
    window("dmenu")
    screenshot("palettes")
    for symbol in "slate":
        key(symbol)
    key("ret")
    key("down")
    key("ret")
    time.sleep(2)
    command("magicbook theme status | grep 'Palette slate' && magicbook drift")
    key("meta_l-m")
    window("dmenu")
    screenshot("slate")
    key("esc")
    command("magicbook theme restore palette && magicbook theme status && magicbook drift")
    key("meta_l-ret")
    time.sleep(1)
    window("xfce4-terminal")
    key("meta_l-esc")
    window("dmenu")
    key("esc")
    key("meta_l-delete")
    command("test -e ~/.cache/i3-awake/enabled")
    key("meta_l-delete")
    command("test ! -e ~/.cache/i3-awake/enabled")
    key("meta_l-spc")
    window("dmenu")
    key("esc")
    key("meta_l-e")
    window("thunar")
    time.sleep(.6)
    key("meta_l-ctrl-e")
    window("MagicBook.Files")
    command("pgrep -fx '/usr/bin/magicbook-files' || pgrep -x magicbook-files")
    screenshot("files")
    command("echo ACTIVE; free -k; grep -E '^(Pss|Rss):' /proc/$(pgrep -xo magicbook-files)/smaps_rollup")
    key("print")
    time.sleep(1)
    command("set -- ~/Pictures/Screenshots/*.png; test -s \"$1\" && timeout 4 xclip -o -selection clipboard -target image/png | cmp - \"$1\"")
    health = command("magicbook doctor --json")
    check_health(json.loads(health[health.index("{"):]), args.extended)
    if args.sections:
        key("meta_l-f")
        screenshot("fullscreen")
        key("ctrl-q")
        key("meta_l-m")
        window("dmenu")
        for page in ("appearance", "system", "display", "audio", "capture", "network", "diagnostics", "applications"):
            for character in page:
                key(character)
            key("ret")
            window("dmenu")
            screenshot(page)
            key("esc")
            window("dmenu")
        key("esc")
        command("! pgrep -x dmenu && magicbook drift")
        print("PASS eight Control Center sections", flush=True)
    if args.extended:
        extended()
    else:
        shutdown()

    print(f"PASS {label} live boot, desktop, menu, palette switch, recovery and terminal")
except Exception:
    if vm.poll() is None:
        try:
            screenshot("failure")
            command("systemctl --failed --no-legend; systemctl is-active lightdm; ls /sys/class/drm; grep -E '[(]EE[)]|failed' /var/log/Xorg.0.log | tail -20 || true", 5)
        except Exception as diagnostic:
            print("Unavailable failure context:", diagnostic, flush=True)
    raise
finally:
    if vm.poll() is None:
        vm.terminate()
        try:
            vm.wait(timeout=10)
        except subprocess.TimeoutExpired:
            vm.kill()
            vm.wait()
