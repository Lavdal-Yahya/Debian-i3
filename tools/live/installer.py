#!/usr/bin/python3 -IB
"""Interactive offline installation, only from the dedicated live UEFI boot."""
import contextlib
import getpass
import grp
import json
import os
from pathlib import Path
import pwd
import re
import signal
import subprocess as sp
import tempfile
import warnings

MEDIA = Path("/run/live/medium")
GIB = 1024 ** 3
MINIMUM = 16 * GIB
DISK = re.compile(r"(?:nvme[0-9]+n[0-9]+|sd[a-z]+|vd[a-z]+)")
UNIT = "systemd.unit=magicbook-install.service"


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def run(*args, data=None):
    result = sp.run(args, input=data, text=True, stdout=sp.PIPE, stderr=sp.STDOUT)
    if result.returncode:
        if data is None:
            print(result.stdout[-1500:])
        raise RuntimeError(f"{args[0]} failed (status {result.returncode})")
    return result.stdout.strip()


def step(code, message):
    print("\n" + message, flush=True)
    # Progress only, never passwords or account details.
    with contextlib.suppress(OSError):
        if Path("/dev/ttyS0").is_char_device() and Path("/sys/class/dmi/id/sys_vendor").read_text().strip() == "QEMU":
            Path("/dev/ttyS0").write_text(f"MB_INSTALL {code}\n")


def eligible(disk, source):
    return (disk["type"] == "disk" and DISK.fullmatch(disk["name"])
            and disk["name"] != source and disk["size"] >= MINIMUM
            and not disk["ro"] and not disk["rm"] and not disk["hotplug"]
            and disk["tran"] not in ("usb", "firewire", "iscsi", "fc")
            and disk["serial"] and disk["serial"].strip()
            and not any(disk["mountpoints"]))


def inventory():
    run("udevadm", "settle", "--timeout=20")
    media = run("findmnt", "-rn", "-M", str(MEDIA), "-t", "iso9660", "-O", "ro", "-o", "SOURCE")
    require(re.fullmatch(r"/dev/(?:sr[0-9]+|sd[a-z]+[0-9]*)", media), "Unknown installation medium")
    parent = run("lsblk", "-dnro", "PKNAME", media) or Path(media).name
    rows = json.loads(run("lsblk", "-Jbd", "-o",
        "NAME,TYPE,MODEL,SERIAL,SIZE,RO,RM,HOTPLUG,TRAN,MOUNTPOINTS"))["blockdevices"]
    mounted = {line.split()[2] for line in Path("/proc/self/mountinfo").read_text().splitlines()}
    swaps = {Path(line.split()[0]).resolve().name for line in Path("/proc/swaps").read_text().splitlines()[1:]}
    disks = {}
    for row in rows:
        if not eligible(row, parent):
            continue
        name = row["name"]
        dev = Path("/sys/class/block", name)
        nodes = [dev] + [p.parent for p in dev.glob("*/partition")]
        if any(n.name in swaps or (n/"dev").read_text().strip() in mounted
               or any((n/"holders").iterdir()) for n in nodes):
            continue
        if not (dev/"diskseq").exists():
            continue
        row["sequence"] = (dev/"diskseq").read_text().strip()
        row["path"] = str(dev.resolve())
        row["partitions"] = sorted((p.name, (p/"size").read_text()) for p in nodes)
        disks[name] = row
    return disks


def user_input():
    while True:
        name = input("Administrator login (lowercase, e.g. alex): ")
        if re.fullmatch("[a-z][a-z0-9_-]{0,30}", name):
            try:
                pwd.getpwnam(name)
            except KeyError:
                try:
                    grp.getgrnam(name)
                except KeyError:
                    return name
        print("Choose an unused login, starting with a letter.")


def password_input():
    while True:
        password = getpass.getpass("New password (12+ characters, US keyboard): ")
        if (12 <= len(password) <= 128 and password.isascii() and password.isprintable()
                and password.strip() and ":" not in password
                and getpass.getpass("Repeat password: ") == password):
            return password
        print("Use 12-128 matching printable ASCII characters without colon.")


def guard():
    args = Path("/proc/cmdline").read_text().split()
    require(os.geteuid() == 0 and "boot=live" in args and UNIT in args
            and "nopersistence" in args and Path("/sys/firmware/efi").is_dir()
            and os.ttyname(0) == "/dev/tty1", "Use the UEFI installer entry on the live medium")
    require(not any(p.read_bytes()[4:5] == b"\x01" for p in
                    Path("/sys/firmware/efi/efivars").glob("SecureBoot-*")),
            "Secure Boot is unsupported")
    require(run("findmnt", "-nro", "FSTYPE", "/") == "overlay", "Expected live overlay")
    require(run("findmnt", "-nr", "-M", "/run/live/rootfs/filesystem.squashfs",
                "-t", "squashfs", "-O", "ro"), "Missing live root")
    require((MEDIA/"live/build.json").read_bytes() ==
            Path("/usr/share/magicbook/build.json").read_bytes(), "Wrong live medium")


def power_ready(power=Path("/sys/class/power_supply")):
    """Ignore peripheral batteries and chargers reporting offline."""
    try:
        supplies = list(power.iterdir())
        battery = False
        mains = False
        for device in supplies:
            kind = (device/"type").read_text().strip()
            scope = device/"scope"
            if scope.exists() and scope.read_text().strip() == "Device":
                continue
            if kind == "Battery" or device.name.startswith("BAT"):
                battery = True
            elif kind == "Mains" or kind.startswith("USB"):
                mains |= (device/"online").read_text().strip() == "1"
        return not battery or mains
    except OSError:
        return False


def wait_for_power():
    while not power_ready():
        step("POWER", "AC power unavailable. No disk changes have been made.")
        if input("Connect the charger and press Enter to retry, or type q to cancel: ").strip():
            return False
    return True


def partition(disk):
    name = disk["name"]
    device = "/dev/" + name
    prefix = device + ("p" if name[-1].isdigit() else "")
    esp, root = prefix+"1", prefix+"2"
    run("sfdisk", "--lock=yes", "--wipe=always", "--wipe-partitions=always", device,
        data="label: gpt\nsize=512MiB, type=U\ntype=L\n")
    run("udevadm", "settle", "--timeout=30")
    for part in (esp, root):
        require(Path(part).is_block_device() and run("lsblk", "-dnro", "PKNAME", part) == name,
                "Partition mapping changed")
    require(Path("/sys/class/block", name, "diskseq").read_text().strip() == disk["sequence"],
            "Disk replaced")
    run("mkfs.fat", "-F", "32", "-n", "MBEFI", esp)
    run("mkfs.ext4", "-q", "-L", "MBROOT", root)
    return esp, root


def configure(target, esp, root, user, password):
    def chroot(*args, **kwargs):
        return run("chroot", str(target), *args, **kwargs)

    def uuid(part):
        value = run("blkid", "-p", "-s", "UUID", "-o", "value", part)
        require(re.fullmatch("[0-9A-Fa-f-]+", value), "Missing filesystem UUID")
        return value

    root_id = uuid(root)
    (target/"etc/fstab").write_text(
        f"UUID={root_id} / ext4 defaults,errors=remount-ro 0 1\n"
        f"UUID={uuid(esp)} /boot/efi vfat umask=0077 0 2\n")
    for name in ("etc/initramfs-tools/scripts/init-bottom/magicbook-live",
                 "usr/lib/magicbook/live-shutdown", "etc/systemd/system/magicbook-install.service",
                 "etc/lightdm/lightdm.conf.d/80-magicbook.conf"):
        (target/name).unlink()
    (target/"etc/lightdm/lightdm.conf.d/80-installed.conf").write_text(
        "[Seat:*]\nuser-session=i3\nallow-guest=false\n")
    (target/"etc/default/grub").write_text(
        'GRUB_TIMEOUT=4\nGRUB_DISTRIBUTOR=MagicBook\nGRUB_DISABLE_OS_PROBER=true\n'
        'GRUB_CMDLINE_LINUX_DEFAULT="quiet"\n')
    (target/"etc/machine-id").write_text("")
    (target/"etc/resolv.conf").unlink(missing_ok=True)
    (target/"etc/resolv.conf").symlink_to("/run/NetworkManager/resolv.conf")
    chroot("usermod", "-l", user, "-d", "/home/"+user, "-m", "-aG", "sudo", "live")
    chroot("groupmod", "-n", user, "live")
    status = target/"home"/user/".config/i3status/config"
    status.write_text(status.read_text().replace("/home/live/", "/home/"+user+"/"))
    chroot("chpasswd", data=f"{user}:{password}\n")
    for filename in ("shadow-", "passwd-", "group-", "gshadow-"):
        (target/"etc"/filename).unlink(missing_ok=True)
    require("sudo" in chroot("id", "-nG", user).split() and
            chroot("passwd", "-S", user).split()[1] == "P" and
            chroot("passwd", "-S", "root").split()[1] == "L", "Account check failed")
    require(not (target/"home/live").exists(), "Live home still present")
    step("BOOTLOADER", "4/4   Building initramfs and installing UEFI GRUB...")
    chroot("update-initramfs", "-u", "-k", "all")
    chroot("grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi",
           "--bootloader-id=MagicBook", "--removable", "--no-nvram", "--recheck")
    chroot("update-grub")
    cfg = (target/"boot/grub/grub.cfg").read_text()
    require("root=UUID="+root_id in cfg and "boot=live" not in cfg and
            (target/"boot/efi/EFI/BOOT/BOOTX64.EFI").stat().st_size > 0, "Boot validation failed")
    require(not chroot("dpkg", "--audit"), "Incomplete package state")


def install(disk, user, password):
    step("PARTITION", "1/4   Writing GPT and creating filesystems...")
    esp, root = partition(disk)
    with contextlib.ExitStack() as stack:
        target = Path(tempfile.mkdtemp(prefix="target-", dir="/run"))
        stack.callback(target.rmdir)
        def mount(source, subdir="", *opts):
            dest = target/subdir
            dest.mkdir(exist_ok=True, parents=True)
            run("mount", *opts, source, str(dest))
            stack.callback(run, "umount", str(dest))
        mount(root)
        step("EXTRACT", "2/4   Unpacking the verified desktop. This can take several minutes.")
        run("unsquashfs", "-no-progress", "-processors", "2", "-strict-errors",
            "-f", "-d", str(target), str(MEDIA/"live/filesystem.squashfs"))
        mount(esp, "boot/efi")
        mount("/dev", "dev", "--bind")
        mount("/dev/pts", "dev/pts", "--bind")
        mount("proc", "proc", "-t", "proc")
        mount("sysfs", "sys", "-t", "sysfs")
        mount("tmpfs", "run", "-t", "tmpfs")
        step("ACCOUNT", "3/4   Configuring your administrator account and desktop...")
        configure(target, esp, root, user, password)
        run("sync", "-f", str(target))
        run("sync", "-f", str(target/"boot/efi"))


def main():
    guard()
    if not wait_for_power():
        return
    print("\033[2J\033[HMagicBook Linux  |  Install to disk  |  UEFI amd64\n")
    print("This replaces an entire disk. No dual boot, encryption or rollback.")
    print("Unplug other storage. Back up your data first. Ctrl+C cancels before erase.")
    print("Installed defaults: English, US keyboard, UTC, i3. Minimum disk: 16 GiB.")
    step("VERIFY", "Checking the installation medium...")
    sp.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=MEDIA, check=True)
    disks = inventory()
    if not disks:
        step("NO_DISK", "No eligible internal disk. USB, removable, busy or unidentified disks are excluded.")
        return
    for name, d in disks.items():
        print(f"  /dev/{name}   {d['size']/GIB:.1f} GiB   {d['model']}   serial {d['serial']}")
    step("SELECT", "Type the disk name without /dev/ or leave blank to cancel.")
    name = input("Disk: ")
    if name not in disks:
        return
    d = disks[name]
    print(run("lsblk", "-o", "NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS", "/dev/"+name))
    step("LOGIN", "Set up your account. Root stays locked.")
    user = user_input()
    step("PASSWORD", "Choose a unique password for login and sudo.")
    password = password_input()
    phrase = "ERASE " + name
    step("CONFIRM", f"FINAL WARNING   /dev/{name}   {d['model']}   {d['serial']}\n"
         "ALL data will be lost. 512 MiB EFI + remaining space ext4.\n"
         f"Type exactly {phrase} to install. Anything else cancels.")
    if input("> ") != phrase:
        return
    while True:
        guard()
        require(inventory().get(name) == d, "Disk identity or usage changed")
        if power_ready():
            break
        if not wait_for_power():
            return
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    install(d, user, password)
    return True


if __name__ == "__main__":
    # Never invoke a power action if launched manually on an installed OS.
    if os.geteuid() != 0 or UNIT not in Path("/proc/cmdline").read_text().split() or not os.isatty(0):
        raise SystemExit("Use the dedicated live installer menu entry")
    warnings.simplefilter("error", getpass.GetPassWarning)
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    try:
        if main():
            step("DONE", "Installation complete. Power off, remove the medium, then boot the disk.")
        else:
            step("CANCELLED", "Cancelled. No disk changes.")
    except (KeyboardInterrupt, EOFError):
        step("CANCELLED", "Cancelled before erase.")
    except Exception as error:
        step("ERROR", f"Installation stopped: {error}. Do not assume the target is bootable.")
    try:
        input("Press Enter to power off. ")
    finally:
        sp.run(["systemctl", "--no-block", "poweroff"], check=True)
