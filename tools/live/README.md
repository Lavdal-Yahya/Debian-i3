# MagicBook Live · private amd64 prototype

Application work is paused while the private live image is being validated.
Use a disposable VM first. Live5.1 includes an offline whole-disk UEFI installer.
The default live session remains nonpersistent. Secure Boot and a signed
MagicBook update feed are unsupported. The image uses Debian 13, the Debian live-boot overlay, Xorg, LightDM,
i3, Picom with GLX and VSync, PipeWire, NetworkManager, Thunar, Xfce Terminal and Firefox ESR.
It includes the Rust Control Center, palette manager, diagnostics and battery
filter. MagicBook Files is a separate experimental package. VS Code is absent.
No laptop home directory, user-installed binaries or distribution secrets are
inputs. DejaVu Sans Mono replaces the custom terminal font on the live desktop.
The Picom launcher falls back to XRender without VSync if the GLX probe
fails or reports software rendering. This avoids redraw problems on virtual
VGA without changing the saved profile.

New builds retain DejaVu for ordinary text and include Noto Core, Noto Color
Emoji, Noto CJK and GNU Unifont for additional characters. The builder tests
font selection in the live account before packing the filesystem. The installed
account inherits the same Fontconfig rules.

New images include Intel early microcode, the iHD VA-API driver, vainfo and
Debian 13's libavcodec for Firefox. The builder checks the early microcode
archive. Test hardware decoding on the Intel laptop with `vainfo` and check
Firefox's `about:support` after restarting the browser. A VM cannot validate
the physical Intel video engine. Firefox defaults to AV1 disabled on new
images because the UHD 620 decodes VP9 and H.264 in hardware but lacks AV1
decoding. Sites that only offer AV1 may require enabling media.av1.enabled
in about:config.

Xfce Terminal starts Zsh with the project profile, Debian autosuggestions,
syntax highlighting, fzf shortcuts, zoxide and Starship. The login shell
remains Bash. The bundled [fzf-tab runtime](fzf-tab/SOURCE.md) uses
Debian fzf. Tab opens a searchable list for ambiguous completions. Type to
filter, use Tab and Shift+Tab to cycle, Enter to accept or Esc to cancel.
Zsh's native selection menu is the fallback. No plugin download is needed.
Disable the custom command in Terminal preferences to use
the login shell again.

## Boot

Attach the ISO as a CD to an amd64 virtual machine with two vCPUs, 2 GiB RAM,
standard VGA, no hard disk and no NIC. Use legacy BIOS or x64 UEFI with Secure
Boot off. Choose the first entry. The second entry adds `nomodeset` for
troubleshooting. Autologin opens i3. The disposable unprivileged account and
its unlock password are both `live`. Root is locked. The credentials are public
by design. Never store secrets in this session. Shut down to discard changes.

Super+M opens the Control Center. Super+K lists shortcuts, Super+T selects
a palette, Super+Enter opens Xfce Terminal and Super+E opens Thunar.
Super+Ctrl+E opens MagicBook Files. Super+Escape opens the power menu. Super+Delete toggles keep-awake.
The default is Muted Gold. The theme picker can restore the initial palette.

## Install and test in a disposable VM

Back up all data first. The installer needs a 16 GiB or larger internal disk
and creates a 512 MiB EFI partition plus an unencrypted ext4 root.
It does not preserve existing partitions or provide rollback.
Use the arrow keys and Enter to select a disk. Passwords must be 8 to 128
printable ASCII characters and cannot contain a colon or consist only of spaces.
Review the model, capacity and serial. Cancel and Esc return to review.
Yes erases the whole disk. A power interruption before writes requires
fresh confirmation after the charger is reconnected.
The image includes Debian non-free-firmware for Intel Wi-Fi, Bluetooth,
Intel graphics and NVIDIA graphics. NetworkManager uses wpasupplicant.
BlueZ is enabled. Verify the real radios and graphics on the live desktop.
The third GRUB entry appears only on x86-64 UEFI. It starts a separate
console service. Neither of the two live entries starts that service.
It checks the medium, shows internal disks and existing partitions and
asks for a new local administrator before the destructive confirmation.
The program extracts the immutable SquashFS rather than copying any changes
made in a running live session. The installed boot uses the fallback EFI
path and does not create a motherboard boot entry.

Run the following inside the same environment as the boot checks below.
Reserve 18 GiB for a disposable blank disk. This test creates a new private
directory, prints its location, and leaves the guest disk there for review.

```sh
python3 -IB tools/live/check-install.py
```

The harness uses QEMU's emulated keyboard, a read-only virtual USB and
a temporary NVMe image. No host device is passed through. It first tests
refusal without a target, then cancellation and installation. It detaches
the medium and uses fresh UEFI variables for each cold boot. Passwords
are generated for the disposable guest only.

For laptop testing, install acpica-tools in the test environment and add
`--power` to the check-install.py command. The test compiles a virtual
battery and charger description for QEMU. It checks cancellation while
unplugged, recovery after connecting power, and a second loss of power
at final confirmation. Reconnecting must return to review for fresh consent
before installation. No test switch is included in the installer.

## Build on Debian 13 amd64

Use a clean private checkout and a normal account with KVM access. Allow at
least 15 GiB of free disk space, a few GiB of spare memory, and HTTPS access
to the Debian archives and crates.io. A readable running Debian kernel and
its xz, zstd or uncompressed modules are needed to start the disposable builder.
The image uses its own Debian kernel. Host requirements include Bash, Python 3
with python3-apt, APT with Debian archive keys, sqv or gpgv, ca-certificates,
curl, wget, fakeroot, dpkg-deb, tar, cpio, xz, zstd, gzip, e2fsprogs, kmod,
initramfs-tools-core and a C linker. Build tools are resolved against the
host's installed package versions. Use a compatible Trixie build host.
This is an online rebuild recipe. Live Debian indexes, timestamps, generated
password hashes and filesystem IDs can change between builds.

Run from the project root with a new directory outside the checkout.

```bash
export W="$HOME/.cache/magicbook-live-$(date +%s)"
bash tools/live/build.sh "$W"
(cd "$W" && sha256sum -c SHA256SUMS)
```

The builder downloads authenticated Trixie, updates and security indexes
into the new workspace. The two APT installation plans print download URLs
only. The build verifies every package against the signed SHA-256 indexes.
The package tools go into a private directory. No build package is installed
on the host. The foreign bootstrap uses Debian's release signature and
fakeroot. Rust dependencies are locked and compilations run frozen.

A dedicated VM configures packages offline from the staged files, upgrades
the bootstrap packages, checks dpkg and APT, creates a new live user and
packs SquashFS. Only this VM runs the guest configuration and service setup.
The builder gets one disposable raw disk. No host disk mappings or shared
folders are needed. GRUB and xorriso generate the optical image with two
firmware boot entries. Verification extracts the actual ISO, checks its
payload, compares dpkg to the package manifest and Debian candidates, verifies
the core binaries and checks selected identity and build paths.

## Repeat the boot checks

Use the build workspace from above. Run one test per firmware. Both checks
log in via the guest serial console and send keys to that VM's private QEMU
monitor. A normal run requests poweroff from the active guest i3 session
and checks QEMU's exit. A failed run cleans up only its own process.
Screenshots are under logs. Redirect console output to a separate file
for each run. No user disk is attached.

```bash
(
    export PATH="$W/tools/usr/bin:$W/tools/usr/sbin:/usr/sbin:/usr/bin:/sbin:/bin"
    export LD_LIBRARY_PATH="$W/tools/usr/lib/x86_64-linux-gnu"
    python3 -IB tools/live/check-boot.py bios &&
    python3 -IB tools/live/check-boot.py uefi
)
```

To check the second boot entry, append `--basic` to either test command.
The harness checks both the presence and absence of `nomodeset`. Select
`--video std`, `--video virtio` or `--video vmware`. Available RAM settings
are `--memory 1024`, `--memory 1536` and `--memory 2048` in MiB. Run only one
guest of each firmware type per workspace at a time. Repeated runs with
the same label replace their screenshots.

Use `bios --video virtio --extended` for restricted QEMU user networking
without forwarding, DHCP, emulated HDA with silent playback, Files create
and undo, the Applications menu, lock/unlock, S3 where advertised, reboot
and overlay reset. No audio reaches the host. A DHCP lease on this link
does not require an Internet route. Only the documented NetworkManager
connectivity states are allowed as doctor warnings. Missing hardware is
reported as information. Failures, unavailable probes and extra warnings
fail the check. Resource samples and desktop wait times are observations,
not guaranteed startup or steady-state measurements.

For a paired size measurement run `bash tools/live/measure-files.sh "$W-control"`
with W exported after the build. Allow space for another disposable raw
disk. This makes a non-release control with the same desktop and core,
omitting the Files deb and requests for GTK4 and GVfs. The script compares
common package versions and reports the ISO byte delta. The control retains
the candidate's references to Files and must never be used as a release.

## Release gates

- Test the basic-graphics entry, virtual hardware variants, Polkit, hardware
  acceleration, networking, firmware and actual laptop devices. Keep machine
  power and backlight assumptions out of a public portable profile.
- The private core .deb is assembled from a release build. Finish Debian
  source packaging, clean-room builds, installed-system upgrade and
  recovery tests, repository signing, copyright and source obligations.
- Test interrupted package operations on disposable installed disks. Exercise
  complete disk restore and verify boot, data and package state. Live overlay
  reset and per-file rollback do not demonstrate whole-system recovery.
- Complete license, branding, font and third-party review before sharing.
  Do not treat this image or its local SHA-256 file as a signed release.

## Private versioning and provenance

Bump `tools/live/series` for a new image series. Each package takes its
upstream version from Cargo.toml, then appends the series, Git history
count and short revision. Use a complete, linear history for successive
private upgrades. Rebased branches and shallow clones cannot guarantee
version ordering. The build requires a clean checkout and archives HEAD
into a new private workspace. Run it with Git and dpkg-dev installed.
The source exporter remains the separate reproducible source checkpoint.
This workflow does not yet produce Debian source packages or signed media.

`/usr/share/magicbook/build.json` and the CD's `live/build.json` record UTC
build time, commit, base and package versions. Use `magicbook status system`
or its JSON form. The CD includes the package manifest and payload hashes.
The final ISO hash and validation results stay outside the ISO to avoid a
circular checksum. Preserve the exact indexes and Cargo lockfiles for review.

`MB_DEB_CACHE` can name an existing local download directory. Every reused
archive is copied and checked against fresh authenticated SHA-256 metadata.
To exercise an upgrade, set `MB_PREVIOUS_CORE` to the
previous core deb. Only the recorded live1, live2 and live3 SHA-256 values are accepted. The
offline builder tests purge and reinstall before creating the disposable user.
Binary dependencies come from dpkg-shlibdeps on a compatible Debian 13 host
and explicit runtime tool lists. Check the target transaction in the VM.

## Experimental Files package

The private tools include pkg-config, GTK development files and
desktop-file-validate. The host needs compatible Debian runtime libraries
for dpkg-shlibdeps. Both Cargo manifests are fetched with locked resolution
and compiled frozen. Files ships separately with GVfs and its backends.
The launcher does not advertise directory MIME types. Thunar remains the
directory default and Super+E fallback. The Control Center and Super+Ctrl+E
use the packaged binary if there is no local override.

The tool-only fetch runs first. A second pass verifies every archive before
bootstrap. A disposable copy seeds debootstrap's cache, so different stable
and security versions cannot modify the verified pool.

## Live boot and teardown regression checks

The init-bottom hook runs only for a live SquashFS loop root. On QEMU with
an unbound primary SVGA II adapter (15ad:0405) it changes the LightDM seat
check in the disposable overlay. Xorg selects its driver. Other adapters
retain the default seat check. The normal entry keeps kernel modesetting.

The hook also stages BusyBox and its amd64 libraries on an executable tmpfs
under the noexec /run. After systemd stops services, PID 1 pivots into this
RAM root. The shutdown script moves the old run mount away, unmounts the
overlay, waits up to five seconds for the recorded live loop to autoclear,
then releases the medium. Cleanup failures go to the kernel console.
No loop device is forcibly detached. Recheck the loader and library list
when changing architectures or BusyBox packages.

Both poweroff and reboot tests require a positive release marker and reject
residual mount or loop warnings. Use the four standard firmware and graphics
combinations, both BIOS SVGA entries, the extended BIOS VirtIO test and
UEFI VirtIO at 1024 MiB. Add `uefi --memory 1536 --sections` for fullscreen
Files and screenshots of eight Control Center sections.

## Vanes desktop background

The builder renders the Risha Cut paper SVG once with librsvg2-bin. The guest
installs only the 1080p dark PNG and Debian xwallpaper for this feature.
The i3 session runs risha-display at login and on Super+Shift+M. It waits
for monitor-setup, applies the image once with --zoom, then exits. No timer
or daemon runs. Direct monitor-setup calls remain independent.

To leave the background alone on future logins and layout refreshes, run
`mkdir -p ~/.config/risha && touch ~/.config/risha/no-wallpaper`.
Remove that file and press Super+Shift+M to re-enable. The flag does not
clear the current background. Include the original Risha artwork in the
release rights review before public distribution.
