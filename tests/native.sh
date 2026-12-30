#!/usr/bin/env bash
# Run on a Debian build host after cargo fetch --locked for the selected crates.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
case "${1:-core}" in
    core) manifest=rust/Cargo.toml ;;
    files) manifest=rust/files/Cargo.toml ;;
    *) echo 'Usage: bash tests/native.sh [core|files]' >&2; exit 2 ;;
esac
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$tmp/target}"
[[ "$CARGO_TARGET_DIR" = /* ]] || { echo 'Absolute target directory required' >&2; exit 2; }
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-1}"
cargo test --frozen --manifest-path "$manifest"
mkdir "$tmp/clean home"
if [[ "$manifest" == rust/Cargo.toml ]]; then
    cargo build --release --frozen --manifest-path "$manifest"
    binary="$CARGO_TARGET_DIR/release/magicbook"
    HOME="$tmp/clean home" ./install-tools.sh --dry-run
    HOME="$tmp/clean home" ./install-tools.sh --apply
    cmp "$binary" "$tmp/clean home/.local/bin/magicbook"
    cmp "$CARGO_TARGET_DIR/release/i3-battery-icons" "$tmp/clean home/.local/libexec/magicbook/i3-battery-icons"
    /usr/bin/python3 -IB tests/system_cli.py "$binary"
    /usr/bin/python3 -IB tests/utilities.py "$CARGO_TARGET_DIR/release/i3-battery-icons"
    bash tests/utilities_x11.sh
    bash tests/display_x11.sh "$binary"
    bash tests/theme.sh "$binary"
else
    cargo build --frozen --manifest-path "$manifest"
    binary="$CARGO_TARGET_DIR/debug/magicbook-files"
    bash tests/files.sh "$binary" exercise
    bash tests/files.sh "$binary" interactions
    bash tests/files.sh "$binary" tiling
fi
echo "PASS frozen build and private integration tests for $manifest"
