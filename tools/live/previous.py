#!/usr/bin/python3 -IB
"""Stage only reviewed upgrade inputs. Never install packages on the host."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

# Historical archive digests, keyed by package and integrated system series.
# Live5.1 updated the installer and boot menu only. Its packages are Live5.
REVIEWED = {
    "magicbook-core": {
        1: "043fb676c4dd97ebed72042a25083baa316d200059909a0e2928ddbfa4ef435f",
        2: "0fd508b08cfa79ab0e4311c4ee19ec71bf2cae863492f9fa6e6e5ad5d04db7a7",
        3: "9c12fdd1b831931774ffc7ef4a8cb7cff301548e0f5295956e0fa92cf969d758",
        4: "68084a8d5128b734573b853b6fb55b9355962ba41d925aa13f79074cfc93e34a",
        5: "00aae1fd67bc8e9f676f246f0e36a35c85eab1c455aa39aa7195fd74f6be8b7b",
    },
    "magicbook-files": {
        4: "352ec3d64b4a5db0be37ac5e80d17a97256d6e59de622196af2b9e4998578f1e",
        5: "3508e281b78aea4251e8544ebf12bffb3264351f6b8320ef6a052162d855dc6a",
    },
}


def stage(work, core, files):
    if not core:
        if files:
            raise ValueError("MB_PREVIOUS_FILES requires MB_PREVIOUS_CORE")
        return
    versions = json.loads((work/"build.json").read_text())["packages"]
    # Do not expose a partial pair in staging if any check fails.
    with tempfile.TemporaryDirectory(dir=work) as temp:
        previous = Path(temp)/"previous"
        previous.mkdir()
        verify(previous, core, files, versions)
        previous.rename(work/"staging/previous")


def verify(previous, core, files, versions):
    series = None
    for name, source in (("magicbook-core", core), ("magicbook-files", files)):
        if not source:
            continue
        if not Path(source).is_file():
            raise ValueError(f"Expected a regular file for {name}")
        dest = previous/(name+".deb")
        shutil.copyfile(source, dest)
        with dest.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        current = next((n for n, sha in REVIEWED[name].items() if sha == digest), None)
        if current is None:
            raise ValueError(f"Unrecognized previous {name}")
        if series is not None and current != series:
            raise ValueError("Previous packages belong to different releases")
        series = current
        old = sp.check_output(["dpkg-deb", "-f", dest, "Version"], text=True).strip()
        if sp.run(["dpkg", "--compare-versions", old, "lt", versions[name]]).returncode:
            raise ValueError(f"Expected an older {name} than {versions[name]}")
        print(f"Verified upgrade input {name} {old} -> {versions[name]}")


if __name__ == "__main__":
    stage(Path.cwd(), os.getenv("MB_PREVIOUS_CORE"), os.getenv("MB_PREVIOUS_FILES"))
