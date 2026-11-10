# Clean Debian 13 VM validation (not performed)

These instructions are for a **disposable VM only**. They are separate from host
fixture tests and are not run automatically. Do not mount your live home, share
host configuration directories, attach real disks, or forward production secrets.

1. Verify an official Debian 13 netinst image and create a VM with a disposable
   virtual disk, a normal sudo-capable user, network access and a graphical console.
   Keep its APT sources restricted to official Trixie/update/security archives.
2. On that VM only, use Debian APT to prepare the README prerequisites (including
   `python3-apt`, `debian-archive-keyring`, Zsh and i3). Verify the current clock and
   working HTTPS. Copy a reviewed repository archive; do not copy ignored machine
   inventories, recovery files or credentials. Take a baseline VM snapshot.
3. Run `bash tests/run.sh`, `./verify.sh`, `./install.sh --provenance`, then all four
   profiles with `--dry-run`. Save outputs. Hash `/etc/apt` before and after;
   compare it byte-for-byte. Confirm dry-run created no home/temp files.
4. Preview and deliberately run the real profiles in this order (VM only):

   ```sh
   ./install.sh --shell
   ./install.sh --development
   ./install.sh --desktop --apply-system-config --enable-services
   ```

   Capture console output. The helper must fetch only signed Debian metadata in
   its private workspace, show the audited dependency plan, authenticate package
   hashes and commit it. Record any Python-APT/API/locking/version-policy failures;
   do not weaken authentication to get a passing run. A repeat run must skip
   identical configuration files. Package simulation/commit integration is still
   UNTESTED until this step actually succeeds.
5. Confirm `/etc/apt` is unchanged. Inspect installed candidate policy manually,
   the selected package versions, `dpkg --audit`, and package/service logs. Confirm
   Docker, docker.socket and containerd are absent/disabled/masked at boot. Confirm
   no optional external tools/plugins were downloaded. Installing Debian packages
   can legitimately start services and change dpkg state in this VM.
6. Log in to i3 and validate terminal, browser, file manager, custom status icons,
   PulseAudio-compatible volume controls, PipeWire/WirePlumber, NetworkManager,
   Picom GLX/vsync and shell completions. Inspect TLP and zramswap state; use
   `swapon --show` and `zramctl` to verify LZ4/50%/priority 100. Reboot the VM only
   when ready to confirm enabled services. Do not infer physical battery/GPU
   behavior from a virtual device.
7. Test lock shortcuts and suspend locking. Confirm normal ten-minute screen
   timeout, Super+Escape and coffee indicator. Test display helper error paths
   through fixtures. Actual HDMI-above-laptop timing and touchpad semantics require
   a separate authorized hardware session; mark those UNTESTED in the VM report.
8. Edit a VM configuration file deliberately, reinstall, inspect the private
   recovery manifest/script, and restore it. Verify original content and mode.
   Keep another VM snapshot before simulating a failed install; confirm recovery
   notices and inspect dpkg/service state separately. Do not claim full rollback.
9. Capture with `./backup.sh`, confirm tracked files remain unchanged, review the
   candidate, explicitly promote it, repeat promotion, and exercise its restore
   script. Test optional shell files and placeholder round trips in this VM too.
10. For authentication negatives use disposable fixture archives or a second VM:
    invalid signatures, missing keys, expired metadata, wrong suites, an installed
    third-party dependency, held packages and removals/downgrades must fail closed.
    Never add test trust keys or third-party sources to the real host. Restore the
    VM snapshot between cases.
11. Record Debian/APT/python3-apt versions, exact commands, results and limitations
    in a new report. Upgrade UNTESTED entries only with evidence. Delete/restore
    the disposable VM afterward; never promote its VM-specific inventory wholesale.
