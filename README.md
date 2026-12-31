# MagicBook Linux

An experimental Debian 13 desktop based on i3, with a Rust Control Center,
a file manager and tools to build an amd64 live image.

**Live5.1 has a separate UEFI installer that erases an entire disk.**
Use a disposable VM first. The default live desktop remains nonpersistent.
Secure Boot, dual boot and disk encryption are unsupported. The setup scripts configure an existing Debian installation.
Review the [safety guide](SAFETY.md) before applying any profile.

- [Build and boot the prototype](tools/live/README.md)
- [Verify the source archive](RELEASE.md)
- [Explore the experimental file manager](rust/files/README.md)

## Desktop defaults

The source of truth remains the custom i3/i3status configuration, FontAwesome
icons, Picom GLX/vsync, PipeWire with PulseAudio-compatible controls,
NetworkManager, TLP, and zram using LZ4 at 50% of RAM with priority 100.
The laptop stays primary; supported HDMI uses 2560×1440 at 59.95 Hz above it.
Super+Escape opens the power menu. Super+Delete toggles Caffeinate and the
coffee indicator. The normal screen timeout is ten minutes. Docker is optional and must remain disabled at boot.

## Desktop profile and native tools

On Debian 13, dex runs the packaged XDG entries for Picom and nm-applet.
Do not start either again from i3. Local XDG overrides can suppress startup.
Use `magicbook check` to flag duplicate or missing startup paths.
The login-only `awake-toggle login` resets the timeout without signalling
a starting i3status. Manual toggles still request an immediate refresh.

The [desktop manifest](lib/desktop-files) lists the user configuration and
helper scripts shared by installation, capture, verification and the Rust CLI.
The normal desktop installation works without Rust. The i3 bar starts i3status
and pipes its updates into `~/.local/bin/battery-filter`. This wrapper executes
the Rust binary when available, then tries the Python filter. If both
are missing or redirected to unexpected files, it passes the stream through.
Both filters preserve malformed or oversized frames without interpreting them.
The only battery data source remains i3status. The adapter has no timer.

For the complete backend comparison, see the [status benchmark guide](tests/STATUS_BENCHMARK.md).
To measure the existing bar for a minute without starting another producer,
run `python3 -B tests/bench_status.py --live --seconds 60`. The upstream
comparison profile is a test fixture only.

### MagicBook Control Center

Press **Super+M** or run `magicbook center`. Type to filter the menu, move
with the arrows and press Enter to select. Escape returns one level and
closes the main menu. Reports are searchable. Enter or Escape dismisses a
report. Opening the menu starts no background service.

| Shortcut | Action |
|---|---|
| Super+M | Open the Control Center |
| Super+T | Choose a desktop theme |
| Super+Ctrl+E | Open MagicBook Files (experimental) |
| Super+C | Open Visual Studio Code |
| Super+Escape | Open the power menu |
| Super+Delete | Toggle Caffeinate (keep the display awake) |
| Super+K | Search the shortcut guide |

Appearance offers palette selection, the current theme and recovery.
System shows memory, storage, battery, desktop processes and services.
Display previews the layout before applying it. Enter a whole number for
brightness (1–100) or volume (0–100) and press Enter to apply. Audio also
controls speaker mute. Network and Diagnostics provide read-only reports.
Capture offers area and full screenshots and a color picker. **Super+P**,
**Print Screen** and **Super+Shift+P** still call them directly. Screenshots
are saved privately under `~/Pictures/Screenshots` before going to the
clipboard. Look there if clipboard ownership fails. Cancelled captures and
invalid color selections leave the clipboard alone.

Applications lists installed copies of MagicBook Files and VS Code.
The guide filters unavailable development tools and panel keys. The live
profile omits the VS Code, LazyDocker and LazySSH bindings. Keyboard shortcuts and Power
menu open their existing helpers. Super+E still opens Thunar and Super+Enter
opens Xfce Terminal. Neovim has no i3 binding.

Install the [native tools](#build-and-verify) for the Control Center and
theme picker. MagicBook Files and the VS Code Debian package
(`/usr/bin/code`) are separate, optional installs. The desktop launcher
shows a message when a target is missing. It never installs software.
The power menu, Caffeinate and shortcut guide work without Rust.

### Keybindings menu

Press **Super+K** (Windows+K) to open the searchable Dmenu guide. Type
a key or action such as `screenshot`, `volume` or `resize`. Move with
the arrow keys. Escape or Enter closes the guide without executing a
shortcut. **Super+Down** focuses the window below. **Super+Shift+K**
still moves a window down. In resize mode, K still increases height.

Run `keybindings --list` for a text listing. The helper reads the running
i3 configuration through i3-msg on each invocation. It uses Python 3 and
the shared Dmenu palette. It supports the single-line bindsym directives
and named modes in this profile. Add a `# Key: Description` line directly
above a binding to name it. Unlabelled exec actions hide their shell
arguments. Reload i3 after editing the configuration.

Picom uses the normal GLX profile. The experimental desktop CRT shaders,
switcher and Super+Shift+F12 binding have been retired. The independent
Cool Retro Term launcher remains available.

### Build and verify

Use a Debian 13 build environment with rustc 1.85 or later, Cargo, a C linker
and Rust standard libraries. The first build needs the locked crates in the
Cargo cache or access to crates.io. Building is separate from desktop setup.
Run from the repository root as the desktop user.

```sh
cargo test --locked --manifest-path rust/Cargo.toml
cargo build --release --locked --manifest-path rust/Cargo.toml
python3 -IB tests/bench_battery.py rust/target/release/i3-battery-icons
./install-tools.sh --dry-run
./install-tools.sh --apply
~/.local/bin/magicbook check
```

An absolute `CARGO_TARGET_DIR` overrides `rust/target` in the installer. Adjust
the benchmark path too. To measure new i3status/filter pairs on this laptop,
append `--live-config "$HOME/.config/i3status/config"` to the benchmark. It
expects the five-second battery profile. The benchmark owns and terminates
only the processes it launches. The ordinary test suite is offline. Rust unit
tests are a separate command so a configuration-only host needs no compiler.

The tools installer copies two release executables and the battery wrapper into
the current user's home with file recovery. It never installs packages, edits
i3 or reloads a desktop. Review the artifacts first. The i3 bar stanza in
[the profile](configs/i3/config) shows the status command. Keep the Python
fallback in the desktop manifest. To temporarily use it, move the native binary
out of `~/.local/libexec/magicbook/i3-battery-icons` and start a fresh bar
pipeline. Changing a file alone does not replace a running process.

`magicbook check` inspects the built-in profile list, literal i3 helper paths,
selected executable and asset availability and possible duplicate launch
routes at standard XDG paths. It never runs desktop commands. Exit status 0
allows warnings, 1 means failed checks and 2 means invalid usage or HOME.
It does not compare file contents or prove which autostart entries ran.
Rebuild after changing the manifest or its source files.

### Optional Alacritty trial

Launch `alacritty` or select **Alacritty (trial)** to try the separate
terminal. Xfce Terminal keeps Super+Return and all existing application
bindings. The [trial guide](configs/alacritty/README.md) covers the
static muted-gold profile, user installation, rollback and test commands.

### Experimental file manager

Open MagicBook Files with **Super+Ctrl+E** or run `magicbook-files ~/Downloads`.
This optional GTK4 application manages local files and browses GVfs servers. Press F1 for
shortcuts, Ctrl+1 for icons, Ctrl+2 for details and Ctrl+Shift+N to create
a folder. Drag across empty space to select items. Drag a name or icon to
transfer them. Ctrl+Z undoes local operations across tabs. Ctrl+K connects
to a server. Cross-filesystem moves verify the copy before source cleanup.
Super+E and directory links still open Thunar. See the
[keyboard guide, operation limits and tests](rust/files/README.md).

### System management CLI

Use `magicbook doctor` for a short list of problems and `magicbook status`
for the full snapshot. Both run once and exit. No polling service is needed.

| Command | What it checks |
|---|---|
| `magicbook check` | Static checks of the installed desktop and likely launch conflicts |
| `magicbook drift` | Content of 15 user files and two system files against this build |
| `magicbook status system` | OS, kernel, architecture, uptime, available memory and free swap |
| `magicbook status storage` | Root filesystem, zram usage, allocated RAM, algorithm and swap priority |
| `magicbook status power` | AC, battery state, charge policy, hardware limits and panel brightness |
| `magicbook status desktop` | Current user's desktop processes, Rust battery filter and palette snapshot |
| `magicbook status display` | XRandR connectors, active geometry, saver and keep-awake consistency |
| `magicbook status services` | Selected system and user units, current state and boot enablement |
| `magicbook status network` | NetworkManager's reported connectivity and Wi-Fi switch |
| `magicbook status audio` | PipeWire Pulse output channel levels and default output and microphone mute flags |
| `magicbook doctor` | Static checks, drift and runtime warnings or failures together |

Append `--json` to any report. For example, `magicbook status power --json`
emits one JSON object. Schema 1 has command, schema, errors, warnings and
items. Each item has section, key, level, detail and data. The JSON doctor
includes successful items too. Read level and data for automation. Detail is
intended for humans. Exit 0 allows warnings, 1 indicates failures, and 2
indicates invalid report syntax. An unavailable probe is a warning. Multiple
sessions can produce more than one process per user. Check actual instances
before changing autostart entries.

On Huawei WMI machines, `magicbook status power` compares effective TLP
settings with the limits reported by the controller. BAT1 and WMI are
two views of the same thresholds. The optional UPower row labels its
preset separately and says whether it is enabled. The CLI reads the current
battery state once. A battery already above the limit can discharge normally.
Charging above it or a policy mismatch appears in `magicbook doctor`.
Readback alone cannot verify that charging stops.

The [opt-in Huawei setup](tools/huawei-charge.py) is separate from the CLI
and distribution installer. See [scope and rollback](SAFETY.md#huawei-battery-profile)
before applying this laptop-specific 40/80 policy.

The build uses [the same manifest](lib/desktop-files) as installation.
The baseline also covers touchpad and zram configuration. The CLI renders
the two home-directory templates before comparison. A managed palette is
accepted only when the saved active fields match and restoring their old
values reproduces the embedded file. Drift reports names and reasons,
without printing file contents or overwriting edits. A deliberate local
edit still counts as drift. Review the source before rebuilding. Rebuilding
changes the comparison baseline.

#### Explicit desktop controls

These examples are dry runs. Omit the final flag to perform the action.

```sh
magicbook awake on --dry-run
magicbook brightness set 35 --dry-run
magicbook audio set 25 --dry-run
magicbook audio mute --dry-run
magicbook display apply --dry-run
```

Keep-awake accepts on, off and toggle. Brightness accepts whole percentages
from 1 to 100. The CLI and hardware keys require one usable backlight.
They round the 1% floor up to a whole device unit. The keys step by 5%.
The Control Center hides the control when selection is ambiguous. Audio accepts 0 to 100 for the default
output, plus mute and unmute. Changing volume leaves the mute flag alone.
Display apply delegates to the verified monitor-setup helper. In an X
session its dry run probes the outputs and shows the proposed command.
Without DISPLAY it reports that the layout cannot be previewed. Other
dry runs validate parameters and executable selection. Hardware acceptance
can only be checked after an actual request. See [control boundaries](SAFETY.md#system-reports-and-controls).

Run `python3 -IB tests/system_cli.py rust/target/release/magicbook` after
building. This exercise uses a disposable home, checks JSON and invokes
the controls only with dry-run or invalid arguments. It expects the
desktop control executables to be installed.

### Desktop palettes

Press **Super+T** or run `magicbook theme pick` to open Dmenu. Select a
palette to see a sample in the confirmation menu. Choose Apply to switch, or press Escape
to leave the desktop unchanged. Cancel is selected by default.

**Muted Gold remains the default.** The ten launch palettes are embedded in
the Rust CLI. The desktop keeps the last applied settings across logins. A
configuration-only installation uses the default colors until you install
the native tools. Opening the picker never resets an existing palette.

| Picker label | CLI name | Background | Foreground | Accent | GTK |
|---|---|---|---|---|---|
| Muted Gold | `muted-gold` | `#191714` | `#c8b58f` | `#b5a07a` | Dark |
| Eclipse | `eclipse` | `#101114` | `#E4E6EB` | `#A49BBF` | Dark |
| Slate | `slate` | `#171D23` | `#DCE2E6` | `#8CA7B8` | Dark |
| Dune | `dune` | `#282724` | `#D8CBB4` | `#C18A70` | Dark |
| Porcelain | `porcelain` | `#F2F0EB` | `#292D32` | `#4567AE` | Light |
| Section 9 | `section-9` | `#1B211F` | `#D0D8C5` | `#A3B58B` | Dark |
| Hangar | `hangar` | `#141C29` | `#E4DCC8` | `#8DAFC5` | Dark |
| Signal | `signal` | `#211D28` | `#DCD5CD` | `#C99A62` | Dark |
| Porcelain Dark | `porcelain-dark` | `#161616` | `#E8E3DA` | `#7A8EA3` | Dark |
| Phosphor | `phosphor` | `#141A15` | `#BCC9A7` | `#A4BD7C` | Dark |

Harbor and Paper remain available by their old CLI names for existing
scripts. The picker and list show the launch selection and any local
profiles. The Restore entry appears when a recovery snapshot exists.

```sh
magicbook theme list
magicbook theme status
magicbook theme preview section-9
magicbook theme apply section-9
magicbook theme preview restore
magicbook theme restore palette
```

List and preview show swatches on a color terminal unless NO_COLOR is set.
Preview shows the changes grouped by file and terminal property. Apply
updates i3 borders and workspaces, i3bar, i3status, Dmenu and the power menu,
the Xfce Terminal palette and the GTK 3 and 4 dark preference. The manager
uses [Xfconf](https://docs.xfce.org/xfce/xfconf-query) for the terminal and
reloads i3 once on a successful switch. GTK applications can override the
preference and some need reopening. Icon sets, fonts, wallpaper, Picom and
cursors stay independent. See [palette recovery](SAFETY.md#palette-changes).

Choosing muted-gold explicitly requests dark GTK. Restoring the original
settings reinstates the previous GTK preference, including the absence of
that key. A second palette change keeps the same original recovery point.

#### Custom palettes

The [built-in profiles](rust/themes) are embedded in the CLI. To start
a local variant, save the validated JSON under a new name. This example
refuses to overwrite an existing file.

```sh
mkdir -p ~/.config/magicbook/themes
(set -C && magicbook theme export slate > ~/.config/magicbook/themes/my-slate.json)
magicbook theme preview my-slate
```

Use up to 48 lowercase ASCII letters, numbers and hyphens, without a
leading hyphen. The names normal, crt and restore are reserved. Built-in
names take precedence. Keep all keys, use six-digit #RRGGBB colors, set
dark to true or false and supply 16 ANSI colors in terminal order. The
manager checks eight desktop text/background combinations for at least
4.5 to 1 contrast. This is a project threshold. Terminal applications can
choose other pairs. JSON profiles carry data only.

For an isolated test run `bash tests/theme.sh rust/target/release/magicbook`
with Xvfb, xauth, D-Bus, i3, Dmenu, xfconf-query, GTK 3 and 4, libXtst
xwininfo and Python 3. The test has a private session bus, i3 instance and home.

### Optional resources

The i3 configuration uses Terminess Nerd Font Mono and FontAwesome. Provide
the custom font separately or select a local monospace family. The separate
CRT terminal launcher needs cool-retro-term and its named profile. Personal
themes, fonts and application databases remain outside the deployable
manifest pending redistribution review.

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
it does not exercise a signed refresh or a transaction.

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
The shell still uses Neovim as its default editor. `killall` and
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
modified, and host APT configuration hooks are not loaded. A real install
uses the system dpkg database and persists APT's installation reasons in
`/var/lib/apt/extended_states`. This keeps automatically installed dependencies
distinguishable from packages requested explicitly. File recovery does not
undo those changes.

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
live files retain the existing repository version and are reported. Home paths in i3status
are normalized literally to `__HOME__`, preserving custom surrounding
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

- At login or on Super+Shift+M, monitor-setup probes RandR once. It
 preserves active arrangements on generic machines. If exactly one eDP,
  LVDS or DSI panel is active and one other output is connected but off,
  it uses the preferred mode to the right and verifies the resulting layout.
  A desktop or VM without a recognized panel keeps its existing layout. No hotplug daemon runs. After connecting
  or removing a display, press the shortcut to check again.
- Preview with `magicbook display apply --dry-run` or
  `~/.local/bin/monitor-setup --dry-run`. Inspect the result with
  `magicbook status display`. The default pair is eDP-1 and HDMI-1.
  The helper chooses the closest advertised 2560×1440 rate within 0.01 Hz
  of 59.95. It preserves the external layout for unknown connections,
  unsupported modes or an active third screen. A third active output also
  prevents primary changes. An inactive laptop panel must be enabled and checked
  before a fresh external plan can be made.
- Use `MAGICBOOK_INTERNAL_OUTPUT`, `MAGICBOOK_EXTERNAL_OUTPUT`,
  `MAGICBOOK_HDMI_MODE` and `MAGICBOOK_HDMI_RATE` for another pair.
  Check `xrandr --query` for connector names and rates first. For example,
  `MAGICBOOK_EXTERNAL_OUTPUT=DP-1 magicbook display apply --dry-run`
  previews a DisplayPort layout for this invocation only.
- Run `python3 -IB tests/display.py` for simulated layouts. With Xvfb and
  xauth available, `tests/display_x11.sh rust/target/release/magicbook`
  checks preview, primary selection and repeat application on a private
  server. An optional second argument is a trusted previous helper for a
  40-pair warm timing comparison.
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
and zsh-completions are optional extras. The standalone shell installer
uses existing local plugins. New live images include the pinned
[fzf-tab runtime](tools/live/fzf-tab/SOURCE.md) for searchable Tab completion.
The conditional `~/.local/opt/nvim-linux-x86_64/bin/nvim` PATH entry remains; Debian
Neovim is the fallback. This path is intentionally architecture-specific.

Super+D launches `sudo lazydocker`; Super+H launches `lazyssh`. These existing
shortcuts require optional tools and may fail until you install/review them yourself.
LazyDocker runs with elevated privileges by this existing binding; assess that
choice before using it. Super+C opens VS Code. Shell editor aliases still use Neovim.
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
| Missing shortcut | `command -v lazydocker lazyssh code magicbook magicbook-files`; optional-tool absence is not an installer failure |
| Fonts/status | Debian `fonts-font-awesome`, the rendered i3status path and `pactl info` |

This repository contains configuration backups and tool sources. Use a separate file backup
for personal documents and secrets, and a tested full disk image for partitions,
bootloader, firmware state and whole-system recovery.
