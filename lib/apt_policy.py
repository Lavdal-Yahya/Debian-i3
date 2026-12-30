#!/usr/bin/python3
"""Official Debian transaction boundary. Importing this module has no side effects.

Only --install (called explicitly by the real installer) creates state, refreshes
isolated indexes, downloads, or installs. --diagnose is local and read-only.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

SUITES = {"trixie", "trixie-updates", "trixie-security"}
FORBIDDEN_PACKAGES = {"docker.io", "docker-ce", "docker-ce-cli", "docker-compose",
                      "docker-compose-plugin", "docker-buildx-plugin", "containerd", "containerd.io",
                      "lazydocker", "lazyssh", "codex", "fzf-tab", "zsh-completions"}
KEY_NAMES = ("trixie-automatic", "trixie-security-automatic", "trixie-stable")


def trusted_origin(origin):
    return (origin.get("trusted") is True
            and origin.get("origin") == "Debian"
            and origin.get("codename") in SUITES
            and origin.get("label") in {"Debian", "Debian-Security"}
            and origin.get("site") in {"deb.debian.org", "security.debian.org"})


def validate_plan(records):
    """Check every selected package, including unchanged dependency providers."""
    if not records:
        raise ValueError("Empty dependency plan")
    for record in records:
        if record["name"].split(":", 1)[0] in FORBIDDEN_PACKAGES:
            raise ValueError(f"Optional tool refused in automatic plan: {record['name']}")
        if record.get("remove") or record.get("downgrade"):
            raise ValueError(f"Removal/downgrade refused: {record['name']}")
        if not any(trusted_origin(o) for o in record.get("origins", [])):
            raise ValueError(f"No trusted Trixie origin: {record['name']}")


def official_keys(directory=Path("/usr/share/keyrings")):
    keys = []
    for name in KEY_NAMES:
        # Trixie ships .pgp files and compatibility .gpg symlinks.
        path = directory / f"debian-archive-{name}.pgp"
        if not path.exists():
            path = directory / f"debian-archive-{name}.gpg"
        resolved = path.resolve(strict=True)
        info = resolved.stat()
        if (resolved.parent != directory.resolve() or not stat.S_ISREG(info.st_mode)
                or info.st_uid != 0 or info.st_mode & 0o022 or info.st_size == 0):
            raise ValueError(f"Unsafe Debian archive key: {path}")
        keys.append(resolved)
    return keys


def configuration(work):
    """Isolate indexes and policy, but retain dpkg status and APT install reasons.

    APT writes auto-installed flags during commit. Discarding extended_states
    with the scratch indexes leaves transitive dependencies marked manual.
    """
    return f'''
Dir::Etc::parts "{work}/empty";
Dir::Etc::main "/dev/null";
Dir::Etc::sourcelist "{work}/debian.sources";
Dir::Etc::sourceparts "{work}/empty";
Dir::Etc::preferences "{work}/preferences";
Dir::Etc::preferencesparts "{work}/empty";
Dir::Etc::trusted "{work}/keys.gpg";
Dir::Etc::trustedparts "{work}/empty";
Dir::Etc::netrc "/dev/null";
Dir::Etc::netrcparts "{work}/empty";
Dir::State "{work}/state";
Dir::State::status "/var/lib/dpkg/status";
Dir::State::extended_states "/var/lib/apt/extended_states";
Dir::Cache "{work}/cache";
Dir::Cache::pkgcache "";
Dir::Cache::srcpkgcache "";
Dir::Log "{work}/log";
APT::Sandbox::User "root";
APT::Install-Recommends "true";
APT::Get::AllowUnauthenticated "false";
APT::Get::allow-Downgrades "false";
APT::Get::allow-Remove-Essential "false";
APT::Get::allow-Change-Held-Packages "false";
Acquire::AllowInsecureRepositories "false";
Acquire::AllowDowngradeToInsecureRepositories "false";
Acquire::Check-Valid-Until "true";
Acquire::Check-Date "true";
APT::Update::Error-Mode "any";
'''


def prepare(work, keys):
    for directory in ("empty", "state/lists/partial", "cache/archives/partial", "log"):
        (work / directory).mkdir(parents=True, exist_ok=True)
    (work / "apt.conf").write_text(configuration(work))
    (work / "keys.gpg").write_bytes(b"".join(p.read_bytes() for p in keys))
    (work / "preferences").write_text("Package: *\nPin: release o=Debian\nPin-Priority: 990\n")
    (work / "debian.sources").write_text(f'''Types: deb
URIs: https://deb.debian.org/debian
Suites: trixie trixie-updates
Components: main contrib non-free non-free-firmware
Signed-By: {work}/keys.gpg

Types: deb
URIs: https://deb.debian.org/debian-security
Suites: trixie-security
Components: main contrib non-free non-free-firmware
Signed-By: {work}/keys.gpg
''')


def resolve(cache, names, apt_pkg):
    for name in names:
        if name not in cache or cache[name].candidate is None:
            raise ValueError(f"No official candidate for {name}")
        cache[name].mark_install(auto_fix=True, from_user=True)
    if cache.broken_count:
        raise ValueError("Unresolved dependencies")
    records = {}

    def add(package, version):
        origins = [dict(trusted=o.trusted, origin=o.origin, codename=o.codename,
                        label=o.label, site=o.site) for o in version.origins]
        records[package.fullname] = dict(
            name=package.fullname, version=version.version, origins=origins,
            remove=package.marked_delete,
            downgrade=bool(package.installed and apt_pkg.version_compare(
                version.version, package.installed.version) < 0))

    # All changes must be covered, even solver-added packages outside the roots.
    for package in cache.get_changes():
        if package.marked_delete:
            raise ValueError(f"Unexpected removal: {package.fullname}")
        if package.is_installed and package._pkg.selected_state == apt_pkg.SELSTATE_HOLD:
            raise ValueError(f"Held package change: {package.fullname}")
        add(package, package.candidate)

    visited = set()

    def walk(version):
        key = (version.package.fullname, version.version)
        if key in visited:
            return
        visited.add(key)
        add(version.package, version)
        # Validate actual selected providers of dependencies, including those
        # already installed. An installed-only (unproven) dependency fails closed.
        for group in version.get_dependencies("PreDepends", "Depends", "Recommends"):
            selected = []
            for alternative in group.or_dependencies:
                for target in alternative.target_versions:
                    package = target.package
                    actual = (package.candidate if package.marked_install or package.marked_upgrade
                              or package.marked_reinstall or package.marked_downgrade
                              else package.installed)
                    if actual and actual.version == target.version and not package.marked_delete:
                        selected.append(target)
            if not selected:
                if group.rawtype == "Recommends":
                    continue  # APT recommendations are optional, unlike Depends.
                raise ValueError(f"Unproven dependency of {version.package.fullname}: {group}")
            # Any chosen installed alternative suffices. Prefer an officially
            # published provider; otherwise validation will reject the first.
            target = next((v for v in selected if any(trusted_origin(dict(
                trusted=o.trusted, origin=o.origin, codename=o.codename,
                label=o.label, site=o.site)) for o in v.origins)), selected[0])
            walk(target)

    for name in names:
        walk(cache[name].candidate)
    for package in cache.get_changes():
        walk(package.candidate)
    validate_plan(list(records.values()))
    return sorted(records.values(), key=lambda r: r["name"])


def worker(names):
    # This branch is never used by tests or diagnostics.
    import apt
    import apt_pkg
    subprocess.run(["/usr/bin/apt-get", "update"], check=True)
    # Hold the dpkg frontend lock across resolution, audit, and commit.
    with apt_pkg.SystemLock():
        cache = apt.Cache()
        records = resolve(cache, names, apt_pkg)
        print(json.dumps(records, indent=2), flush=True)
        print("Validated full dependency plan; APT will authenticate artifact hashes.", flush=True)
        if not cache.commit(allow_unauthenticated=False):
            raise RuntimeError("APT commit failed; inspect dpkg state before retrying")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("--diagnose", "--install", "--worker"))
    parser.add_argument("packages", nargs="*")
    # Explicit modes begin with -- but are positional to keep the CLI small.
    args = parser.parse_args(["--", *sys.argv[1:]])
    if args.mode == "--diagnose":
        keys = official_keys()
        if importlib.util.find_spec("apt") is None:
            raise ValueError("python3-apt prerequisite missing; install from Debian manually")
        print("[PASS] Debian Trixie archive keys and python3-apt available")
        print("Allowed suites: " + ", ".join(sorted(SUITES)))
        print("Keys: " + ", ".join(map(str, keys)))
        print("[UNTESTED] No metadata fetched or authenticated in this read-only diagnostic.")
        return
    if os.geteuid() != 0:
        raise ValueError("Real APT transactions require root via the installer")
    if not args.packages or any(not __import__('re').fullmatch(r"[a-z0-9][a-z0-9+.-]*", n)
                                for n in args.packages):
        raise ValueError("Invalid package list")
    if args.mode == "--worker":
        # Require the private root-owned config generated by this process family.
        config = Path(os.environ.get("APT_CONFIG", "/nonexistent"))
        info = config.stat()
        if info.st_uid != 0 or info.st_mode & 0o022 or config.parent.stat().st_mode & 0o077:
            raise ValueError("Unsafe isolated APT configuration")
        worker(args.packages)
        return
    keys = official_keys()
    if importlib.util.find_spec("apt") is None:
        raise ValueError("python3-apt prerequisite missing")
    with tempfile.TemporaryDirectory(prefix="magicbook-apt-", dir="/tmp") as directory:
        work = Path(directory)
        prepare(work, keys)
        environment = dict(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LC_ALL="C",
                           HOME=str(work), TMPDIR=str(work), APT_CONFIG=str(work / "apt.conf"))
        subprocess.run(["/usr/bin/python3", "-B", str(Path(__file__).resolve()),
                        "--worker", *args.packages], env=environment, check=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, SystemError, ImportError, subprocess.CalledProcessError) as error:
        print(f"APT policy FAILED: {error}", file=sys.stderr)
        sys.exit(1)
