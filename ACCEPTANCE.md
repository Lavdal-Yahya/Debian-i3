# Acceptance report

Status recorded after repository-only implementation and offline fixture tests.
The original uncommitted Phase 1 work was inspected and extended, not reset.
Baseline HEAD remains `f3ffa9d` (`Restrict installer to APT-managed packages`).
No commits, history rewriting, pushes or publication were performed.

| Phase | Status | Evidence / limit |
| --- | --- | --- |
| 0 — baseline/review | PASS | Git status/diffs/recent history and existing ignored Phase 1 patch inspected; original fixture suite and verification passed before changes |
| 1 — installer/recovery | PASS | Complete plan preflight, no-write dry-run fixtures, same-content skipping, private backups/manifest, metadata restoration, symlink/type rejection, injected partial-failure notice and recovery |
| 2 — Debian provenance | PASS offline; UNTESTED integration | Nine offline policy tests cover unsigned/foreign/mixed-suite dependency origins, missing keys, removals/downgrades and actual APT configuration isolation; signed refresh/download/commit must pass in VM |
| 3 — portability/hardware | PASS fixtures; UNTESTED hardware | Escaped literal template round trips; display supported/unsupported/missing-output/query/switch failure fixtures; keep-awake transitions/errors; real GPU/HDMI/suspend/swap behavior untested |
| 4 — shell/development | PASS fixtures | Minimal disposable-home startup without optional plugins; Debian Neovim fallback and conditional external executable; optional shell config/Starship coverage; no external-tool installer paths |
| 5 — backup/verification | PASS | Private capture leaves repository untouched; explicit validated promotion; repeated promotion skips unchanged files; optional file coverage; direct repository i3/Zsh/Bash/Python/TOML checks; secret fixture rejected |
| 6 — tests | PASS | `bash tests/run.sh`: all fixture suites and nine Python policy tests pass without root or host package/service changes |
| 7 — documentation | PASS review | README, SAFETY, VM-VALIDATION and this report match CLI options, generated recovery artifacts, optional extras and rollback limits |
| 8 — final readiness | PASS static; UNTESTED release integration | All profiles previewed in disposable homes; whitespace/syntax/heuristic secret scans pass; clean-system runtime acceptance remains outstanding |

## Reproduce safe checks

```sh
bash tests/run.sh
./verify.sh
./install.sh --provenance
git diff --check
git status --short
```

The test runner exercises all four profiles with `--dry-run`, invalid CLI inputs,
missing sources, literal rendering, symlink refusal, repeated copies, capture and
promotion, recovery/permissions, injected partial failures, optional shell startup,
displays, keep-awake, secret detection and verification exit codes. Dry-run tests
replace sudo/APT/systemctl/mktemp with rejecting stubs and assert empty fixture
home/temp trees. All stateful helper/promotion tests operate inside disposable
fixtures. No real installer call was made without `--dry-run`.

No APT update/install/upgrade/remove, privileged system-changing command, real
service update, live configuration write, swap operation, reboot or upload was
performed. Read-only system/package/key inspection and parser validation were
used. Git changes remain uncommitted for review. No files are staged by the tools.

## Remaining risks and explicit UNTESTED items

- Python-APT signed index refresh, dependency resolution against the full current
  archive, nested frontend locking, authenticated artifact fetch, dpkg commit,
  maintainer scripts and real system-file copies have not run. Offline tests do
  not establish that a full transaction succeeds. Follow VM-VALIDATION.md.
- The read-only provenance diagnostic establishes local readiness, not fresh
  metadata authenticity. Missing/untrusted metadata is rejected during the real
  isolated transaction; no such metadata fetch was attempted during development.
- Physical HDMI timing/layout, touchpad semantics, Picom/GLX, audio, network,
  suspend locking, battery/power and zram behavior need authorized target testing.
  A VM alone cannot establish all physical-device behavior.
- Restore scripts cover files, not packages/services, and overwrite later regular
  file edits if invoked. Empty directories remain. They assume no hostile
  concurrent path replacement. Review/save later edits before restoration.
- Keep-awake preserves the shared cache marker and resets to the chosen normal
  timeout; it does not implement per-X-session state or arbitrary prior-setting
  restoration. This intentional compatibility limit is documented.
- Secret scanning is heuristic. Reviewed source changes contain no recognized
  secrets/raw inventory/private home paths, but manual staged/history review is
  required before any upload. Ignored legacy snapshots and local recovery artifacts
  are intentionally excluded, not published or imported.

## Proposed incremental commits (not executed)

1. `Harden configuration installation and file recovery`: installer, safety/APT
   libraries, supporting policy tests and fixture helpers.
2. `Make backup capture and promotion private and validated`: backup/collection/
   preparation/verifier/scanner workflow and backup fixtures.
3. `Guard MagicBook display and shell portability`: monitor/keep-awake helpers,
   guarded Zsh configuration and behavior fixtures.
4. `Document reproduction, safety and VM acceptance`: README, SAFETY, this report
   and VM validation instructions.

These changes share libraries/tests; use interactive staging to split them and
run the test runner after each proposed commit. A single reviewed cohesive commit
is also reasonable. Do not commit ignored review patches, reports, snapshots or
raw package inventories. Never rewrite existing history to arrange this plan.
