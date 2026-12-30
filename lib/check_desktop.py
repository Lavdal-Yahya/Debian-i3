#!/usr/bin/python3
"""Validate desktop references and parse scripts without executing their contents."""
import ast
import re
import subprocess
import sys
from pathlib import Path

MANIFEST = Path(__file__).with_name("desktop-files")
HELPER = re.compile(r"\.local/bin/([A-Za-z0-9_.-]+)")


def check(root):
    entries = MANIFEST.read_text().splitlines()
    files = set(entries)
    if len(entries) != len(files):
        raise ValueError("duplicate desktop manifest entry")
    required = {"configs/i3/config", "configs/i3status/config", "configs/picom/picom.conf",
                "scripts/keybindings", "scripts/awake-toggle", "scripts/monitor-setup"}
    if not required <= files:
        raise ValueError("missing required desktop entries")
    for entry in entries:
        path = root / entry
        if any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file():
            raise ValueError(f"{entry}: regular file required")
        text = path.read_text()
        if entry.startswith("scripts/"):
            first = text.split("\n", 1)[0]
            if first == "#!/usr/bin/python3":
                ast.parse(text, filename=entry)
            elif first in ("#!/bin/sh", "#!/bin/bash", "#!/usr/bin/env bash"):
                shell = "/bin/sh" if first == "#!/bin/sh" else "/bin/bash"
                subprocess.run([shell, "-n", str(path)], env={"PATH": "/usr/bin:/bin"}, check=True)
            else:
                raise ValueError(f"{entry}: unsupported script interpreter")
        active = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        if entry == "configs/i3/config" or entry.startswith("scripts/"):
            for name in HELPER.findall(active):
                if "scripts/" + name not in files:
                    raise ValueError(f"{entry}: helper {name} missing from manifest")


if __name__ == "__main__":
    try:
        check(Path(sys.argv[1]))
    except (SyntaxError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Desktop validation failed: {exc}", file=sys.stderr)
        sys.exit(1)
