#!/usr/bin/python3
"""Copy authenticated package inputs onto a fresh virtual drive."""
import json
import hashlib
import os
from pathlib import Path
import shutil
import subprocess as sp
w = Path(os.environ["W"]).resolve()
stage = w/"staging"
for name in ("live-bottom", "live-shutdown", "magicbook-install.service"):
    shutil.copyfile(Path(__file__).with_name(name), stage/name)
(stage/"debs").mkdir()
(stage/"lists").mkdir()
for entry in json.loads((w/"index.json").read_text()).values():
    if entry["group"] == "live":
        src = w / "downloads" / entry["name"]
        assert hashlib.sha256(src.read_bytes()).hexdigest() == entry["digest"]
        os.link(src, stage/"debs"/src.name)
for src in (w/"state/lists").glob("*_*"):
    if src.is_file() and src.name.endswith(("_InRelease","_Packages")):
        shutil.copyfile(src,stage/"lists"/src.name)
shutil.copyfile(w/"sources.list",stage/"sources.list")
(stage/"packages").write_text("\n".join((w/"live.list").read_text().split())+"\n")
disk = w / "build.raw"
with disk.open("xb") as f:
    f.truncate(9 * 1024**3)
sp.run(["mkfs.ext4","-q","-m","0","-L","MB_BUILDER","-d",stage,disk],check=True)
