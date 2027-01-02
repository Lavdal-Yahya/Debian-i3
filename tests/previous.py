"""Upgrade preflight. No APT transactions, package installation or disk writes outside temp."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess as sp
import sys
import tempfile

tools = Path(__file__).resolve().parents[1]/"tools/live"
stage = runpy.run_path(str(tools/"previous.py"))["stage"]
identity = runpy.run_path(str(tools/"identity.py"))["identity"]
candidate = identity("a"*40, 100, "test")


def check(core=None, files=None, *, reject=None, info=candidate):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work/"build.json").write_text(json.dumps(info))
        (work/"staging").mkdir()
        dest = work/"staging/previous"
        try:
            stage(work, core, files)
        except ValueError as exc:
            assert reject and reject in str(exc), exc
            assert not dest.exists()
            return
        assert not reject, f"expected rejection for {reject}"
        assert dest.exists() == bool(core)
        for name, source in (("core", core), ("files", files)):
            output = dest/f"magicbook-{name}.deb"
            assert output.exists() == bool(source)
            if source:
                assert output.read_bytes() == source.read_bytes()


check()
check(files=Path(__file__), reject="requires")
check(Path(__file__), reject="Unrecognized")
print("PASS clean install, unpaired Files and unknown upgrade input")

if len(sys.argv) == 2:
    archive = Path(sys.argv[1]).resolve()
    releases = {}
    for n in range(1, 6):
        folder = archive/(f"live{n}" if n >= 4 else f"audit/iso/0.1.0-live{n}")
        core, = folder.glob("magicbook-core_*.deb")
        check(core)
        if n >= 4:
            files, = folder.glob("magicbook-files_*.deb")
            releases[n] = core, files
            sums = (folder/"SHA256SUMS").read_text().splitlines()
            metadata = json.loads((folder/"build.json").read_text())
            for package, deb in (("magicbook-core", core), ("magicbook-files", files)):
                assert f"{hashlib.sha256(deb.read_bytes()).hexdigest()}  {deb.name}" in sums
                for field, expected in (("Package", package), ("Architecture", "amd64"),
                                        ("Version", metadata["packages"][package])):
                    assert sp.check_output(["dpkg-deb", "-f", deb, field], text=True).strip() == expected
            check(core, files)
            check(core, files, reject="Expected an older", info=metadata)
    check(releases[4][0], releases[5][1], reject="different releases")
    check(*reversed(releases[5]), reject="Unrecognized")
    check(*releases[5], reject="Expected an older", info=json.loads((archive/"live4/build.json").read_text()))
    with tempfile.TemporaryDirectory() as tmp:
        altered = Path(tmp)/"altered.deb"
        altered.write_bytes(releases[5][1].read_bytes()+b"x")
        check(releases[5][0], altered, reject="Unrecognized")
    print("PASS archived cores 1–5, Live4/5 pairs, altered bytes, wrong package, mixed releases and version order")
elif len(sys.argv) > 2:
    raise SystemExit("Expected at most one archive root")
