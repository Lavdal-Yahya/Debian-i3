#!/usr/bin/env bash
# CLI integration and optional comparison on a fresh Xvfb server only.
set -euo pipefail
cli=$(realpath "${1:?supply the built magicbook CLI}")
previous=""
if (( $# == 2 )); then previous=$(realpath "$2"); fi
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export ORIGINAL_DISPLAY="${DISPLAY-}" HOME="$work/home"
unset XDG_CONFIG_HOME BASH_ENV ENV I3SOCK DBUS_SESSION_BUS_ADDRESS
mkdir -p "$HOME/.local/bin"
install -m 755 scripts/monitor-setup "$HOME/.local/bin/monitor-setup"
export MAGICBOOK_INTERNAL_OUTPUT=screen MAGICBOOK_EXTERNAL_OUTPUT=HDMI-1
unset MAGICBOOK_HDMI_MODE MAGICBOOK_HDMI_RATE
xvfb-run -a -s '-screen 0 1280x800x24 -nolisten tcp -noreset' \
    python3 -IB - "$cli" "$previous" <<'PY'
import os
from pathlib import Path
import random
import statistics
import subprocess as sp
import sys
import time

cli, old = sys.argv[1:]
assert os.environ['DISPLAY'] != os.environ['ORIGINAL_DISPLAY']
assert Path(os.environ['XAUTHORITY']).name == 'Xauthority'


def state():
    return sp.check_output(['/usr/bin/xrandr', '--current'], text=True, timeout=3)


def run(*args):
    return sp.check_output([cli, 'display', 'apply', *args], text=True,
                           stderr=sp.PIPE, timeout=5)


before = state()
assert 'screen connected 1280x800+0+0' in before
assert 'Would run xrandr --output screen --primary' in run('--dry-run')
assert before == state()
run()
after = state()
assert 'screen connected primary 1280x800+0+0' in after
assert 'No layout request needed.' in run('--dry-run')
run()
assert after == state()
print('PASS virtual X11 preview, primary promotion, verification and repeat apply')
if old:
    helpers = {'previous': old, 'current': Path.home()/'.local/bin/monitor-setup'}
    trials = {name: [] for name in helpers}
    rng = random.Random(42)
    for i in range(41):
        for name in rng.sample(list(helpers), 2):
            start = time.perf_counter_ns()
            sp.run([helpers[name]], stdout=sp.PIPE, stderr=sp.PIPE, check=True, timeout=5)
            elapsed = (time.perf_counter_ns()-start)/1e6
            if i:
                trials[name].append(elapsed)
    assert after == state()
    for name, times in trials.items():
        print(name, '40 launches, median/p95 ms', round(statistics.median(times), 3),
              round(sorted(times)[37], 3))
PY
