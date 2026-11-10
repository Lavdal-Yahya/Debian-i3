# MagicBook Debian 13 + i3

A reviewed configuration backup and restoration system for an Honor MagicBook
running Debian 13 **Trixie**, Xorg and i3. This is a configuration repository,
not a disk image or a general-purpose distribution installer.

The source of truth remains the custom i3/i3status configuration, FontAwesome
icons, Picom GLX/vsync, PipeWire with PulseAudio-compatible controls,
NetworkManager, TLP, and zram using LZ4 at 50% of RAM with priority 100.
The laptop stays primary; supported HDMI uses 2560×1440 at 59.95 Hz above it.
Super+Escape toggles keep-awake and the coffee indicator. Normal screen timeout
is ten minutes. Docker is optional and must remain disabled at boot.

**Current validation:** offline fixtures and repository checks pass. No real APT
transaction, system service change, or hardware session was tested during this
work. See [ACCEPTANCE.md](ACCEPTANCE.md) before trusting a live installation.

## Prepare a fresh system

Use an official Debian 13 netinst image and verify its checksum/signature using
Debian's installation instructions. Install Debian, create a normal user, and
establish working networking. A minimal installation with standard system
utilities avoids competing desktop and power services. Firmware requirements
vary by machine; use Debian's official non-free-firmware component when needed.
Do not copy package inventories from another machine into an install command.

Prerequisites: Bash, Python 3, `python3-apt`, `debian-archive-keyring`, APT, dpkg,
sudo access, coreutils, diffutils, grep, sed, plus Zsh and i3 for syntax validation.
The repository does not bootstrap missing trust keys or prerequisites by
unverified downloads. On a **new disposable VM or a system you deliberately
prepare**, install missing prerequisites through signed official Debian APT
sources. No preparation commands are run automatically here.

Obtain a reviewed copy of this repository. Inspect it before granting sudo to
its installer. Run as your normal user, never `sudo ./install.sh`.

## Preview and validate

```sh
bash tests/run.sh
./verify.sh
./install.sh --provenance
./install.sh --all --dry-run
```

`--dry-run` does not create temporary files, backups, directories, caches or
markers, contact APT, or invoke service/privileged commands. It validates files
and prints the plan. It does not prove dependency resolution against fresh
signed metadata. `--provenance` is also read-only: it checks local Debian keys
and python3-apt readiness, prints allowed suites, and explicitly reports that
metadata/transactions remain untested.

`./verify.sh --host` adds optional read-only application, Debian FontAwesome
package, and Docker boot-policy checks. Repository validation itself needs no
running i3 session. PASS/WARN/FAIL/UNTESTED have distinct meanings; a missing
parser is a failure, not an excuse to install one automatically.

## Profiles and real installation

| Profile | Packages and files |
| --- | --- |
| `--desktop` | Xorg/i3, LightDM, terminal/browser/file manager, Picom, audio/network tools, FontAwesome, power/zram packages; desktop configs and helpers |
| `--shell` | Zsh, Starship, fzf, zoxide, Debian plugins, Neovim; `.zshrc` and optional saved `.zprofile`, `.zshenv`, Starship config |
| `--development` | Debian Neovim, Python/venv/pip, Node/npm, build tools, Git, ripgrep, fd-find; optional new `fd` alias |
| `--all` | Combined package transaction and configuration plan |

Each profile supports `--dry-run`. Select exactly one. Existing optional shell
files in the repository are restored; absent ones leave the destination alone.
Neovim is included wherever a default editor/launcher requires it. `killall` and
`pkill` dependencies are explicit. `suckless-tools` provides dmenu; no redundant
virtual dmenu request is used.

**Only after the documented VM validation**, a deliberately authorized real
installation would use one of these commands:

```sh
./install.sh --desktop --apply-system-config --enable-services
./install.sh --shell
./install.sh --development
./install.sh --all --apply-system-config --enable-services
```

The two desktop flags explicitly authorize the touchpad/zram files and enabling
NetworkManager, LightDM, TLP, fstrim.timer and zramswap.service. They are required
for a real desktop/all install so essential MagicBook settings cannot be silently
omitted. No explicit service restart is performed. **Debian package maintainer
scripts can nevertheless start/restart services during package installation.**
Dry-run reports these actions without performing them. System configuration and
service flags have no effect for profiles without desktop components.

Preflight refuses conflicting power/zram managers, an existing different display
manager, unexpected destination types and symlink paths. Existing ifupdown
configuration produces a compatibility warning; it is never rewritten. Before
any package transaction the installer requires Docker, its socket and containerd
boot units to be disabled/masked or absent. It refuses to disable them silently.

## Official Debian APT policy

`lib/apt_policy.py` is the sole software transaction boundary. The real installer
calls it through sudo, once for the combined package set. It creates a private
root-owned workspace with isolated APT sources, configuration, preferences,
trust, package lists, cache and logs. No host APT source or trust settings are
modified, and host APT configuration hooks are not loaded.

Only `trixie`, `trixie-updates` and `trixie-security` at Debian's official HTTPS
archive endpoints are configured. Only installed Debian Trixie automatic,
security and stable archive keys are copied into the private keyring. Missing,
unsafe or empty keys fail closed. Insecure repositories and unauthenticated
package installation are forbidden; metadata dates/expiry remain checked.

The real transaction refreshes **only the isolated indexes**. Python-APT computes
the dependency plan without committing it. The audit checks every changed
package and selected dependency provider, including already-installed providers,
for a trusted official Trixie version. Removals, downgrades, changed held packages,
unresolved dependencies and unproven installed-only versions fail closed.
Optional Docker/CLI/plugin packages are also forbidden as implicit dependencies. This
may reject an otherwise usable system with old or third-party dependency
versions; diagnose it manually rather than relaxing the policy.

The validated in-memory plan is committed through Python-APT under the dpkg
frontend lock. APT authenticates repository metadata and package hashes when
fetching artifacts. **Simulation alone (including `apt-get -s`) does not
authenticate downloaded artifacts.** We do not claim installed package files are
pristine simply because their version exists in an official archive. The helper
trusts the administrator-maintained Debian keyring and OS tools.

No Git clones, external installers, npm global installs, third-party sources,
Docker installation, or GitHub release binaries are automated. No host APT
refresh or package operation is part of development tests.

## Capture, review, and promote

```sh
./backup.sh
# Review the printed unified diff and the private snapshot directory.
./backup.sh --promote /absolute/path/printed/by/backup
# Equivalent explicit promotion entry point:
./prepare-repo.sh --promote /absolute/path/printed/by/backup
```

Capture reads live files but writes only a private temporary snapshot. Missing
live files retain the existing repository version and are reported. i3status's
home path is normalized literally to `__HOME__`, preserving custom surrounding
configuration, spaces, ampersands, backslashes and quotes. Unknown remaining
placeholders are rejected by installation preflight. Captured files are validated
and scanned for likely secrets before showing a diff. Validation failure removes
the incomplete snapshot. Successful snapshots remain for review until you remove
them. They may contain sensitive configuration: do not upload them wholesale.

Promotion is a separate explicit action, revalidates with the repository's trusted
verifier, refuses destination symlinks, skips identical files and backs up changed
repository files under ignored `local-backups/`. Promotion never executes captured
shell scripts. `collect.sh` is now a capture alias; it no longer gathers raw
package, hardware, display or service inventories. Legacy private inventories
remain ignored and are never replayed by installation.

For fixtures or offline imports, capture accepts `--home /absolute/home` and
`--system-root /absolute/root`. Do not combine those with `--promote`.

## Recover files after failure

Changed installer files are copied with original permissions, ownership and
timestamps into a uniquely named mode-700 directory under
`~/.local/share/magicbook-backups/`. Existing file content is backed up before
replacement. `manifest.tsv` records the original path, backup file, scope and
restore/remove action; `restore.sh` is a mode-700 executable recovery plan.
Identical contents are left alone, including existing permissions.

If installation fails, read the error and printed recovery directory. Review
both files before recovery:

```sh
less /absolute/recovery/directory/manifest.tsv
less /absolute/recovery/directory/restore.sh
bash /absolute/recovery/directory/restore.sh
```

Run restoration as the same normal user. System entries invoke sudo. Recovery
refuses symlink destinations and unexpected directory targets. The newly created
fd symlink is removed by its recorded recovery action. Empty created directories
remain. Restore scripts overwrite current regular files, so preserve any edits
you made **after** installation before running recovery. Repository promotion has
the same recovery format in `local-backups/`.

There is **no package or service rollback**. APT/dpkg may have completed only part
of a transaction, and services may have started. Before retrying in a VM, inspect
`dpkg --audit`, package logs and enabled service states. Save console output from
the failed run. Private APT workspaces are removed on exit, so their isolated
indexes/logs are not a durable audit archive. Do not treat a file restore as a
system rollback. A VM snapshot or full disk image provides that boundary.

## Hardware and session compatibility

- Display output names default to `eDP-1` and `HDMI-1`. The helper verifies outputs,
  mode and rate before changing HDMI. It enables the laptop first, never disables
  it, and never disables connected HDMI after an error. Unsupported modes leave
  HDMI unchanged with a warning. Optional environment overrides are
  `MAGICBOOK_INTERNAL_OUTPUT`, `MAGICBOOK_EXTERNAL_OUTPUT`, `MAGICBOOK_HDMI_MODE`
  and `MAGICBOOK_HDMI_RATE`; inspect `xrandr --query` before choosing values.
- Picom keeps GLX/vsync. If graphics support is unreliable, inspect Picom's error
  output and test an explicit temporary `picom --backend xrender --config
  ~/.config/picom/picom.conf` after stopping your current Picom instance yourself.
  The repository never switches the backend automatically or starts another daemon.
- The touchpad InputClass matches **all** touchpads and enables natural scrolling,
  tapping and drag with the existing button map. Desktop installation applies it
  explicitly and backs up the old file. Other hardware may need a narrower match.
- zram uses LZ4, 50% and priority 100. `SIZE=512` is retained but percentage takes
  precedence. Availability depends on the kernel and competing swap managers.
  Installation does not run swapoff or restart the swap service.
- Keep-awake disables X screen blanking and DPMS, not logind's suspend policy or
  application locks. `off` restores the chosen ten-minute settings, **not** an
  arbitrary previous timeout. State remains `~/.cache/i3-awake/enabled` so the
  coffee indicator is unchanged. It is shared across simultaneous X sessions for
  one home; each login resets it with `off`. Multiple sessions/concurrent toggles
  can disagree. An X failure can leave partially applied settings; run `off`
  manually in the affected session after investigating. No new daemon is added.

## Optional extras and troubleshooting

Modern upstream Neovim, Codex, LazyDocker, LazySSH, Docker's third-party repository,
fzf-tab and zsh-completions are **optional, manually reviewed extras**. They are
never fetched here. The shell uses optional local plugins only if already present.
The conditional `~/.local/opt/nvim-linux-x86_64/bin/nvim` PATH entry remains; Debian
Neovim is the fallback. This path is intentionally architecture-specific.

Super+D launches `sudo lazydocker`; Super+H launches `lazyssh`. These existing
shortcuts require optional tools and may fail until you install/review them yourself.
LazyDocker runs with elevated privileges by this existing binding; assess that
choice before using it. Super+C and editor aliases use installed Debian Neovim.
Docker shell functions remain manual start/stop helpers and do not change boot
policy automatically. Review `.zshenv` and `.zprofile` carefully: restoring them
can affect login and noninteractive shells. Login shell selection is manual:
`chsh -s /usr/bin/zsh` only when you choose it.

Read-only troubleshooting commands (runtime results depend on the target system):

| Area | Inspect and check |
| --- | --- |
| Network | `nmcli device status`, `/etc/network/interfaces`, NetworkManager logs; avoid two managers controlling one interface |
| Audio | `pactl info`, `systemctl --user status pipewire pipewire-pulse wireplumber`; do not add a competing PulseAudio daemon |
| Displays | `xrandr --query`; run the helper manually in the intended X session and read warnings |
| Lock/timeout | `xset q`; confirm xss-lock/i3lock are running and test suspend locking in a VM |
| zram | `swapon --show`, `zramctl`, `systemctl status zramswap.service`; inspect kernel LZ4 support |
| Power | `systemctl status tlp`; avoid concurrent power-profiles-daemon |
| Missing shortcut | `command -v lazydocker lazyssh nvim`; optional-tool absence is not an installer failure |
| Fonts/status | Debian `fonts-font-awesome`, the rendered i3status path and `pactl info` |

This repository contains configuration backups only. Use a separate file backup
for personal documents and secrets, and a tested full disk image for partitions,
bootloader, firmware state and whole-system recovery.

## Private Git workflow

Review the precise files, run tests, and inspect staged content before committing:

```sh
git status --short
git diff --check
git diff --stat
git diff -- install.sh backup.sh verify.sh configs scripts
# Explicitly select reviewed source/docs/tests; never git add -f ignored snapshots.
git add README.md SAFETY.md ACCEPTANCE.md install.sh backup.sh verify.sh collect.sh prepare-repo.sh lib tests configs/zsh/zshrc scripts/awake-toggle scripts/monitor-setup
git diff --cached --stat
git diff --cached --check
git diff --cached
# Commit only after your review; nothing does this automatically.
```

The ignore rules exclude machine inventories, snapshots, local recovery output,
keys, common credential filenames, history and caches. They cannot identify every
secret embedded in shell/TOML files. The scanner is heuristic; manually inspect
all staged content and old Git history. If a secret was ever committed, rotate it
and arrange history remediation separately; this project never rewrites history.

To host privately, create an **empty private** repository through GitHub's UI,
confirm its visibility, and configure an SSH remote yourself. Example commands
below use placeholders and are never run by these scripts:

```sh
git remote add origin git@github.com:YOUR_ACCOUNT/YOUR_PRIVATE_REPO.git
git remote -v
# Only after reviewing visibility, staged files, commits and history:
git push -u origin HEAD
```

Keep SSH private keys outside this repository. A private remote is not a substitute
for removing secrets. See [VM-VALIDATION.md](VM-VALIDATION.md) for the separate
clean-system procedure and [SAFETY.md](SAFETY.md) for safety boundaries.
