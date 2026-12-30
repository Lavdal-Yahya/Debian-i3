#!/bin/bash
# Private native packages. Never install or run maintainer scripts on the host.
set -euo pipefail
: "${W:?private work directory required}"
cd "$W"
mkdir -p debian
touch debian/control
package() {
    local name=$1 source=$2 runtime=$3 description=$4
    shift 4
    local root="$W/$name" version libraries size
    version=$(python3 -IB -c 'import json,sys; print(json.load(open("build.json"))["packages"][sys.argv[1]])' "$name")
    mkdir "$root/DEBIAN"
    libraries=$(env -u LD_LIBRARY_PATH dpkg-shlibdeps -O "$@" | sed -n 's/^shlibs:Depends=//p')
    [[ -n $libraries ]]
    install -Dm644 "source/$source/Cargo.lock" "$root/usr/share/doc/$name/Cargo.lock"
    size=$(du -sk "$root/usr" | cut -f1)
    cat > "$root/DEBIAN/control" <<CONTROL
Package: $name
Version: $version
Architecture: amd64
Section: utils
Priority: optional
Installed-Size: $size
Maintainer: MagicBook private builds <build@magicbook.invalid>
Depends: $libraries, $runtime
Description: $description
 Private Debian 13 prototype for the matching MagicBook live profile.
 Redistribution pending source and licensing review.
CONTROL
    (cd "$root" && find usr -type f -print0 | LC_ALL=C sort -z | xargs -0 md5sum > DEBIAN/md5sums)
    dpkg-deb --root-owner-group --build "$root" "$W/staging/$name.deb"
    dpkg-deb --info "$W/staging/$name.deb"
}
install -Dm755 target/release/magicbook magicbook-core/usr/bin/magicbook
install -Dm755 target/release/i3-battery-icons magicbook-core/usr/libexec/magicbook/i3-battery-icons
install -Dm644 build.json magicbook-core/usr/share/magicbook/build.json
package magicbook-core rust \
    'coreutils, bash, python3, i3-wm, i3status, suckless-tools, xfconf, x11-xserver-utils, brightnessctl, pulseaudio-utils, network-manager, procps, util-linux, systemd' \
    'MagicBook Control Center, palette manager, diagnostics and battery filter' \
    magicbook-core/usr/bin/magicbook magicbook-core/usr/libexec/magicbook/i3-battery-icons

install -Dm755 target/release/magicbook-files magicbook-files/usr/bin/magicbook-files
entry=magicbook-files/usr/share/applications/local.magicbook.Files.desktop
mkdir -p "$(dirname "$entry")"
cat > "$entry" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=MagicBook Files (experimental)
Exec=/usr/bin/magicbook-files
Icon=folder
Terminal=false
Categories=Utility;FileTools;
StartupNotify=true
DESKTOP
desktop-file-validate "$entry"
package magicbook-files rust/files 'coreutils, gvfs, gvfs-backends, thunar' \
    'Experimental MagicBook file manager with Thunar fallback' magicbook-files/usr/bin/magicbook-files
