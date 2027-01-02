#!/usr/bin/python3 -IB
"""Create and exercise a local source archive from a clean Git commit."""
import argparse
import gzip
import hashlib
import importlib.util
import io
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("scanner", ROOT / "lib/scan.py")
scanner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scanner)

# Text sources plus these exact reviewed artwork/font inputs only.
BINARY_INPUTS = {
    "tools/live/branding/feather.png": "f8cf33fadf7502565532e2d0af336138f53f7c51272644bd5e459c7cabb490ec",
    "tools/live/branding/lock.png": "da00cf6a5b521294bb38c63d29296a9951864d0dc5212ff4055f6d44ae64fb99",
    "tools/live/branding/NotoKufiArabic.ttf": "494f6b61469d7a02a2d63f0fc4930bb007388d8cfe551de5eb98354e100889f3",
}
AREAS = {"configs", "lib", "rust", "scripts", "tests", "tools"}
REQUIRED = {"install.sh", "verify.sh", "tests/run.sh", "lib/desktop-files",
            "rust/Cargo.toml", "rust/Cargo.lock", "rust/files/Cargo.toml",
            "rust/files/Cargo.lock", "tools/release.py", "tools/check-packages.py"}


def git(*args):
    return subprocess.check_output(["git", "-C", ROOT, *args])


def validate_path(name):
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or ".." in path.parts or str(path) != name
            or not name.isprintable() or scanner.FORBIDDEN.search(name)
            or set(path.parts) & {"target", "__pycache__", ".git", "node_modules"}
            or path.name.endswith((".bak", ".log", ".tmp", ".pyc", ".backup", "~"))
            or ".backup-" in path.name
            or (len(path.parts) > 1 and path.parts[0] not in AREAS)
            or (len(path.parts) == 1 and name != ".gitignore" and path.suffix not in {".md", ".sh"})):
        raise ValueError(f"Review excluded source path: {name!r}")


def snapshot(commit):
    # Read the commit itself. Never walk the checkout for archive payloads.
    entries = {}
    for row in git("ls-tree", "-rz", commit).split(b"\0"):
        if not row:
            continue
        meta, name = row.decode().split("\t", 1)
        mode, kind, oid = meta.split()
        validate_path(name)
        if mode not in ("100644", "100755") or kind != "blob":
            raise ValueError(f"Only regular files are supported: {name}")
        entries[name] = (mode, oid)
    missing = (REQUIRED | BINARY_INPUTS.keys()) - entries.keys()
    if missing:
        raise ValueError(f"Missing source files: {sorted(missing)}")
    return entries


def make_archive(commit, entries):
    # Fix order, timestamp, ownership, compression header and permission bits.
    epoch = int(git("show", "-s", "--format=%ct", commit))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, (mode, oid) in sorted(entries.items()):
            data = git("cat-file", "blob", oid)
            if name in BINARY_INPUTS:
                if hashlib.sha256(data).hexdigest() != BINARY_INPUTS[name]:
                    raise ValueError(f"Changed artwork or font: {name}")
            elif "\x00" in data.decode("utf-8"):
                raise ValueError(f"Binary file refused: {name}")
            item = tarfile.TarInfo(f"magicbook-{commit[:12]}/{name}")
            item.size = len(data)
            item.mtime = epoch
            item.mode = int(mode[-3:], 8)
            archive.addfile(item, io.BytesIO(data))
    return gzip.compress(buf.getvalue(), compresslevel=9, mtime=0)


def validate_export(root, entries):
    paths = {p.relative_to(root).as_posix() for p in root.rglob("*") if not p.is_dir()}
    if paths != set(entries):
        raise ValueError("Extracted files differ from the Git snapshot")
    errors = scanner.scan(root, exported=True)
    if errors:
        raise ValueError("\n".join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory outside the checkout")
    args = parser.parse_args()
    dest = args.output.resolve()
    if dest.is_relative_to(ROOT) or dest.exists() or not dest.parent.is_dir():
        parser.error("Choose a new directory outside the checkout with an existing parent")
    if not (ROOT / ".git").exists() or git("status", "--porcelain", "--untracked-files=all"):
        parser.error("A clean Git checkout is required, including the index and untracked files")
    commit = git("rev-parse", "HEAD").decode().strip()
    name = f"magicbook-{commit[:12]}"
    entries = snapshot(commit)
    data = make_archive(commit, entries)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / name
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            archive.extractall(tmp, filter="data")
        validate_export(root, entries)
        subprocess.run(["bash", "tests/run.sh"], cwd=root, check=True)
    digest = hashlib.sha256(data).hexdigest()
    dest.mkdir(mode=0o700)
    archive = dest / (name + ".tar.gz")
    archive.write_bytes(data)
    (dest / "SHA256SUMS").write_text(f"{digest}  {archive.name}\n")
    (dest / "COMMIT").write_text(commit + "\n")
    print(f"Verified {len(entries)} files from {commit}\n{archive}\nSHA256 {digest}")


if __name__ == "__main__":
    main()
