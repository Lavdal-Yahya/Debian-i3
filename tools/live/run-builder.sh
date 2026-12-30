#!/bin/bash
# The host kernel and its public modules boot the disposable builder only.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$W"
test -f build.raw && test ! -L build.raw
mkdir -p ram/{bin,dev,proc,sys,mnt,mods}
cp tools/usr/bin/busybox ram/bin/
install -m755 "$here/builder-init" ram/init
cp "$here/guest.sh" ram/
i=0
for driver in virtio_blk ext4; do
    while read -r op path rest; do
        [[ $op == insmod ]] || continue
        i=$((i+1))
        case "$path" in
            *.xz) xz -dc "$path" ;;
            *.zst) zstd -dc "$path" ;;
            *.ko) cat "$path" ;;
            *) exit 1 ;;
        esac > "ram/mods/$(printf '%02d' "$i").ko"
    done < <(modprobe --show-depends "$driver")
done
(cd ram && find . -print0 | cpio --null --owner=0:0 -o -H newc 2>/dev/null | gzip -1) > builder.gz
qemu-system-x86_64 -machine pc,accel=kvm -cpu host -smp 3 -m 2304 \
    -L "$W/tools/usr/share/qemu" -bios "$W/tools/usr/share/seabios/bios-256k.bin" \
    -nodefaults -no-reboot -display none -serial stdio -monitor none -nic none \
    -kernel "/boot/vmlinuz-$(uname -r)" -initrd builder.gz \
    -append 'console=ttyS0 quiet panic=2 magicbook.builder=1' \
    -drive "file=$W/build.raw,if=virtio,format=raw,cache=writeback"
