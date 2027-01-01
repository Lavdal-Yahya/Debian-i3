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
if [[ -f /build/previous.deb ]]; then
    dpkg -i /build/previous.deb
    dpkg --compare-versions "$(dpkg-query -W -f='${Version}' magicbook-core)" lt "$(dpkg-deb -f /build/magicbook-core.deb Version)"
fi
dpkg -i "${debs[@]}"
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
test -x /usr/bin/xwallpaper
install -Dm644 /build/vanes-dark-1920x1080.png /usr/share/backgrounds/risha/vanes-dark-1920x1080.png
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
test "$(font_family sans-serif)" = "DejaVu Sans"
test "$(font_family serif)" = "DejaVu Serif"
test "$(font_family monospace)" = "DejaVu Sans Mono"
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
