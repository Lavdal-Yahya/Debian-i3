#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
bash "$ROOT/tests/safety.sh"
/usr/bin/python3 -B "$ROOT/tests/test_apt_policy.py"
bash "$ROOT/tests/behavior.sh"
bash "$ROOT/verify.sh"
git -C "$ROOT" diff --check
echo 'All automated checks passed. Real APT transactions and hardware runtime remain UNTESTED.'
