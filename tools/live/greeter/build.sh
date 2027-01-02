#!/bin/sh
set -eu
cd "$(dirname "$0")"
out=${1:?absolute staging directory}
mkdir -p "$out"
cp risha-greeter.desktop ../branding/feather.png "$out/"
flags=$(pkg-config --cflags --libs gtk+-3.0 liblightdm-gobject-1)
# shellcheck disable=SC2086
gcc ${CFLAGS:-} -std=gnu11 -Os -Wall -Wextra -Wno-unused-parameter -Werror \
    -fstack-protector-strong -D_FORTIFY_SOURCE=3 -fPIE -pie -Wl,-z,relro,-z,now \
    -s greeter.c $flags -o "$out/risha-greeter"
