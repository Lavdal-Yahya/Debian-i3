# Safety boundaries and recovery

Automated tests run only in the repository and disposable fixtures. They
never execute a real installer, refresh host APT metadata, install/remove packages,
change services, touch real swap, or write live user configuration. All installer
invocations in tests include `--dry-run`. No commits/pushes/publication are automatic.

## Preflight and dry-run

Each selected profile builds a complete file and package plan. Required and
present optional sources must be readable regular files. Destination components
must not be symlinks, dangling links, `.`/`..` traversal or unexpected types. The
expected existing fd alias is retained without following it for writes. The backup
base must be a directory owned by the user without group/other write permission.
Template rendering escapes quoted i3status strings, round-trips backslashes,
quotes, spaces and ampersands, and rejects unresolved placeholders/newlines.
Repository syntax and integration are validated before APT/configuration changes.

Dry-run and the provenance readiness diagnostic create no temporary files or
persistent state. They never call sudo, APT transactions or systemctl. Dry-run
cannot authenticate fresh repository metadata or prove runtime hardware behavior.

Real desktop installs require explicit `--apply-system-config --enable-services`.
The installer reports the exact service plan and refuses known competing managers.
It checks system destinations again with effective root permissions during a real
installation. Docker/containerd boot policy is checked, never silently rewritten.
Debian maintainer scripts can start/restart services when packages are installed.

## Native tools

The separate install-tools.sh command accepts explicit --dry-run or --apply.
It operates on a reviewed local release directory and the user home only.
It does not authenticate build artifacts. Treat the build environment and
CARGO_TARGET_DIR as trusted inputs. The tool binaries are excluded from
snapshot capture. Rebuild them from the reviewed source and Cargo.lock.

## System reports and controls

Status, check, drift and doctor perform no repairs. The CLI uses kernel
interfaces, filesystem metadata and selected read-only utilities. Session
queries use /usr/bin/timeout with a three-second limit and a one-second
kill grace period. A query can contact the desktop bus. Network status uses
[NetworkManager's cached state](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/nmcli.html).
It requests no connectivity check. A limited result does not establish an
Internet outage. Audio status skips pactl if the expected pipewire-pulse
process is absent. Process counts cover this user across sessions.

The service view covers the configured desktop services, audio stack and
on-demand container units. A running Docker instance and an enabled Docker
boot unit have different implications. This CLI does not start, stop, enable
or disable units, grant privileges, invoke APT or rewrite charge thresholds.
A report of charging above the [kernel stop threshold](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-class-power)
is a reason to sample again, not proof of a firmware fault. Zram reports
logical swap use separately from [RAM allocated by the driver](https://docs.kernel.org/admin-guide/blockdev/zram.html).

Changes require an explicit control command. The CLI refuses to run those
controls as root. It checks the installed awake-toggle and monitor-setup
against this build before delegating. This catches accidental edits or
redirection but cannot defend against a concurrent attacker replacing
the file. Control Center launches also check the corresponding helper
against the build. Direct keyboard shortcuts remain independently usable
without the Rust CLI. Keep the profile and native tools on the same revision.

Manual Caffeinate changes lock the state directory, capture the screen saver
and available DPMS timers, and attempt to restore them after a partial
failure. Turning Caffeinate off deliberately restores the ten-minute profile.
The marker represents the last successful request. A crash or another X
client can still change the actual settings. Check `xset q` after a failure.
Status refreshes target this user's i3status processes with a USR1 handler.
Control requests time out after 35 seconds and Control Center CLI calls after
45 seconds. Individual X and theme commands have shorter deadlines.
A failed hardware action may already have partially completed.
Check status before retrying. No original volume or brightness is saved.
Use `--dry-run` for an execution plan.

Power dispatch accepts fixed choices. Log out, reboot and shutdown require
a second selection with Cancel first. Suspend, reboot and shutdown return
after systemd accepts the request. Completion can still fail later. Test
those actions only on a disposable machine or during an agreed maintenance
window. The Super+Space application launcher intentionally retains Debian
Dmenu's shell command behavior. The guide and Control Center never interpret
typed labels as commands.

Capture checks PNG signature and end markers, without decoding the image.
Temporary files live in a private directory on the destination filesystem.
A failed clipboard request leaves the saved screenshot in place. X11
clipboard data is visible to other clients on the same display.

Display preview runs only the verified helper in preview mode when DISPLAY
is set. It can query RandR but sends no layout requests. Apply checks
each change with `xrandr --current`. A disconnected output with stale
geometry uses connector-scoped `--auto` instead of forcing it off after
a possible reconnect. An error or unplug can leave a partially applied
layout. There is no automatic retry or rollback. Inspect the outputs
before another request. File recovery restores the helper and matching
CLI, and does not change the running X layout.

The binary embeds reviewed repository templates. Keep credentials and
private machine data out of the source tree and any distributed build.
Reports omit addresses, network names, serial numbers, process arguments
and file contents. Review local palette and helper names before sharing.

## Palette changes

Use `magicbook theme restore palette` or `magicbook theme restore` to
revert the managed colors. Neither command switches Picom or cursors.

Palette changes require this profile's literal colors, the default XDG
configuration location, regular user-owned files, existing GTK 3 and 4
Settings sections, the expected Xfce Terminal channel with explicit colors
and the active i3 configuration. The manager refuses include or exec_always
directives and checks for unloaded changes before a normal switch. This
version targets the configured laptop. A clean desktop missing the terminal
properties or GTK files needs those prerequisites before applying a palette.

The CLI locks `~/.cache/magicbook-theme/lock` during palette changes. Before replacing any files it validates the
proposed i3 configuration with i3 -C and writes a private mode-0600 journal
at `~/.local/state/magicbook/palette.json`. Only the managed values,
palette name and display are needed for recovery. Writes use sibling files
and rename, preserving ordinary mode bits. Extended attributes and ACLs are
outside this mechanism. Xfconf writes and multiple file replacements cannot
be atomic together. The CLI verifies changes, runs i3 reload and checks
the active configuration through IPC.

After an error it attempts to restore the preceding colors. An interrupted
operation retains the journal. Review `magicbook theme preview restore`
and run `magicbook theme restore palette` on the same display. A conflicting
edit to a managed value stops the operation. Keep the journal, preserve
the edit separately and reconcile the reported field before retrying.
Unrelated settings are read again during restoration. Recover before
downgrading the CLI or reinstalling the desktop profile. A desktop backup
taken during an active theme captures the themed i3, i3status and Dmenu
files. Restore first if the backup should preserve baseline colors.

## Upgrading from the retired CRT experiment

Return to normal with the old controller before upgrading a machine that
still uses the CRT profile. The native installer checks for an outstanding
CRT snapshot. Keep the old controller and settings until the prior cursor
and Picom profile have been restored. The current CLI only manages palettes.

## APT trust boundary

The real transaction helper creates root-private isolated APT sources/config,
preferences, trust, lists, caches and logs. It uses only signed Debian Trixie,
Trixie updates and Trixie security metadata from the official endpoints, with
installed Debian Trixie archive keys. Host source/trust files and APT config hooks
are not used or modified. The Debian keyring and system tools are prerequisites;
they are never fetched through an untrusted bootstrap. The system dpkg status
and APT installation reasons (`/var/lib/apt/extended_states`) are persistent
package state. Only a real package transaction should change them.

APT metadata authentication and expiry checks must succeed before resolving a
transaction. The dependency audit checks changed packages and unchanged selected
providers, rejects untrusted/mixed-suite origins, removals, downgrades, changed
held packages and unsatisfied dependencies. The actual artifact fetch/commit
requires authentication. A simulation by itself does not authenticate artifacts.

Offline checks alone do not authenticate packages.
Installed files themselves are not authenticated
by comparing version numbers. The policy can conservatively reject old/foreign
installed dependencies. It never repairs them by automatic removal/downgrade.

## File recovery

Changed originals are copied with `cp -a` before replacement into a unique mode-700
recovery directory. It contains mode-600 `manifest.tsv` with shell-quoted paths
and a mode-700 `restore.sh` with embedded path checks. New files and the new fd
alias have removal actions. Identical content is not replaced or chmodded.

Recovery refuses symlink destinations and unexpected directories; original files
retain permissions/ownership/timestamps. System restoration uses sudo. Review the
manifest/script first and save any newer local edits before restoring: the script
will overwrite current regular files. Empty created directories remain. This
protects accidental path redirection; it is **not** hardened against hostile
concurrent directory renames or a compromised user/root account. Stop concurrent
writers/movers and use trusted repository/recovery directories.

A failure after mutation prints the recovery directory when one exists. Recovery
covers configuration files only. Package operations and service enablement are
not transactional and are not rolled back. Save terminal output; the isolated APT
workspace/logs are temporary. Use a VM snapshot/disk image for whole-system rollback.

## Capture and promotion

`backup.sh` seeds a private temporary candidate from reviewed repository files,
then captures the allowlisted live configurations/helpers. Missing live files
retain their repository version, with an explicit report. It normalizes home paths in
i3status, validates using the repository verifier, scans likely
secrets, and shows a diff. Failure deletes the incomplete candidate. Successful
snapshots persist for inspection; remove them yourself when finished.

Within backup.sh only `--promote /absolute/snapshot` writes repository configurations. It revalidates,
checks private ownership/mode and path types, skips identical files and saves changed
repository originals under ignored `local-backups/`. Promotion does not execute
snapshot shell code. It has the same partial-failure/recovery limits as file
installation. Snapshot validation is syntax/integration checking, not a guarantee
that every captured command is safe to execute later.

`collect.sh` delegates to this capture workflow; `prepare-repo.sh` accepts explicit
promotion only. Raw machine inventories and legacy snapshots remain ignored,
never staged/promoted automatically. Heuristic secret scans report locations
without printing values. They cannot prove absence of secrets: review all staged
files and existing history before any private/public upload.

## Runtime limits

The reviewed i3/Picom/audio/network/power/status choices remain intact. Display
changes are guarded by output/mode checks and laptop-first activation. Real GPU,
HDMI, suspend locking, PipeWire, NetworkManager, TLP and zram behavior remains
UNTESTED. Keep-awake markers are shared across X sessions for one home and can
become stale; off resets to the chosen ten-minute policy rather than arbitrary
previous settings. No new daemon, clipboard manager or compositor is added.

Run `bash tests/run.sh`, `./verify.sh`, and `git diff --check`. See README for
implemented CLI options and recovery commands. Test on a disposable VM before installation. Live deployment is separate from fixture validation. Record its results independently.

## Huawei battery profile

The standalone setup targets Huawei WMI with a physical BAT1 and TLP's
Huawei plugin. TLP uses the BAT0 configuration keys for this shared
controller. Review the script before running
`sudo /usr/bin/python3 -IB tools/huawei-charge.py --apply` from the checkout.
It creates `/etc/tlp.d/90-magicbook-charge.conf` without replacing a
different file. It checks the effective TLP policy before requesting a
temporary reset and applying the configured limits with `tlp setcharge BAT1`.
The 0/100 reset can read back as 0/0. Both final hardware readings must
match 40/80. A handled failure attempts to remove a newly created profile
and restore the previous pair. Power loss can interrupt this sequence.
The script leaves unrelated TLP settings and services alone.

To undo this laptop's change, verify that the drop-in still matches the
setup script, move it out of the TLP directory, then restore the previous
pair with `sudo tlp setcharge 40 70 BAT1`. Verify the result with
`magicbook status power`. Other machines may have different prior values.
The Rust diagnostics never invoke the setup script. They use read-only
`tlp-stat -c` and optional UPower properties without starting UPower.
