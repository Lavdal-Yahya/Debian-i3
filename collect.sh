#!/usr/bin/env bash
# Capture reviewed portable configuration, never raw hardware/package inventories.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec bash "$ROOT/backup.sh" "$@"
