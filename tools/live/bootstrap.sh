#!/bin/bash
set -eo pipefail
cd "$W"
unset APT_CONFIG
export DEBOOTSTRAP_DIR=$W/tools/usr/share/debootstrap
# Keep debootstrap's writable cache separate from verified APT inputs.
mkdir bootstrap-cache
cp --reflink=auto downloads/*.deb bootstrap-cache/
debootstrap --cache-dir="$W/bootstrap-cache" --foreign --variant=minbase --arch=amd64 --keyring=/usr/share/keyrings/debian-archive-keyring.gpg --force-check-gpg trixie "$W/bootstrap" https://deb.debian.org/debian
rm -f bootstrap/etc/{hostname,hosts,resolv.conf,machine-id}
tar --exclude='./dev/*' --numeric-owner -C bootstrap -cf staging/base.tar .
