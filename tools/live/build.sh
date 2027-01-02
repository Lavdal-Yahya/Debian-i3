#!/bin/bash
# This builds in an empty, private directory. It never runs apt install on the host.
set -euo pipefail
[[ $EUID != 0 && $# == 1 && $1 =~ ^/[A-Za-z0-9_./-]+$ ]] || {
    echo "Usage as a normal user: bash tools/live/build.sh /absolute/new-directory" >&2; exit 2; }
test -r /dev/kvm && test -w /dev/kvm
[[ $(dpkg --print-architecture) == amd64 ]]
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd -P)
case "$(realpath -m -- "$1")/" in "$repo/"*) echo "Build outside the repository" >&2; exit 2;; esac
[[ -z $(git -C "$repo" status --porcelain --untracked-files=all) ]] || { echo "Clean checkout required" >&2; exit 1; }
REVISION=$(git -C "$repo" rev-parse --verify HEAD)
HEIGHT=$(git -C "$repo" rev-list --count "$REVISION")
SOURCE_DATE_EPOCH=$(git -C "$repo" show -s --format=%ct "$REVISION")
export REVISION HEIGHT SOURCE_DATE_EPOCH
umask 022
mkdir -m700 -- "$1"
# Resolve user-supplied package paths before changing the working directory.
for key in MB_PREVIOUS_CORE MB_PREVIOUS_FILES; do
    if [[ -n ${!key:-} ]]; then
        path=$(realpath -e -- "${!key}")
        export "$key=$path"
    fi
done
cd "$1"
W=$(pwd -P)
export W
[[ $W =~ ^/[A-Za-z0-9_./-]+$ ]]
mkdir -p state/lists/partial cache/archives/partial empty tools logs downloads staging
# Pin the scripts, Rust sources and profile to one commit, even during a long build.
mkdir checkout
git -C "$repo" archive "$REVISION" | tar -xf - -C checkout
here="$W/checkout/tools/live"
python3 -IB "$here/identity.py"
python3 -IB "$here/previous.py"
cp "$here"/{live.list,build.list,sources.list} .
touch state/status
sed "s|@WORK@|$W|g" "$here/apt.conf.in" > apt.conf
export APT_CONFIG="$W/apt.conf"
apt-get update -o APT::Update::Error-Mode=any
mapfile -t live <live.list
read -ra build <build.list
apt-get --print-uris --yes --no-install-recommends install "${live[@]}" >logs/live-uris
apt-get --print-uris --yes --reinstall -o Dir::State::status=/var/lib/dpkg/status \
    --no-install-recommends install "${build[@]}" >logs/build-uris
python3 -IB "$here/fetch.py" --tools
export PATH="$W/tools/usr/bin:$W/tools/usr/sbin:$PATH"
export LD_LIBRARY_PATH="$W/tools/usr/lib/x86_64-linux-gnu"
export PKG_CONFIG_PATH="$LD_LIBRARY_PATH/pkgconfig:$W/tools/usr/share/pkgconfig"
export LIBRARY_PATH="$LD_LIBRARY_PATH"
# Resolve relative -dev symlinks to installed Debian runtime libraries.
for link in "$LD_LIBRARY_PATH"/lib*.so; do
    [[ -L "$link" && ! -e "$link" ]] || continue
    target=$(readlink "$link")
    if [[ $target == lib*.so.* && $target != */* && -f /usr/lib/x86_64-linux-gnu/$target ]]; then
        ln -s "/usr/lib/x86_64-linux-gnu/$target" "$LD_LIBRARY_PATH/$target"
    fi
done
export CARGO_HOME="$W/cargo" CARGO_TARGET_DIR="$W/target" CARGO_BUILD_JOBS=2
export RUSTFLAGS="--remap-path-prefix=$W=/build/magicbook"
python3 -IB "$here/profile.py" "$W"
INTER_FONT="$W/tools/usr/share/fonts/opentype/inter/Inter-Regular.otf" \
    sh "$here/branding/render.sh" "$W/staging/branding"
PKG_CONFIG_SYSROOT_DIR="$W/tools" sh "$here/greeter/build.sh" "$W/staging/greeter"
desktop-file-validate "$W/staging/greeter/risha-greeter.desktop"
(cd source/rust && cargo fetch --locked && cargo test --frozen && cargo build --release --frozen)
(cd source/rust/files && cargo fetch --locked && cargo test --release --frozen && cargo build --release --frozen)
bash "$here/package.sh"
python3 -IB "$here/fetch.py" --live
fakeroot -- bash "$here/bootstrap.sh"
python3 -IB "$here/prepare-disk.py"
bash "$here/run-builder.sh" | tee logs/builder
grep -q '^MB_READY' logs/builder
if [[ -n ${MB_PREVIOUS_CORE:-} ]]; then
    grep -q '^MB_UPGRADE_VERIFIED' logs/builder
fi
bash "$here/image.sh"
python3 -IB "$here/verify-image.py"
sha256sum magicbook.iso staging/magicbook-*.deb build.json iso/live/packages.tsv > SHA256SUMS
sha256sum -c SHA256SUMS
echo "Verified build in ${SECONDS}s"
