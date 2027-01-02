#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
bash "$ROOT/tests/safety.sh"
/usr/bin/python3 -B "$ROOT/tests/test_apt_policy.py"
/usr/bin/python3 -IB "$ROOT/tests/charge.py"
bash "$ROOT/tests/behavior.sh"
/usr/bin/python3 -IB "$ROOT/tests/utilities.py"
bash "$ROOT/tests/desktop.sh"
/usr/bin/python3 -IB "$ROOT/tests/live.py"
/usr/bin/python3 -IB "$ROOT/tests/previous.py"
bash "$ROOT/verify.sh"
/usr/bin/python3 -IB "$ROOT/tests/test_release.py"
if [[ -e "$ROOT/.git" ]]; then
    git -C "$ROOT" diff --check
    git -C "$ROOT" diff --cached --check
fi
echo 'All automated checks passed. Real APT transactions and hardware runtime remain UNTESTED.'
