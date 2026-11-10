
#!/usr/bin/env bash
set -euo pipefail

ROOT="$HOME/magicbook-setup"
SOURCE="$ROOT/snapshots/20261110-161045"

if [[ ! -d "$SOURCE" ]]; then
    echo "Snapshot not found: $SOURCE" >&2
    exit 1
fi

mkdir -p "$ROOT/configs"
mkdir -p "$ROOT/scripts"
mkdir -p "$ROOT/packages"

# Refuse to overwrite an existing portable configuration.
if [[ -e "$ROOT/configs/i3/config" ]]; then
    echo "Portable configuration already exists."
    echo "Review it before replacing anything."
    exit 1
fi

# Copy the reviewed snapshot files.
cp -a "$SOURCE/configs/." "$ROOT/configs/"
cp -a "$SOURCE/scripts/." "$ROOT/scripts/"

cp "$SOURCE/packages/apt-manual.txt" \
   "$ROOT/packages/apt-manual.txt"

# Make the awake indicator portable.
STATUS="$ROOT/configs/i3status/config"

sed -i \
  's|/home/lavdal/.cache/i3-awake/enabled|__HOME__/.cache/i3-awake/enabled|g' \
  "$STATUS"

# Verify substitution.
grep -q \
  '__HOME__/.cache/i3-awake/enabled' \
  "$STATUS" || {
    echo "Portable path substitution failed." >&2
    exit 1
  }

chmod +x "$ROOT/scripts/awake-toggle"
chmod +x "$ROOT/scripts/monitor-setup"

echo
echo "Portable configuration prepared."
echo "Location: $ROOT"
echo
echo "The live configuration was not modified."
echo "Review files before uploading."
