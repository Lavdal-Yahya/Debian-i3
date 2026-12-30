#!/usr/bin/python3
"""Identify a private build using the committed manifests and release series."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tomllib

root = Path(__file__).resolve().parents[2]


def identity(commit, height, date):
    series = (root / "tools/live/series").read_text().strip()
    if not re.fullmatch(r"[1-9][0-9]*", series) or not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError("Invalid release series or revision")
    versions = {}
    for package, folder in [("magicbook-core", "rust"), ("magicbook-files", "rust/files")]:
        with (root / folder / "Cargo.toml").open("rb") as f:
            version = tomllib.load(f)["package"]["version"]
        versions[package] = f"{version}~live{series}+git{height}.{commit[:12]}"
    return dict(name="MagicBook Linux", version=versions["magicbook-core"].split("+")[0].replace("~", "-"),
                date=date, commit=commit, base="Debian 13 (trixie)", packages=versions)


if __name__ == "__main__":
    info = identity(os.environ["REVISION"], int(os.environ["HEIGHT"]),
                    datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    Path("build.json").write_text(json.dumps(info, sort_keys=True, indent=2) + "\n")
    for version in info["packages"].values():
        sp.run(["dpkg", "--validate-version", version], check=True)
