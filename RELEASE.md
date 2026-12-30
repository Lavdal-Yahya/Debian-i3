# Source validation · Debian 13 / amd64

The deliverable is a reviewed source tree for a disposable Debian 13 test
machine. It contains the desktop profile, setup and recovery scripts, Rust
sources, both Cargo lockfiles, fixtures and documentation. It uses Debian
packages for the OS. The separate [private ISO workflow](tools/live/README.md) builds live
media and separate core and experimental Files packages. The source exporter contains no prebuilt
binaries. There is no public package feed.

## Prepare an archive

Use a clean Git checkout and a normal user on Debian 13. Install the
[validation prerequisites](README.md#prepare-a-fresh-system) on the build
host. Run these commands from the project root. Choose a new output directory
outside the checkout.

```sh
git status --short
./tools/check-packages.py
./tools/release.py ../magicbook-candidate
cd ../magicbook-candidate
sha256sum --check SHA256SUMS
cat COMMIT
tar -tf magicbook-*.tar.gz
```

The exporter reads regular text blobs from one commit. It rejects a dirty
index or worktree, untracked source, symlinks, submodules, unexpected root
directories, common private paths and likely secrets. A successful export
has passed the offline suite in a fresh extraction without Git metadata.
It writes a private directory containing the archive, SHA256SUMS and the
full commit ID. It refuses to overwrite an existing destination. No Git
history, home directory, raw inventories or ignored build outputs are needed.

The archive uses the commit timestamp, sorted paths, fixed owner and group,
Git executable bits and a fixed gzip timestamp. Rebuild on the same toolchain
to a second destination and compare the archive bytes with `cmp`. This test
covers the source archive only. The checksum detects corruption. Establish
authenticity separately before trusting an archive from another person.
Review the text yourself before any distribution. Heuristic scans can miss
sensitive data.

## Repeat validation on the extracted source

Unpack into a fresh directory and enter the single extracted project folder.
Run the following as the test user.

```sh
bash tests/run.sh
./install.sh --provenance
./tools/check-packages.py
```

The first command tests parser validation, all four installer previews,
recovery, policy fixtures and the desktop profile. The provenance diagnostic
checks local key files and Python APT. The package check uses **cached**
indexes and current host candidate priorities. It creates an empty temporary
dpkg status and uses the installer's in-memory dependency and origin checks
for each profile. It also checks that the combined roots equal the union of
the separate profiles. A missing or untrusted candidate fails this step.
It never refreshes indexes, downloads packages, acquires a system lock or
commits changes. Re-run on a prepared Debian test machine with current
indexes. A clean VM test exercises a real
installation, service activation, reboot and recovery.

## Native build lanes

Use a separate build account or environment with Rust 1.85 or later, Cargo,
a C linker, Xvfb, xauth, xwininfo, libXtst, xdotool, D-Bus, i3, Dmenu,
scrot, grabc, xclip, xset, Xfconf, GTK 3
and GTK 4, and the desktop tools listed in the README. Keep the experimental
[GTK file browser](rust/files/README.md) separate. Its build needs GTK 4.12+
development files, pkg-config and xdotool for pointer tests. The fetch
steps need network access only if the crate cache is incomplete.

```sh
cargo fetch --locked --manifest-path rust/Cargo.toml
bash tests/native.sh core
cargo fetch --locked --manifest-path rust/files/Cargo.toml
bash tests/native.sh files
```

The tests use frozen dependencies, a temporary build directory by default,
and one build job by default. An absolute CARGO_TARGET_DIR enables reuse.
The core lane builds release binaries, exercises their installer in a
temporary home and tests diagnostics, display setup, palettes, the Control Center
and desktop shortcuts on isolated fixtures. It also exercises Caffeinate on a
server without DPMS, compares both status filters and checks actual image
and color selections on a private X display. The grabc root-window fallback
and X client disconnects at teardown can appear in a passing run. The
ordinary test suite runs `tests/utilities.py` with simulated power and X
commands. Neither test sends real power requests.

The files lane runs a debug build, tests navigation
and exercises file operations, undo, pointer gestures and i3 tiling.
Also run the [cross-device and loopback WebDAV tests](rust/files/README.md)
on a host with distinct temporary filesystems and gvfs-backends. Neither lane installs a tool in the
operator's account. No private X11 test replaces physical validation.

## Before a public release

| Item | Remaining work |
|---|---|
| System installation | Repeat the final archive from a fresh baseline, then exercise upgrades and full recovery. |
| Startup | Two guest traces confirmed single launches. Test the virtual XRender fallback and Polkit prompts on another system. |
| Portable defaults | Make the Intel backlight, touchpad, HDMI layout and zram settings hardware-specific. Test other machines. |
| Optional software | Super+D and Super+H expect LazyDocker and LazySSH. Review the privileged launcher and provide conditional bindings or clear fallbacks. VS Code, the standalone retro terminal, Alacritty trial and Files remain optional. |
| Assets and rights | Select a project license with the owner. Review crate licenses and notices, fonts, icons, themes and branding. No redistribution grant is inferred. |
| Packaging | Build versioned Debian packages for the CLI and filter, define upgrade and removal tests, then test a signed repository. Keep the GUI experiment separate. |
| Boot media | Keep the live prototype in diskless VMs until graphics, security, recovery and redistribution gates are met. |
