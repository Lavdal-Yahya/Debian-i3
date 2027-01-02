#!/usr/bin/python3
"""Resolve against isolated signed Debian indexes. Verify SHA256 before extraction."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import shutil
import time
import sys
from urllib.parse import unquote, urlsplit

work = Path(os.environ["W"]).resolve()
os.chdir(work)
wanted = {}
for group in ("build", "live"):
    for line in Path("logs", group + "-uris").read_text().splitlines():
        if not line.startswith("'"):
            continue
        url, name, size = line.split()[:3]
        url = url.strip("'")
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.netloc != "deb.debian.org"
                or not parts.path.startswith(("/debian/pool/", "/debian-security/pool/"))
                or Path(name).name != name or not name.endswith(".deb")):
            raise ValueError("Unexpected archive path")
        # The resolver may also propose replacing installed GRUB or BusyBox.
        # Only unpack build tools locally. No host APT transaction is executed.
        if group == "build" and name.split("_")[0] in {
            "grub-efi-amd64-signed", "grub-efi-amd64-unsigned", "grub-efi-amd64", "grub2-common"
        }:
            continue
        key = unquote(parts.path.split("/", 2)[2])
        record = wanted.setdefault(key, dict(url=url, name=name, size=int(size), group=group))
        if group == "live":
            record["group"] = "live"

for index in Path("state/lists").glob("*_Packages"):
    for row in index.read_text().split("\n\n"):
        if "\nFilename: " not in row:
            continue
        path = row.split("\nFilename: ", 1)[1].split("\n")[0]
        if path in wanted:
            wanted[path]["digest"] = row.split("\nSHA256: ")[1].split("\n")[0]
if not wanted or any("digest" not in item for item in wanted.values()):
    raise ValueError("Incomplete SHA256 index")
Path("index.json").write_text(json.dumps(wanted, indent=1))


def fetch(record):
    path = Path("downloads") / record["name"]
    # Optional local archive cache. Never trust a name or mutate the cache.
    if not path.exists() and os.environ.get("MB_DEB_CACHE"):
        cached = Path(os.environ["MB_DEB_CACHE"]) / path.name
        if cached.is_file() and not cached.is_symlink() and cached.stat().st_size == record["size"]:
            shutil.copyfile(cached, path)
    for attempt in range(9):
        if path.exists() and path.stat().st_size >= record["size"]:
            if hashlib.sha256(path.read_bytes()).hexdigest() == record["digest"]:
                return
            path.unlink()
        if attempt == 8:
            raise ValueError(f"Download or verification failed for {path.name}")
        result = sp.run(["curl", "-fLsS", "--proto", "=https", "--connect-timeout", "10",
                         "--speed-limit", "1024", "--speed-time", "20", "--max-time", "420",
                         "-C", "-", "-o", path, record["url"]])
        if result.returncode in (33, 36):
            path.unlink(missing_ok=True)
        if result.returncode:
            time.sleep(attempt + 1)


phase = sys.argv[1:]
if phase not in ([], ["--tools"], ["--live"]):
    raise SystemExit("Expected --tools or --live")
# The guest installer also needs several host image-building tools.
# The "live" classification sends these to the VM. Extract them locally too.
shared = ("liblightdm-gobject-1-0_", "libgtk-3-0t64_", "fonts-inter_", "squashfs-tools_", "grub-common_", "grub-efi-amd64-bin_", "dosfstools_")
tools = [r for r in wanted.values() if r["group"] == "build" or r["name"].startswith(shared)]
records = tools if phase == ["--tools"] else list(wanted.values())
with ThreadPoolExecutor(8) as pool:
    list(pool.map(fetch, records))
if phase != ["--live"]:
    for record in tools:
        sp.run(["dpkg-deb", "-x", Path("downloads") / record["name"], "tools"], check=True)
print(f"Verified {len(records)} archives")
