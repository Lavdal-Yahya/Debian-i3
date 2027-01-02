#!/bin/sh
# No desktop wallpaper. Render boot, login and lock surfaces at build time.
set -eu
cd "$(dirname "$0")"
out=${1:?absolute output directory required}
case "$out" in /*) ;; *) exit 2 ;; esac
mkdir -p "$out/grub"
cp theme.txt "$out/grub/"
cp greeter.conf grub.cfg gtk.css NotoKufiArabic.ttf Kufi-LICENSE "$out/"
rsvg-convert -o "$out/lock.png" lock-layout.svg
rsvg-convert -o "$out/grub/boot.png" boot.svg
rsvg-convert -o "$out/greeter.png" greeter.svg
printf '%s\n' '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"><rect width="4" height="4" fill="#463D30"/></svg>' |
    rsvg-convert -o "$out/grub/focus_c.png"
grub-mkfont -s 18 -r 32-126 -o "$out/grub/inter.pf2" "${INTER_FONT:-/usr/share/fonts/opentype/inter/Inter-Regular.otf}"
