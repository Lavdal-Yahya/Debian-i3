"""Test a built CLI with a disposable HOME. Never execute a real control."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
binary = Path(sys.argv[1]).resolve()


def invoke(*args, codes=(0,)):
    proc = subprocess.run([binary, *args], env=env, text=True, capture_output=True, timeout=12)
    assert proc.returncode in codes, (args, proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout


def report(*args, codes=(0,)):
    out = invoke(*args, "--json", codes=codes)
    assert str(home) not in out
    data = json.loads(out)
    assert data["schema"] == 1 and data["command"] == args[0]
    for level, field in [("warn", "warnings"), ("fail", "errors")]:
        assert data[field] == sum(row["level"] == level for row in data["items"])
    return data["items"]


def drift():
    rows = report("drift", codes=(0, 1))
    # The two real /etc files may legitimately be absent on a build host.
    assert len(rows) == len(manifest) + 2
    return {row["key"]: row for row in rows if row["key"] in manifest}


with tempfile.TemporaryDirectory() as fixture:
    home = Path(fixture) / 'test "home" with \\ spaces'
    env = dict(os.environ, HOME=str(home), DISPLAY="", XDG_CONFIG_HOME=str(home / ".config"))
    manifest = (root / "lib/desktop-files").read_text().splitlines()
    for entry in manifest:
        kind, name = entry.split("/", 1)
        dest = home / (".local/bin" if kind == "scripts" else ".config") / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        text = (root / entry).read_text()
        if entry == "configs/i3status/config":
            text = text.replace("__HOME__", str(home).replace("\\", "\\\\").replace('"', '\\"'))
        dest.write_text(text)
        dest.chmod(0o755 if kind == "scripts" else 0o644)
    assert all(row["level"] == "ok" for row in drift().values())
    check = report("check", codes=(0, 1))
    assert any(r["level"] == "warn" and r["detail"] == "MagicBook Files shortcut unavailable"
               for r in check)
    override = home / ".config/autostart/picom.desktop"
    override.parent.mkdir()
    override.write_text("[Desktop Entry]\nExec=picom\nHidden=true\n")
    assert any("picom has no detected" in row["detail"] for row in report("check", codes=(0, 1)))
    override.unlink()
    invoke("center", "unexpected", codes=(2,))
    assert all(row["section"] == "system" for row in report("status", "system"))
    assert all(row["level"] == "warn" for row in report("status", "display"))
    print("PASS schema, counters, quoted HOME, templating and offline display")
    for args in (["awake", "toggle"], ["display", "apply"], ["audio", "set", "0"],
                 ["audio", "mute"], ["audio", "unmute"], ["brightness", "set", "1"]):
        assert "No changes" in invoke(*args, "--dry-run")
    for args in (["brightness", "set", "0"], ["audio", "set", "101"],
                 ["awake", "toggle", "extra"], ["display", "apply", "--yes"],
                 ["status", "bogus"], ["check", "unexpected"], ["doctor", "--apply"]):
        invoke(*args, codes=(2,))
    assert "No X display" in invoke("display", "apply", "--dry-run")
    assert not (home / ".cache").exists()
    print("PASS dry-run and unexpected argument refusal")
    script = home / ".local/bin/monitor-setup"
    backup = script.with_suffix(".original")
    script.rename(backup)
    assert drift()["scripts/monitor-setup"]["detail"] == "missing"
    script.symlink_to(backup)
    assert drift()["scripts/monitor-setup"]["level"] == "fail"
    invoke("display", "apply", "--dry-run", codes=(1,))
    script.unlink()
    script.write_text("#!/bin/sh\ntouch \"$HOME/unexpected\"\n")
    script.chmod(0o755)
    assert drift()["scripts/monitor-setup"]["detail"] == "changed since build"
    invoke("display", "apply", "--dry-run", codes=(1,))
    assert not (home / "unexpected").exists()
    script.chmod(0o644)
    assert "execute" in drift()["scripts/monitor-setup"]["detail"]
    print("PASS missing, redirected, locally changed and nonexecutable helper detection")
