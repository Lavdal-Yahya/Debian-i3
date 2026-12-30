#!/bin/bash
# Read-only CD, no host devices. Optional restricted DHCP and a silent audio backend.
set -euo pipefail
cd "$W"
export QEMU_MODULE_DIR="$W/tools/usr/lib/x86_64-linux-gnu/qemu"
mode=$1
case "$mode" in
    bios) firmware=(-bios "$W/tools/usr/share/seabios/bios-256k.bin") ;;
    uefi)
        cp tools/usr/share/OVMF/OVMF_VARS_4M.fd vars.fd
        firmware=(-drive "if=pflash,format=raw,readonly=on,file=$W/tools/usr/share/OVMF/OVMF_CODE_4M.fd"
            -drive "if=pflash,format=raw,file=$W/vars.fd") ;;
    *) echo 'Choose bios or uefi' >&2; exit 2 ;;
esac
case $2 in
    std) video=VGA ;;
    virtio) video=virtio-vga ;;
    vmware) video=vmware-svga ;;
    *) exit 2 ;;
esac
case $3 in 1024|1536|2048) memory=$3 ;; *) exit 2 ;; esac
extra=(-nic none -no-reboot)
if [[ $4 == extended ]]; then
    extra=(-nic user,model=virtio-net-pci,restrict=on -audiodev none,id=silent
           -device intel-hda -device hda-duplex,audiodev=silent)
fi
exec qemu-system-x86_64 -machine pc,accel=kvm -cpu host -smp 2 -m "$memory" \
    -L "$W/tools/usr/share/seabios" -L "$W/tools/usr/share/qemu" "${firmware[@]}" \
    "${extra[@]}" -nodefaults -boot order=d -device "$video" -display none \
    -drive "file=$W/magicbook.iso,media=cdrom,readonly=on,format=raw" \
    -serial "unix:$W/$mode.serial.sock,server=on,wait=off" -monitor "unix:$W/$mode.sock,server=on,wait=off"
