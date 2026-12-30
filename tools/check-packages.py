#!/usr/bin/python3 -IB
"""Resolve installer previews in memory using local indexes and an empty dpkg status."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile

import apt
import apt_pkg


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("policy", ROOT / "lib/apt_policy.py")
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


def preview(profile, home):
    result = subprocess.check_output(
        [ROOT / "install.sh", "--" + profile, "--dry-run"],
        env=dict(os.environ, HOME=str(home)), text=True)
    prefix = "APT package plan: "
    plan, = [s[len(prefix):] for s in result.splitlines() if s.startswith(prefix)]
    return list(dict.fromkeys(plan.split()))


def check(work):
    home = work / "clean home"
    home.mkdir()
    status = work / "status"
    status.touch()
    for key, value in {
        "Dir::State::status": status,
        "Dir::State::extended_states": work / "extended_states",
        "Dir::Cache::pkgcache": "",
        "Dir::Cache::srcpkgcache": "",
        "APT::Install-Recommends": "true",
    }.items():
        apt_pkg.config.set(key, str(value))
    roots = set()
    for profile in ("desktop", "shell", "development", "all"):
        names = preview(profile, home)
        if profile == "all" and set(names) != roots:
            raise ValueError("Combined profile differs from the three individual plans")
        roots.update(names)
        with apt.Cache(memonly=True) as cache:
            if apt_pkg.config.find_file("Dir::State::status") != str(status) or cache["bash"].is_installed:
                raise RuntimeError("Expected an empty disposable dpkg status")
            records = policy.resolve(cache, names, apt_pkg)
            if any(not cache[name].marked_install for name in names):
                raise ValueError(f"{profile} dropped a requested package")
            print(f"{profile}: {len(names)} direct packages, {len(records)} including dependencies")
    if status.stat().st_size or any(home.iterdir()):
        raise RuntimeError("Preview wrote to the fixture")
    print("PASS cached plans only. No index refresh, downloads or package transactions.")


if __name__ == "__main__":
    if os.geteuid() == 0:
        raise SystemExit("Run as a normal user")
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp))
