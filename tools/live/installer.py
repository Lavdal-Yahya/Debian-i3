#!/usr/bin/python3 -IB
"""Interactive offline installation, only from the dedicated live UEFI boot."""
from collections import Counter
import contextlib
import curses
import grp
import json
import os
from pathlib import Path
import pwd
import re
import signal
import subprocess as sp
import tempfile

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
        raise RuntimeError(f"{args[0]} failed (status {result.returncode})")
    return result.stdout.strip()


def step(code, message=None):
    if message:
        wizard.progress(message)
    # Progress only, never passwords or account details.
    with contextlib.suppress(OSError):
        if Path("/dev/ttyS0").is_char_device() and Path("/sys/class/dmi/id/sys_vendor").read_text().strip() == "QEMU":
            Path("/dev/ttyS0").write_text(f"MB_INSTALL {code}\n")


def readable(value, limit):
    # curses replaces non-ASCII and clips long lines. Never confirm a lossy ID.
    return (isinstance(value, str) and 0 < len(value) <= limit
            and value.isascii() and value.isprintable() and bool(value.strip()))


def eligible(disk, source):
    name = disk.get("name")
    if not readable(name, 16) or not DISK.fullmatch(name) or name == source:
        return False
    # virtio-blk can omit both MODEL and TRAN. Only allow this exception
    # for a named virtual disk with an explicit, verifiable serial.
    virtual = name.startswith("vd")
    transport = disk.get("tran")
    model = disk.get("model")
    return (disk.get("type") == "disk"
            and isinstance(disk.get("size"), int) and disk["size"] >= MINIMUM
            and all(disk.get(flag) is False for flag in ("ro", "rm", "hotplug"))
            and (transport in (None, "", "virtio") if virtual
                 else transport in ("ata", "sata", "sas", "nvme"))
            and (readable(model, 60) or (virtual and model in (None, "")))
            and readable(disk.get("serial"), 60)
            and isinstance(disk.get("mountpoints"), list) and not any(disk["mountpoints"]))


def candidates(rows, source):
    # Count even excluded disks so an attached duplicate cannot mask ambiguity.
    counts = Counter(row["serial"].strip().casefold() for row in rows
                     if row.get("type") == "disk" and isinstance(row.get("serial"), str))
    return [row for row in rows if eligible(row, source)
            and counts[row["serial"].strip().casefold()] == 1]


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
    for row in candidates(rows, parent):
        name = row["name"]
        dev = Path("/sys/class/block", name)
        nodes = [dev] + [p.parent for p in dev.glob("*/partition")]
        if any(n.name in swaps or (n/"dev").read_text().strip() in mounted
               or any((n/"holders").iterdir()) for n in nodes):
            continue
        if not (dev/"diskseq").exists():
            continue
        row["sequence"] = (dev/"diskseq").read_text().strip()
        if not row["sequence"].isdigit():
            continue
        row["path"] = str(dev.resolve())
        row["partitions"] = sorted((p.name, (p/"size").read_text()) for p in nodes)
        disks[name] = row
    return disks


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


def partition(disk):
    name = disk["name"]
    device = "/dev/" + name
    prefix = device + ("p" if name[-1].isdigit() else "")
    esp, root = prefix+"1", prefix+"2"
    require(Path("/sys/class/block", name, "diskseq").read_text().strip() == disk["sequence"],
            "Disk replaced before partitioning")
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


# Separate X displays keep the greeter's retained pixmap out of i3.
INSTALLED_SEAT = (
    "[Seat:*]\nuser-session=i3\ngreeter-session=risha-greeter\nallow-guest=false\n"
    "greeter-hide-users=false\ngreeter-show-manual-login=true\nxserver-share=false\n"
)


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
    (target/"etc/lightdm/lightdm.conf.d/80-installed.conf").write_text(INSTALLED_SEAT)
    (target/"etc/default/grub").write_text(
        'GRUB_TIMEOUT=4\nGRUB_DISTRIBUTOR=Risha\nGRUB_DISABLE_OS_PROBER=true\n'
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
           "--bootloader-id=Risha", "--removable", "--no-nvram", "--recheck")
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


ENTER = (10, 13, curses.KEY_ENTER)
BACK = 27


def valid_login(name):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,30}", name):
        return False
    for lookup in (pwd.getpwnam, grp.getgrnam):
        try:
            lookup(name)
            return False
        except KeyError:
            pass
    return True


def valid_password(value):
    return (8 <= len(value) <= 128 and value.isascii() and value.isprintable()
            and bool(value.strip()) and ":" not in value)


def model_label(disk):
    return disk.get("model") or "VirtIO (model unavailable)"


def disk_info(disk):
    return [f"/dev/{disk['name']}   {disk['size']/GIB:.1f} GiB",
            f"Model    {model_label(disk)}", f"Serial   {disk['serial']}"]


class Wizard:
    def __init__(self, screen):
        self.screen = screen
        self.writing = False
        curses.curs_set(0)
        curses.set_escdelay(120)
        if curses.has_colors():
            for n, (fg, bg) in enumerate(((6, 0), (0, 6), (3, 0), (7, 1)), 1):
                curses.init_pair(n, fg, bg)

    def line(self, y, text, style=0, x=4):
        text = re.sub(r"[^ -~]", "?", text)
        attr = curses.A_BOLD if style else 0
        if style and curses.has_colors():
            attr |= curses.color_pair(style)
        elif style in (2, 4):
            attr |= curses.A_REVERSE
        self.screen.addnstr(self.top+y, self.left+x, text, self.width-x-2, attr)

    def page(self, title, lines, hint="", danger=False):
        h, w = self.screen.getmaxyx()
        require(h >= 23 and w >= 76, "Use a console of at least 76 x 23")
        self.width = min(w, 90)
        self.left, self.top = (w-self.width)//2, (h-23)//2
        self.screen.erase()
        self.line(1, " MAGICBOOK LINUX     /     GUIDED INSTALLATION     /     UEFI ", 2)
        self.line(3, title, 4 if danger else 1)
        self.line(4, "-"*(self.width-8), 1)
        for i, text in enumerate(lines):
            self.line(6+i, text)
        self.line(20, "-"*(self.width-8), 1)
        self.line(21, hint, 1)

    def menu(self, title, lines, choices, *, back=None, danger=False):
        selected = 0
        while True:
            self.page(title, lines, "Arrows / Tab   Move     Enter   Select     Esc   Back", danger)
            if danger:
                for y in (5, 16):
                    self.line(y, "+"+"-"*(self.width-6)+"+", 3, x=2)
                for y in range(6, 16):
                    self.line(y, "|", 3, x=2)
                    self.screen.addch(self.top+y, self.left+self.width-3, "|")
            start = max(0, selected - 5)
            for i, label in enumerate(choices[start:start+6], start):
                focused = i == selected
                self.line(13+i-start, (">  " if focused else "   ")+label+"  ",
                          (4 if danger and i else 2) if focused else 0)
            if danger:
                self.line(18, "Press Esc to return without changing the disk.", 3)
            key = self.screen.getch()
            if key in ENTER:
                return selected
            if key == BACK and len(choices) > 1:
                return back
            if key in (curses.KEY_DOWN, curses.KEY_RIGHT, 9):
                selected = (selected+1) % len(choices)
            if key in (curses.KEY_UP, curses.KEY_LEFT, curses.KEY_BTAB):
                selected = (selected-1) % len(choices)

    def field(self, title, lines, label, secret=False, error="", value=""):
        while True:
            self.page(title, lines, "Enter   Continue     Backspace   Delete     Esc   Back")
            self.line(11, label, 1)
            shown = "*"*len(value) if secret else value
            self.line(13, "  "+shown[-55:]+"_  ", 2)
            self.line(16, error, 3)
            key = self.screen.getch()
            if key == BACK:
                return None
            if key in ENTER:
                return value
            if key in (8, 127, curses.KEY_BACKSPACE):
                value = value[:-1]
            elif key == 21:
                value = ""
            elif 32 <= key <= 126 and len(value) < 129:
                value += chr(key)

    def account(self):
        name, error = "", ""
        while True:
            step("LOGIN")
            name = self.field("02   Administrator account",
                              ["Choose a login for the desktop and sudo. Root stays locked.",
                               "Start with a lowercase letter. Use a-z, 0-9, _ or -."],
                              "Username", error=error, value=name)
            if name is None:
                return None
            if not valid_login(name):
                error = "Use an available login with 1 to 31 characters."
                continue
            error = ""
            while True:
                hints = [f"Administrator   {name}      Keyboard   US",
                         "Use 8 to 128 printable ASCII characters, excluding colon.",
                         "A longer, unique passphrase is recommended."]
                step("PASSWORD")
                password = self.field("02   Secure your account", hints, "Password", True, error)
                if password is None:
                    error = ""
                    break
                if not valid_password(password):
                    error = "Use 8-128 characters. Avoid colons and space-only passwords."
                    step("INVALID_PASSWORD")
                    continue
                repeat = self.field("02   Secure your account", hints, "Repeat password", True)
                if repeat is None:
                    error = ""
                    continue
                if repeat == password:
                    return name, password
                error = "Passwords did not match. Please enter both again."
                step("MISMATCH")

    def power(self):
        while not power_ready():
            step("POWER")
            if self.menu("Connect the charger",
                         ["AC power is unavailable. Your disk has not been changed.",
                          "Plug in the charger and choose Retry to check again."],
                         ["Retry", "Back"]) != 0:
                return False
        return True

    def confirm(self, disk):
        # Do not carry queued Enter presses or arrows into this dialog.
        curses.flushinp()
        step("CONFIRM")
        return self.menu(" ERASE THIS ENTIRE DISK? ", [
            *disk_info(disk), "", "All partitions, accounts and files on this disk will be lost.",
            "This cannot be undone. Verify the serial and your backup."],
            ["Cancel   /   Return to review", "Yes   /   Erase disk and install"],
            danger=True) == 1

    def progress(self, message):
        self.page("04   Installing MagicBook Linux",
                  [*disk_info(self.disk), "", message, "", "Keep power connected. Leave the USB inserted."],
                  "Installation in progress")
        self.screen.refresh()

    def choose(self):
        disks = list(inventory().values())
        if not disks:
            step("NO_DISK")
            result = self.menu("No eligible internal disks",
                ["USB, removable, mounted and busy disks are excluded.",
                 "Check the model, connection and unique serial number.",
                 "The minimum capacity is 16 GiB. No disk changes were made."],
                ["Scan again", "Power off"])
            return False if result == 1 else None
        step("SELECT")
        options = [f"{d['name']}  {d['size']/GIB:.1f} GiB  {model_label(d)[:18]}  ...{d['serial'][-8:]}"
                   for d in disks]
        result = self.menu("01   Choose an internal disk",
            ["This installer replaces the entire selected disk.",
             "No dual boot, encryption or rollback. Back up your data first.",
             "Disconnect other drives. Confirm the serial on the review page."],
            options+["Scan again", "Power off"])
        if result is None or result == len(disks):
            return None
        if result > len(disks):
            return False
        return disks[result]

    def run(self):
        guard()
        self.page("Checking installation media", ["Verifying the live image and installer..."])
        self.screen.refresh()
        step("VERIFY")
        sp.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=MEDIA, check=True,
               stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        while True:
            disk = self.choose()
            if disk is False:
                return False
            if not disk or not self.power():
                continue
            account = self.account()
            while account:
                user, password = account
                step("REVIEW")
                result = self.menu("03   Review your installation", [
                    *disk_info(disk), f"Administrator   {user}     Desktop   i3     Keyboard   US",
                    "New layout      512 MiB EFI  +  remaining space ext4",
                    "All existing partitions will be removed."],
                    ["Continue to confirmation", "View current partitions",
                     "Edit account", "Change disk", "Power off"])
                if result == 4:
                    return False
                if result in (None, 3):
                    break
                if result == 2:
                    account = self.account()
                    continue
                if result == 1:
                    rows = run("lsblk", "-ln", "-o", "NAME,SIZE,FSTYPE,LABEL", "/dev/"+disk["name"]).splitlines()
                    for start in range(0, len(rows), 9):
                        self.page("Current layout", [*disk_info(disk), "", "DEVICE     SIZE   TYPE   LABEL",
                                  *rows[start:start+9]], "Enter   Continue     Esc   Back")
                        if self.screen.getch() == BACK:
                            break
                    continue
                if not self.confirm(disk):
                    step("CANCELLED")
                    continue
                guard()
                if inventory().get(disk["name"]) != disk:
                    step("CHANGED")
                    self.menu("Disk changed", ["No data was written. Select the disk again."], ["Rescan"])
                    break
                if not power_ready():
                    self.power()
                    continue  # A power interruption invalidates consent.
                signal.signal(signal.SIGINT, signal.SIG_IGN)
                self.disk = disk
                self.writing = True
                install(disk, user, password)
                return True


def main(screen):
    global wizard
    wizard = Wizard(screen)
    while True:
        try:
            done = wizard.run()
        except (KeyboardInterrupt, EOFError):
            continue
        except Exception as error:
            step("ERROR")
            if wizard.writing:
                wizard.menu("Installation stopped", [str(error), "",
                            "Disk writes started. Do not assume this disk is bootable."], ["Power off"])
                return
            if wizard.menu("Could not start installation",
                           [str(error), "No disk changes were made."], ["Retry", "Power off"]) == 1:
                return
            continue
        if done:
            step("DONE")
            curses.flushinp()
            wizard.menu("Installation complete", ["Choose Power off, then remove the USB.",
                        "Start the laptop and sign in with your new account."], ["Power off"])
        return


if __name__ == "__main__":
    if os.geteuid() != 0 or UNIT not in Path("/proc/cmdline").read_text().split() or not os.isatty(0):
        raise SystemExit("Use the dedicated live installer menu entry")
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    if os.ttyname(0) != "/dev/tty1" or "boot=live" not in Path("/proc/cmdline").read_text().split():
        raise SystemExit("Use the installer console")
    curses.wrapper(main)
    sp.run(["systemctl", "--no-block", "poweroff"], check=True)
