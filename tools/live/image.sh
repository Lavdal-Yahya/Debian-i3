#!/bin/bash
# Package the tested guest filesystem for El Torito BIOS and x86-64 UEFI.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$W"
test -f build.raw && test ! -L build.raw
mkdir -p iso/live iso/boot/grub iso/EFI/BOOT
for path in vmlinuz initrd.img filesystem.squashfs packages.tsv; do
    debugfs -R "dump /$path iso/live/$path" build.raw
    test -s "iso/live/$path"
done
unsquashfs -s iso/live/filesystem.squashfs
lsinitramfs iso/live/initrd.img > logs/initrd
grep -qx 'scripts/live' logs/initrd
grep -Fxq 'kernel/x86/microcode/GenuineIntel.bin' logs/initrd
grep -qx 'scripts/init-bottom/magicbook-live' logs/initrd
cp build.json iso/live/
cp "$here/grub.cfg" iso/boot/grub/
cp -r staging/branding/grub iso/boot/grub/risha
cp "$W/tools/usr/share/grub/ascii.pf2" iso/boot/grub/
cp "$here/installer.py" iso/
cat >early.cfg <<'GRUB'
search --no-floppy --file --set=root /live/filesystem.squashfs
set prefix=($root)/boot/grub
configfile /boot/grub/grub.cfg
GRUB
modules=(part_gpt part_msdos fat iso9660 search search_fs_file linux gzio normal configfile echo test halt reboot all_video terminal gfxterm gfxmenu png font bitmap_scale)
grubdir="$W/tools/usr/lib/grub"
grub-mkimage -d "$grubdir/i386-pc" -O i386-pc-eltorito -p /boot/grub -c early.cfg -o iso/boot/grub/bios.img biosdisk "${modules[@]}"
grub-mkimage -d "$grubdir/x86_64-efi" -O x86_64-efi -p /boot/grub -c early.cfg -o iso/EFI/BOOT/BOOTX64.EFI efi_gop "${modules[@]}"
truncate -s 8M esp.img
mformat -i esp.img -v MBLIVE ::
mmd -i esp.img ::/EFI ::/EFI/BOOT
mcopy -i esp.img iso/EFI/BOOT/BOOTX64.EFI ::/EFI/BOOT/
(cd iso && sha256sum installer.py live/* boot/grub/grub.cfg boot/grub/ascii.pf2 boot/grub/risha/* EFI/BOOT/BOOTX64.EFI > SHA256SUMS)
xorriso -as mkisofs -r -J -V MAGICBOOK_LIVE -o magicbook.iso \
  --grub2-mbr "$grubdir/i386-pc/boot_hybrid.img" \
  -partition_offset 16 -appended_part_as_gpt -append_partition 2 0xef esp.img \
  -c boot.catalog -b boot/grub/bios.img -no-emul-boot -boot-load-size 4 \
  -boot-info-table --grub2-boot-info -eltorito-alt-boot \
  -e '--interval:appended_partition_2:all::' -no-emul-boot iso
xorriso -indev magicbook.iso -report_el_torito plain -report_system_area plain
