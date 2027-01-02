#!/bin/bash
# Executed inside the new filesystem, exclusively by the offline builder VM.
set -euo pipefail
[[ $EUID == 0 && -f /build/base.tar ]] && grep -qw magicbook.builder=1 /proc/cmdline || exit 70
export DEBIAN_FRONTEND=noninteractive LC_ALL=C PATH=/usr/sbin:/usr/bin:/sbin:/bin
printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d
chmod 755 /usr/sbin/policy-rc.d
printf 'magicbook\n' >/etc/hostname
printf '127.0.0.1 localhost\n127.0.1.1 magicbook\n::1 localhost ip6-localhost\n' >/etc/hosts
cp /build/sources.list /etc/apt/sources.list
cp /build/lists/* /var/lib/apt/lists/
cp /build/debs/* /var/cache/apt/archives/
mkdir -p /etc/initramfs-tools/conf.d
echo 'COMPRESS=zstd' >/etc/initramfs-tools/conf.d/live-compression
echo 'RESUME=none' >/etc/initramfs-tools/conf.d/resume
mapfile -t packages < /build/packages
apt-get -y --no-download --no-install-recommends install "${packages[@]}"
# Upgrade packages already present in the stable bootstrap to security candidates.
apt-get -y --no-download --no-remove upgrade
packages_local=(magicbook-core magicbook-files)
debs=(/build/magicbook-*.deb)
if [[ -d /build/previous ]]; then
    dpkg -i /build/previous/*.deb
    for old in /build/previous/*.deb; do
        name=$(basename "$old" .deb)
        installed=$(dpkg-query -W -f='${Version}' "$name")
        test "$installed" = "$(dpkg-deb -f "$old" Version)"
        dpkg --compare-versions "$installed" lt "$(dpkg-deb -f "/build/$name.deb" Version)"
    done
fi
dpkg -i "${debs[@]}"
# Verify the actual transition before purge/reinstall can hide upgrade defects.
for name in "${packages_local[@]}"; do
    test "$(dpkg-query -W -f='${Status} ${Version}' "$name")" = \
        "install ok installed $(dpkg-deb -f "/build/$name.deb" Version)"
done
apt-get check
dpkg --verify "${packages_local[@]}" > /build/verify-before-purge
test ! -s /build/verify-before-purge
if [[ -d /build/previous ]]; then echo MB_UPGRADE_VERIFIED; fi
dpkg --purge "${packages_local[@]}"
test ! -e /usr/bin/magicbook && test ! -e /usr/libexec/magicbook/i3-battery-icons || exit 1
test ! -e /usr/bin/magicbook-files
test ! -e /usr/share/applications/local.magicbook.Files.desktop
dpkg -i "${debs[@]}"
apt-get check
dpkg --audit > /build/dpkg-audit
test ! -s /build/dpkg-audit
dpkg --verify "${packages_local[@]}" > /build/dpkg-verify
test ! -s /build/dpkg-verify
echo MB_PACKAGES_VERIFIED
# Firefox ESR reads Debian defaults from /etc/firefox-esr on every launch.
install -d -m755 /etc/firefox-esr
printf '%s\n' 'pref("media.av1.enabled", false);' > /etc/firefox-esr/magicbook.js
install -Dm755 /build/magicbook-picom /usr/local/bin/magicbook-picom
test -s /usr/lib/x86_64-linux-gnu/dri/iHD_drv_video.so
test -s /usr/lib/x86_64-linux-gnu/libavcodec.so.61
test -x /usr/bin/vainfo
test -x /usr/bin/i3lock
install -Dm755 /build/greeter/risha-greeter /usr/libexec/risha-greeter
install -Dm644 /build/greeter/risha-greeter.desktop /usr/share/xgreeters/risha-greeter.desktop
install -Dm644 /build/greeter/feather.png /usr/share/risha/feather.png
ldd /usr/libexec/risha-greeter > /build/greeter-libs
if grep -q "not found" /build/greeter-libs; then exit 1; fi
for name in greeter lock; do
    install -Dm644 "/build/branding/$name.png" "/usr/share/backgrounds/risha/$name.png"
done
install -Dm644 /build/branding/greeter.conf /usr/share/lightdm/lightdm-gtk-greeter.conf.d/90-risha.conf
install -Dm644 /build/branding/grub.cfg /etc/default/grub.d/90-risha.cfg
install -Dm644 -t /usr/share/grub/themes/risha /build/branding/grub/*
install -Dm644 /build/branding/gtk.css /usr/share/themes/Risha/gtk-3.0/gtk.css
install -Dm644 /build/branding/NotoKufiArabic.ttf /usr/local/share/fonts/risha/NotoKufiArabic.ttf
install -Dm644 /build/branding/Kufi-LICENSE /usr/local/share/doc/risha/Kufi-LICENSE
fc-cache /usr/local/share/fonts/risha
test -x /usr/sbin/iucode_tool
test -s /usr/share/initramfs-tools/hooks/intel_microcode
rm -f /usr/sbin/policy-rc.d
install -Dm644 /build/90-magicbook-touchpad.conf /etc/X11/xorg.conf.d/90-magicbook-touchpad.conf
install -m644 /build/zramswap /etc/default/zramswap
if ! id live >/dev/null 2>&1; then useradd -m -s /bin/bash -G audio,video,plugdev live; fi
echo 'live:live' | chpasswd
passwd -l root
cp -a /build/profile/. /home/live/
mkdir -p /home/live/.local/libexec/magicbook /home/live/Pictures/Screenshots
ln -sfn /usr/bin/magicbook /home/live/.local/bin/magicbook
ln -sfn /usr/libexec/magicbook/i3-battery-icons /home/live/.local/libexec/magicbook/i3-battery-icons
chown -hR live:live /home/live
chmod 700 /home/live
install -d /etc/lightdm/lightdm.conf.d
cat >/etc/lightdm/lightdm.conf.d/80-magicbook.conf <<'LIGHTDM'
[Seat:*]
autologin-user=live
autologin-user-timeout=0
autologin-session=i3
user-session=i3
allow-guest=false
LIGHTDM
systemctl enable bluetooth lightdm NetworkManager zramswap.service tlp.service
systemctl set-default graphical.target
runuser -u live -- /usr/bin/i3 -C -c /home/live/.config/i3/config
/usr/bin/zsh -n /home/live/.zshrc
test -x /usr/bin/fzf
/usr/bin/zsh -n /home/live/.local/share/zsh/plugins/fzf-tab/fzf-tab.zsh
for plugin in /usr/share/zsh-autosuggestions/zsh-autosuggestions.zsh \
              /usr/share/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh \
              /usr/share/doc/fzf/examples/key-bindings.zsh; do
    test -s "$plugin"
done
# Check actual matches in the account inherited by the offline installer.
font_family() {
    runuser -u live -- env HOME=/home/live LC_ALL=C.UTF-8 fc-match -f '%{family[0]}' "$1"
}
test "$(font_family sans-serif)" = "Inter"
test "$(font_family serif)" = "DejaVu Serif"
test "$(font_family monospace)" = "JetBrains Mono"
test "$(font_family sans-serif:charset=0631)" = "Noto Kufi Arabic"
test "$(font_family sans-serif:charset=2705)" = "Noto Color Emoji"
test "$(font_family sans-serif:charset=1f577)" = "Noto Color Emoji"
test "$(font_family sans-serif:charset=1d4b7)" = "Noto Sans Math"
[[ "$(font_family sans-serif:lang=zh-cn:charset=4e00)" == "Noto Sans CJK "* ]]
test "$(font_family Unifont)" = "Unifont"
runuser -u live -- /usr/bin/magicbook drift
runuser -u live -- /usr/bin/magicbook check
runuser -u live -- /usr/bin/magicbook theme list
install -Dm644 /build/magicbook-install.service /etc/systemd/system/magicbook-install.service
install -Dm755 /build/live-bottom /etc/initramfs-tools/scripts/init-bottom/magicbook-live
install -Dm755 /build/live-shutdown /usr/lib/magicbook/live-shutdown
update-initramfs -u -k all
dpkg-query -W -f='${binary:Package}\t${Version}\n' > /build/packages.tsv
cp /boot/vmlinuz-* /build/vmlinuz
cp /boot/initrd.img-* /build/initrd.img
apt-get clean
rm -rf /var/lib/apt/lists/* /var/lib/systemd/random-seed /var/lib/dbus/machine-id /var/cache/debconf/*-old
: >/etc/machine-id
ln -s /etc/machine-id /var/lib/dbus/machine-id
rm -f /root/.bash_history /etc/resolv.conf
ln -s /run/NetworkManager/resolv.conf /etc/resolv.conf
find /var/log -type f -exec truncate -s 0 {} +
for blob in iwlwifi-9000-pu-b0-jf-b0-46.ucode intel/ibt-17-16-1.{sfi,ddc} nvidia/gp108/sec2/{desc,image,sig}.bin; do
    test -s "/usr/lib/firmware/$blob"
done
echo MB_FIRMWARE_VERIFIED
echo MB_CONFIGURED
