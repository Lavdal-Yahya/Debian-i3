"""Opt-in TLP 40/80 profile for a Huawei WMI laptop. No general power changes."""
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time

PROFILE = Path("/etc/tlp.d/90-magicbook-charge.conf")
WMI = Path("/sys/devices/platform/huawei-wmi/charge_control_thresholds")
BATTERY = Path("/sys/class/power_supply/BAT1")
POLICY = {"START_CHARGE_THRESH_BAT0": 40, "STOP_CHARGE_THRESH_BAT0": 80,
          "RESTORE_THRESHOLDS_ON_BAT": 1}
CONTENT = ("# Huawei WMI uses BAT0 settings for all batteries, including BAT1.\n"
           + "".join(f"{key}={value}\n" for key, value in POLICY.items()))


def command(*args):
    return subprocess.check_output(args, text=True, timeout=12, cwd="/",
                                   env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})


def values():
    raw = WMI.read_text().split()
    pair = tuple(int(v) for v in raw)
    if len(pair) != 2:
        raise RuntimeError("Malformed Huawei WMI readback")
    return pair


def verify(pair):
    for _ in range(8):
        sysfs = tuple(int((BATTERY / f"charge_control_{field}_threshold").read_text())
                      for field in ("start", "end"))
        if values() == sysfs == pair:
            return
        time.sleep(0.25)
    raise RuntimeError(f"Expected {pair}, got battery {sysfs} and WMI {values()}")


def publish():
    # Never replace a pre-existing file, including a dangling symlink.
    with tempfile.NamedTemporaryFile(dir=PROFILE.parent, mode="w") as f:
        f.write(CONTENT)
        f.flush()
        os.fchmod(f.fileno(), 0o644)
        os.fsync(f.fileno())
        os.link(f.name, PROFILE)


def setcharge(*limits):
    print(command("/usr/sbin/tlp", "setcharge", *map(str, limits), "BAT1").strip())


def apply():
    old = values()
    if not 0 <= old[0] <= old[1] <= 100 or old[1] == 0:
        raise RuntimeError(f"Cannot establish prior limits {old}")
    verify(old)
    print(f"Previous Huawei WMI limits {old[0]}/{old[1]}", flush=True)
    if PROFILE.parent.resolve(strict=True) != PROFILE.parent or PROFILE.is_symlink():
        raise RuntimeError("Unsafe TLP profile path")
    existing = PROFILE.exists()
    if existing and (not PROFILE.is_file() or PROFILE.read_text() != CONTENT):
        raise RuntimeError("Refusing to overwrite a different TLP profile")
    if not existing:
        publish()
    attempted = False
    try:
        configured = command("/usr/bin/tlp-stat", "-c")
        for name, value in {**POLICY, "TLP_ENABLE": 1, "NATACPI_ENABLE": 1}.items():
            if not re.search(rf'(?m)^.*: {name}="{value}"$', configured):
                raise RuntimeError(f"Effective TLP setting for {name} is missing or overridden")
        if not existing or old != (40, 80):
            attempted = True
            setcharge(0, 100)
            # Some controllers report the disabled state as 0/0 or retain
            # stored values. Always apply and strictly verify the final pair.
            time.sleep(0.3)
            reset = values()
            print(f"After reset request WMI returned {reset[0]}/{reset[1]}.", flush=True)
            setcharge()  # Read the effective configuration through the Huawei plugin.
        verify((40, 80))
    except BaseException:
        try:
            if not existing and PROFILE.read_text() == CONTENT:
                PROFILE.unlink()
        finally:
            if attempted:
                setcharge(*old)
                verify(old)
                print("Previous hardware limits restored.")
        raise
    print("Verified TLP configuration and hardware readback at 40/80.")
    print("A charging cycle is still required to verify enforcement.")


def stop(signum, frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    if sys.argv[1:] != ["--apply"] or os.geteuid() != 0:
        sys.exit("Usage: sudo /usr/bin/python3 -IB tools/huawei-charge.py --apply")
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, stop)
    apply()
