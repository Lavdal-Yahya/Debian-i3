"""Narrow exceptions for the two isolated network topologies."""


import re


def check_health(report, network):
    if report.get("schema") != 1 or report.get("command") != "doctor" or not report["items"]:
        raise RuntimeError("Incomplete diagnostic report")
    warnings = [item for item in report["items"] if item["level"] == "warn"]
    if (report["errors"] or len(warnings) != report["warnings"] or len(warnings) > 1
            or any(row["level"] not in {"warn", "ok", "info"} for row in report["items"])):
        raise RuntimeError("Diagnostics failed or warning count mismatch")
    for row in warnings:
        state = row["data"] or {}
        allowed = ("limited", "unknown", "none") if network else ("unknown", "none")
        if ((row["section"], row["key"]) != ("network", "NetworkManager")
                or state.get("connectivity") not in allowed
                or (not network and state.get("state") != "disconnected")
                or (network and not state.get("state", "").startswith("connected"))):
            raise RuntimeError(f"Unexpected diagnostic warning: {row}")
        print("EXPECTED restricted network:", row["detail"], flush=True)


def check_teardown(output, action):
    marker = f"MagicBook: live root, loop and medium released ({action})".encode()
    # Verbose GRUB entries include systemd's informational first attempts
    # while PID 1 still uses the overlay. Match only this guest's CD and loop.
    before, pivot, after = bytes(output).partition(b"systemd-shutdown[1]: Entering exitrd...")
    retries = 0
    if pivot and b"Successfully changed into root pivot." in before:
        moved = re.search(rb"Moving mount /run/live/medium to (/run/shutdown/mounts/[0-9a-f]+)[.]", before)
        medium = rb"/run/live/medium"
        if moved:
            medium += b"|" + re.escape(moved[1])
        before, retries = re.subn(
            rb"(?:Failed to unmount (?:" + medium + rb")|Could not detach loopback /dev/loop0): Device or resource busy(?=\r?$)",
            b"", before, flags=re.MULTILINE)
    failures = (b"Unable to finalize", b"Failed to unmount", b"Could not detach",
                b"Device or resource busy", b"live shutdown cleanup failed",
                b"Failed to switch root", b"Failed to execute shutdown binary")
    if marker not in (after if pivot else before) or any(error in before + after for error in failures):
        raise RuntimeError(f"Missing or unclean live media release during {action}: {output[-600:]!r}")
    if retries:
        print(f"INFO {retries} live mount/loop retries before shutdown pivot", flush=True)
    print(f"PASS live media release during {action}", flush=True)
