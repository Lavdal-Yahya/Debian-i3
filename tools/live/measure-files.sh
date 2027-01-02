#!/bin/bash
# Size control only. The unchanged core and desktop still refer to Files.
# Keep this disposable measurement out of release output.
set -euo pipefail
[[ $EUID != 0 && $# == 1 && $1 =~ ^/[A-Za-z0-9_./-]+$ ]]
candidate=$(realpath "${W:?specify a completed private build}")
(cd "$candidate" && sha256sum -c SHA256SUMS)
mkdir -m700 -- "$1"
cd "$1"
export W="$PWD"
export PATH="$candidate/tools/usr/bin:$candidate/tools/usr/sbin:/usr/sbin:/usr/bin:/sbin:/bin"
export LD_LIBRARY_PATH="$candidate/tools/usr/lib/x86_64-linux-gnu"
mkdir logs
ln -s "$candidate/tools" tools
cp "$candidate/build.json" .
cp -a --reflink=auto "$candidate/staging" .
cp -a "$candidate/checkout/tools/live" recipe
# Make a new raw disk from the same authenticated staging set. Never attach
# the original disk or modify the candidate. Only change package selection.
mv staging/magicbook-files.deb omitted.deb
if [[ -f staging/previous/magicbook-files.deb ]]; then
    mv staging/previous/magicbook-files.deb omitted-previous.deb
fi
sed -i -e '/^gvfs$/d' -e '/^gvfs-backends$/d' -e '/^libgtk-4-1$/d' staging/packages
sed -i 's/^packages_local=(magicbook-core magicbook-files)$/packages_local=(magicbook-core)/' recipe/guest.sh
truncate -s 9G build.raw
mkfs.ext4 -q -m 0 -L MB_BUILDER -d staging build.raw
bash recipe/run-builder.sh | tee logs/builder
grep -q '^MB_READY' logs/builder
bash recipe/image.sh
if grep -Eq '^(magicbook-files|gvfs|gvfs-backends)[[:space:]]' iso/live/packages.tsv; then exit 1; fi
mv magicbook.iso size-control-only.iso
python3 -IB - "$candidate" <<'PY'
from pathlib import Path
import sys
candidate = Path(sys.argv[1])
def manifest(root):
    return dict(row.split("\t") for row in (root/"iso/live/packages.tsv").read_text().splitlines())
base, full = manifest(Path.cwd()), manifest(candidate)
if not base.items() <= full.items():
    raise SystemExit("Common package versions differ")
delta = sorted(full.keys()-base.keys())
Path("added.tsv").write_text("".join(f"{name}\t{full[name]}\n" for name in delta))
control = Path("size-control-only.iso").stat().st_size
print("Control bytes", control, "additional packages", len(delta),
      "additional bytes", (candidate/"magicbook.iso").stat().st_size - control)
PY
