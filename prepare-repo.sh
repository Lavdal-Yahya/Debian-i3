#!/usr/bin/env bash
# Explicit compatibility entry point; no username or snapshot timestamp assumptions.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# != 2 || "$1" != --promote ]]; then
    echo 'Usage: ./prepare-repo.sh --promote /absolute/validated/snapshot' >&2
    exit 1
fi
exec bash "$ROOT/backup.sh" --promote "$2"
