#!/usr/bin/python3
"""Compare the ISO payload with staged inputs, the package registry and APT."""
import hashlib
import os
import json
import socket
from pathlib import Path
import subprocess as sp
import tempfile
import apt_pkg

work = Path(os.environ["W"]).resolve()
os.chdir(work)
if Path(os.environ["APT_CONFIG"]).resolve() != work/"apt.conf":
    raise RuntimeError("The build's isolated APT configuration is required")
apt_pkg.init()
if Path(apt_pkg.config.find_file("Dir::State::status")) != work/"state/status":
    raise RuntimeError("Unexpected package database")
cache = apt_pkg.Cache(None)
deps = apt_pkg.DepCache(cache)
with tempfile.TemporaryDirectory(dir=work) as folder:
    dest = Path(folder)/"cdrom"
    sp.run(["xorriso","-osirrox","on","-indev","magicbook.iso","-extract","/",dest],
           check=True, stdout=sp.DEVNULL)
    sp.run(["sha256sum","-c","SHA256SUMS"],check=True,cwd=dest)
    files = ["installer.py","live/vmlinuz","live/initrd.img","live/filesystem.squashfs","boot/grub/grub.cfg",
             "live/packages.tsv","live/build.json","EFI/BOOT/BOOTX64.EFI"]
    for name in ("theme.txt", "boot.png", "inter.pf2", "focus_c.png"):
        files.append("boot/grub/risha/"+name)
    files.append("boot/grub/ascii.pf2")
    for name in files:
        def digest(path):
            with path.open("rb") as f:
                return hashlib.file_digest(f,"sha256").digest()
        if digest(dest/name) != digest(Path("iso")/name):
            raise RuntimeError(f"Unexpected ISO file {name}")
    squash = dest/"live/filesystem.squashfs"
    def cat(path):
        return sp.check_output(["unsquashfs", "-cat", squash, path])
    manifest = dict(row.split("\t") for row in (dest/"live/packages.tsv").read_text().splitlines())
    installed = {}
    for block in cat("var/lib/dpkg/status").decode().split("\n\n"):
        if not block.strip():
            continue
        fields = dict(line.split(": ",1) for line in block.splitlines()
                      if not line.startswith(" ") and ": " in line)
        if fields["Status"] != "install ok installed":
            raise RuntimeError(f"Unexpected dpkg state for {fields['Package']}")
        installed[fields["Package"]] = fields["Version"]
    if installed != {key.split(":")[0]: val for key,val in manifest.items()}:
        raise RuntimeError("ISO manifest does not match dpkg status")
    info = json.loads(Path("build.json").read_text())
    if cat("usr/share/magicbook/build.json") != Path("build.json").read_bytes():
        raise RuntimeError("Mismatched build identity")
    # The product token and configured guest hostname can also be the
    # builder's hostname. Check the guest identity separately in that case.
    if cat("etc/hostname") != b"magicbook\n":
        raise RuntimeError("Unexpected guest hostname")
    markers = {str(work), str(Path.home()), Path("/etc/machine-id").read_text().strip()}
    for token in (socket.gethostname(), Path.home().name):
        if token != "magicbook" and len(token) > 4:
            markers.add(token)

    def verify_file(item, path):
        payload = cat(str(path))
        if payload != item.read_bytes():
            raise RuntimeError(f"Wrong payload: {item.name}")
        if any(marker and marker.encode() in payload for marker in markers):
            raise RuntimeError(f"Private build identity in {item.name}")

    verify_file(work/"staging/magicbook-install.service", Path("etc/systemd/system/magicbook-install.service"))
    verify_file(work/"staging/magicbook-picom", Path("usr/local/bin/magicbook-picom"))
    if cat("etc/firefox-esr/magicbook.js").strip() != b'pref("media.av1.enabled", false);':
        raise RuntimeError("Unexpected Firefox AV1 default")
    if "xwallpaper" in installed or not {"fonts-inter", "fonts-jetbrains-mono"} <= installed.keys():
        raise RuntimeError("Unexpected desktop package set")
    greeter = work/"staging/greeter"
    verify_file(greeter/"risha-greeter", Path("usr/libexec/risha-greeter"))
    verify_file(greeter/"risha-greeter.desktop", Path("usr/share/xgreeters/risha-greeter.desktop"))
    verify_file(greeter/"feather.png", Path("usr/share/risha/feather.png"))
    art = work/"staging/branding"
    verify_file(art/"gtk.css", Path("usr/share/themes/Risha/gtk-3.0/gtk.css"))
    verify_file(art/"NotoKufiArabic.ttf", Path("usr/local/share/fonts/risha/NotoKufiArabic.ttf"))
    verify_file(art/"Kufi-LICENSE", Path("usr/local/share/doc/risha/Kufi-LICENSE"))
    for name in ("greeter.png", "lock.png"):
        verify_file(art/name, Path("usr/share/backgrounds/risha")/name)
    verify_file(art/"greeter.conf", Path("usr/share/lightdm/lightdm-gtk-greeter.conf.d/90-risha.conf"))
    verify_file(art/"grub.cfg", Path("etc/default/grub.d/90-risha.cfg"))
    for item in (art/"grub").iterdir():
        verify_file(item, Path("usr/share/grub/themes/risha")/item.name)
        if item.read_bytes() != (dest/"boot/grub/risha"/item.name).read_bytes():
            raise RuntimeError("GRUB artwork differs between live and installed menus")
    profile = work/"staging/profile"
    for item in profile.rglob("*"):
        if item.is_file():
            verify_file(item, Path("home/live")/item.relative_to(profile))
    for package, expected in info["packages"].items():
        if installed.get(package) != expected:
            raise RuntimeError(f"Wrong local package version: {package}")
        root = work/package
        for item in (root/"usr").rglob("*"):
            if item.is_file():
                verify_file(item, item.relative_to(root))
    for name, version in installed.items():
        if name in info["packages"]:
            continue
        candidate = deps.get_candidate_ver(cache[name])
        if candidate is None or version != candidate.ver_str:
            raise RuntimeError(f"{name} {version} differs from selected Debian candidate")
    if cat("etc/machine-id") or b"live:x:1000:1000:" not in cat("etc/passwd"):
        raise RuntimeError("Unexpected live identity")
    names = sp.check_output(["unsquashfs","-ls",squash],text=True).splitlines()
    for entry in names:
        path = entry.removeprefix("squashfs-root/")
        if path.endswith(("/risha-display", "/vanes-dark-1920x1080.png")):
            raise RuntimeError("Wallpaper automation leaked into image")
        if (path.startswith("home/") and path.split("/")[1] != "live"
                or path.startswith(("root/.ssh/","etc/ssh/ssh_host_","build/","home/live/.ssh/"))
                or Path(path).name in {".bash_history", ".zsh_history", "random-seed"}):
            raise RuntimeError("Unexpected private or build state in the filesystem")
    print(f"Verified {len(installed)-len(info["packages"])} Debian candidates, local package payloads, package states and live identity")
