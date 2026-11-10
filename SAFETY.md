# Safety boundaries and recovery

Development and tests run only in the repository and disposable fixtures. They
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

## APT trust boundary

The real transaction helper creates root-private isolated APT sources/config,
preferences, trust, lists, caches and logs. It uses only signed Debian Trixie,
Trixie updates and Trixie security metadata from the official endpoints, with
installed Debian Trixie archive keys. Host source/trust files and APT config hooks
are not used or modified. The Debian keyring and system tools are prerequisites;
they are never fetched through an untrusted bootstrap.

APT metadata authentication and expiry checks must succeed before resolving a
transaction. The dependency audit checks changed packages and unchanged selected
providers, rejects untrusted/mixed-suite origins, removals, downgrades, changed
held packages and unsatisfied dependencies. The actual artifact fetch/commit
requires authentication. A simulation by itself does not authenticate artifacts.

This implementation has offline policy and configuration-isolation tests, **not
a real signed-metadata fetch/install test**. The integration remains UNTESTED
until the VM procedure succeeds. Installed files themselves are not authenticated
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
retain their repository version, with an explicit report. It normalizes only the
literal keep-awake home path, validates using the repository verifier, scans likely
secrets, and shows a diff. Failure deletes the incomplete candidate. Successful
snapshots persist for inspection; remove them yourself when finished.

Only `--promote /absolute/snapshot` writes repository configurations. It revalidates,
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
implemented CLI options and recovery commands; see VM-VALIDATION.md before real
installation. Safety guarantees do not authorize testing on a live desktop.
