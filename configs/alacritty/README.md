# Alacritty side-by-side trial

Run `alacritty` from a terminal or Dmenu, or select **Alacritty (trial)** in
an application menu. Super+Return still starts Xfce Terminal. Use i3 to
place the two windows next to each other. Alacritty inherits the account
shell. The test profile sets Terminess Nerd Font Mono at 18 pt, 10,000
scrollback lines and a static copy of the muted-gold ANSI palette.
`magicbook theme` still manages Xfce. Its palette changes do not update
this standalone TOML file.

| Task | In Alacritty |
|---|---|
| Copy or paste | Ctrl+Shift+C or Ctrl+Shift+V |
| Scroll one page | Shift+Page Up or Shift+Page Down |
| Search forward or backward | Ctrl+Shift+F or Ctrl+Shift+B |
| Increase, decrease or reset size | Ctrl+Plus, Ctrl+Minus or Ctrl+0 |
| Start in a folder | `alacritty --working-directory "$HOME/Downloads"` |
| Run a program | `alacritty -e nvim` |

Use i3 windows or a multiplexer for multiple sessions. Alacritty takes a
program and separate arguments after `-e`. Existing Xfce shortcuts with
a quoted command string cannot be transferred verbatim. Check remote
hosts for `alacritty` terminfo before relying on terminal applications
over SSH. The local Debian ncurses-term entry is sufficient locally.
Both terminals use the normal Picom profile.

## Optional user installation

From the repository root on Debian 13 amd64, supply the Debian archive
`alacritty_0.15.1-3_amd64.deb`. Verify the package hash against trusted
Debian metadata. The helper pins the reviewed SHA-256, requires the
font, terminfo, desktop-file-utils, Python 3 and default XDG directories,
and uses a temporary directory for verification even in dry-run mode.

```sh
./install-alacritty.sh --dry-run "$archive"
./install-alacritty.sh --apply "$archive"
alacritty --version
```

The helper refuses to overwrite differing files. It places the executable
in ~/.local/bin, the profile in ~/.config/alacritty and the launcher, icon
and copyright file in ~/.local/share. APT does not update this copy.
Before adopting a system package, review the backup manifest, save any
later edits and use its matching restore.sh to avoid PATH shadowing.
The optional files are outside the desktop installer and CLI drift list.

## Repeat the comparison

With Xvfb, xauth, dbus-run-session, i3, Picom, Xfce Terminal, xfconf-query,
xclip, Python 3, PyGObject, GDK 3 and libXtst, run the following commands.
The wrapper uses a disposable home and display. The Python driver sends
synthetic input and must only run through the wrapper.

```sh
tests/terminal.sh "$HOME/.local/bin/alacritty" view
tests/terminal.sh "$HOME/.local/bin/alacritty" bench
TEST_XRENDER=1 tests/terminal.sh "$HOME/.local/bin/alacritty" view
TEST_XRENDER=1 tests/terminal.sh "$HOME/.local/bin/alacritty" bench
```

Use TERMINAL_CAPTURES with an existing absolute directory for optional
screenshots. The original GLX checks detected an unreadable right pane
on this Xvfb setup. XRender is an isolated diagnostic fallback. Never
infer hardware frame rates from llvmpipe. In the JSON lines, discard run
zero as warm-up. Compare readiness, synthetic key delivery and output
processing separately. Readiness includes a Python child. The trace ends
at the terminal's cursor-position reply. None measures first paint.
