# MagicBook Files 0.3 · experimental

Start with **Super+Ctrl+E**, `magicbook-files` or `magicbook-files ~/Downloads`.
Manage local files and browse servers with GVfs. Super+E and the system directory handler
still open Thunar. F1 and the sidebar’s Shortcuts button open the keyboard guide.

## Using Files

* Click the grid/list button to change views. The two views share selection,
  sorting, filters and preview state. Click a column header to change sorting.
* Drag from unused space across items to draw a selection rectangle.
  Ctrl-click toggles items and Shift-click selects a range. Drag an icon or
  filename to transfer the selection. Drop on a folder, Places shortcut or
  the current folder background, then choose Copy here, Move here or Cancel.
  A drop onto an ordinary file targets its containing folder.
* Right-click a file, a folder, a selection or the background for different
  actions. A right-click inside a selection keeps the group together.
  Enter or double-click opens a folder or launches a regular file through
  the desktop’s default handler. Space previews it inside Files.
* Each tab has independent history, filters, view and selection. Reopening a
  closed tab restores its location. Closing the last tab closes the window.

## Undo and recovery

Press **Ctrl+Z** outside a text field, click the footer arrow or choose Undo
from a context menu. Hover the arrow to see the next action. Each window keeps
32 batches in memory across its tabs. Closing the window discards this history.

* Create, copy and duplicate undo sends the resulting items to Trash after
  comparing their names, identities, metadata and directory contents with
  the recorded state. This requires working Trash support. Files never
  substitutes permanent deletion.
* Rename and move undo return the recorded item to its previous location.
  The original name must be free. Trash undo locates the actual local Trash
  record and restores the item if it can be identified unambiguously. If
  unavailable, use the desktop Trash tool. Emptying Trash removes that option.
* If a batch stops, the completed items are still eligible for undo. Undo
  works in reverse order and stops on a conflict. Choose **Keep for retry**
  to fix the conflict first, or **Forget this undo** to reach older actions.
  A move to another filesystem changes inode identity. An older action on
  that same item can therefore require manual recovery.
* Undo is not a backup. It cannot undo edits in other applications, recover
  from a crash, or guarantee safety against concurrent writers.

## Moving between filesystems

Cut and paste or choose **Move here** after a drop. Moving on one filesystem
uses Linux no-replace rename. On a device boundary Files uses Debian’s
`/usr/bin/cp` in archive mode to stage a private copy on the destination.
It checks paths, file types, ownership, permissions, sizes, symlink targets
and regular file bytes. It syncs the copy and publishes it without overwriting
an existing item. Only then does it recheck the trees and remove verified
source entries individually. Cross-filesystem undo follows the same rules.

Leave both drives connected until completion. Allow room for a complete copy
and time for verification. Filesystems that cannot reproduce the required
metadata, special files and nested filesystems may be refused. A failed
cleanup can leave both copies or a partial source tree. Check both locations
before retrying. An interruption may leave a hidden `.magicbook-move-…`
staging folder. This operation is not atomic across devices.

## Browsing servers

Choose **Connect…** in Places or press **Ctrl+K**. Enter a server URI and
press Enter. Ctrl+L and the command line also accept server URIs.

| Service | Example |
|---|---|
| SFTP | `sftp://user@server.example/home/user/` |
| SMB | `smb://server.example/share/` |
| WebDAV over TLS | `davs://server.example/files/` |
| FTP over TLS | `ftps://server.example/` |

The available protocols depend on the session’s GVfs backends. The parser also
accepts `dav`, `ftp` and `ftpis`. Prefer encrypted connections. Omit passwords,
queries and fragments from addresses. GTK handles sign-in when required.
Use **F5** for remote updates. Tabs, breadcrumbs, history, filtering, sorting,
copy location and the metadata inspector work on remote locations.

Remote URI browsing does not offer file mutations, file transfers or automatic
content previews. Opening a file hands its URI to the desktop handler, which
may have its own write permissions. GVfs mounts are shared with the desktop
and may remain connected after closing a tab. Manage them with the desktop’s
mount controls. Ordinary paths to already mounted volumes use local operations.

## Keyboard reference

| Keys | Action |
|---|---|
| Ctrl+1 / Ctrl+2 or Ctrl+3 | Grid / detailed list |
| Alt+1 / 2 / 3 | Sort by name, size or date. Repeat to reverse |
| Alt+Left / Right / Up / Home | Back, forward, parent, home |
| Backspace | Parent outside text fields |
| Ctrl+L / Ctrl+K | Enter a location / connect to a server |
| Ctrl+Z | Undo the last file operation in this window |
| Ctrl+F, Ctrl+I or / | Filter this folder by case-insensitive substring |
| Enter or Down in filter | Focus results |
| Ctrl+H | Toggle hidden entries |
| Ctrl+Shift+N / F2 | Create a folder / rename one item |
| Ctrl+X / C / V | Cut, copy, paste |
| Ctrl+D / Ctrl+Alt+C | Duplicate / copy paths as text |
| Delete | Confirm moving to Trash |
| Ctrl+A / Ctrl+Shift+A | Select all / invert the visible selection |
| Ctrl+S | Select displayed names by shell pattern such as `*.png` |
| Shift+F10 or Menu | Selection or background context menu |
| Ctrl+O or Enter | Open the first selected item |
| Space or F11 / Alt+Enter | Toggle preview / show inspector |
| Escape | Dismiss active controls, then clear selection |
| F5 or Ctrl+R / F9 | Reload / toggle Places |
| F4 or Shift+F4 | Open the Debian terminal in this folder |
| Ctrl+T / Ctrl+W / Ctrl+Shift+T | New tab / close tab / reopen last closed folder |
| Ctrl+Tab / Ctrl+Shift+Tab | Next / previous tab. Ctrl+PageDown and Ctrl+PageUp also work |
| Ctrl+N / Ctrl+Q | New window / close window |

The [Thunar user guide](https://docs.xfce.org/xfce/thunar/working-with-files-and-folders)
informed pattern selection, context menus and terminal access. The
[Dolphin command reference](https://docs.kde.org/stable_kf6/en/dolphin/dolphin/command-reference.html)
informed duplicate, copy location, invert selection and tab recovery. Ctrl+2
uses Thunar’s detailed view. There is no separate compact mode.

The command line accepts one folder path or URI. Use `./-name` for a folder beginning
with a dash. The location editor accepts local file URIs too. Directory
entries preserve their original filename bytes independently of their labels.
Editing a path as text cannot represent every possible byte sequence.

## Boundaries

* Work on trusted local folders. This is an experimental file manager,
  without a sandbox or persistent recovery journal. Already mounted paths are accessible under normal permissions.
  Text paths and patterns use display text. Transfers retain filename bytes.
* File work runs off the UI thread. Jobs stop at the first error. A batch
  can leave earlier changes and incomplete copies. Never assume a whole
  batch succeeded. Existing destinations are refused, including symlinks.
  Ctrl+X marks a move within the
  same window, including its tabs. Other consumers receive file copies.
  Outbound drag offers copy. Local drops always ask before moving anything.
* Ordinary folder copies create private directories, copy regular files with ordinary
  permission bits subject to umask, reproduce symlinks and reject special
  files and excessive nesting. Copies do not preserve ACLs, extended attributes,
  ownership, timestamps or hard-link relationships. Avoid changing the source
  tree during a transfer. Leave the window open while a job is running.
* Delete asks for confirmation and uses GIO Trash only. The default response
  cancels. If unavailable, Files reports failure. Use Undo or the desktop’s
  Trash tool to restore items. Shift+Delete does not permanently delete anything.
* The inspector reads regular files on demand. Link rows and special files
  show metadata only. A preview opens with O_NOFOLLOW and O_NONBLOCK and
  checks the opened descriptor. UTF-8 text is limited to 16 KiB. PNG and JPEG
  previews accept up to 8 MiB encoded, eight million pixels and 8192 pixels
  per side. The decoder gets a 64 MiB allocation limit and the result fits
  within 480 × 480. These limits do not cap whole-process memory or time.
  Decoding runs in process. Avoid untrusted media during this experiment.
* One preview can run at a time. Stale results are ignored. A slow read can
  delay later previews. There is no persistent thumbnail cache.
* [GIO enumeration](https://docs.gtk.org/gio/method.File.enumerate_children_async.html)
  is cancellable. A navigation generation rejects late results. The first
  batch of up to 128 rows is provisional. Subsequent batches of 512 accumulate
  until one final insertion, reducing repeated sort work. The
  [GTK list](https://docs.gtk.org/gtk4/section-list-widget.html) recycles row
  widgets but still retains metadata proportional to the entry count.
  The GIO monitor batches changed paths at 160 ms intervals, including both
  sides of renames. Only affected paths are queried and changed rows patched.
  Use F5 for a full rescan if an event is missed or watching is unavailable.
* On launch, validated i3 background, statusline and focused_workspace color
  values supply the palette. Reopen after a theme change. With neither
  GSK_RENDERER nor GDK_DISABLE set, this process selects Cairo and disables
  GL and Vulkan. Test the toolkit default with `GDK_DISABLE='' magicbook-files`.
  See [GTK runtime settings](https://docs.gtk.org/gtk4/running.html).
  No renderer preferences are written to the session.

## Build and install separately

Use Rust and Cargo 1.85 or later, a C linker, pkg-config, GTK 4.12 or later
with development files (Debian libgtk-4-dev), Python 3 and desktop-file-utils.
The GUI has its own Cargo.lock and does not pull GTK into the CLI build.
Run from the repository root as the desktop user.

```sh
cargo build --release --locked --manifest-path rust/files/Cargo.toml
cargo test --release --locked --manifest-path rust/files/Cargo.toml
./install-files.sh --dry-run
./install-files.sh --apply
magicbook-files --help
```

If using CARGO_TARGET_DIR, export the same absolute directory for Cargo and
the installer. The installer validates the launcher and uses the project's
file recovery helpers for ~/.local/bin/magicbook-files and
~/.local/share/applications/local.magicbook.Files.desktop. The desktop entry
advertises no MIME types. For rollback, inspect manifest.tsv and restore.sh in
the printed recovery directory before running that restore script as the
same user. Review newer changes first.

## Isolated integration tests

Use Xvfb, xauth, xwininfo, dbus-run-session, Python 3 with PyGObject and
GdkPixbuf, libX11, libXtst, xdotool and i3. Thunar and xfconf-query are
needed only for comparison benchmarks. Allow space for
100,000 temporary files. The harness creates a private home, display and
session bus, then removes the fixtures. Run the wrapper, never the Python
driver on a live session.

```sh
app="$HOME/.local/bin/magicbook-files"
tests/files.sh "$app" exercise
tests/files.sh "$app" interactions
tests/files.sh "$app" cross
tests/files.sh "$app" remote
tests/files.sh "$app" tiling
tests/files.sh "$app" bench
tests/files.sh thunar bench
tests/files.sh "$app" large
```

The cross test needs a writable /dev/shm on a filesystem distinct from
TMPDIR. The remote test needs gvfs-backends and starts a WebDAV fixture
on loopback in a private D-Bus session. The additional cross-device Rust
unit test is opt-in. With a suitable TMPDIR, run
`cargo test --release --frozen --manifest-path rust/files/Cargo.toml -- --include-ignored`.

Set FILES_TEST_CAPTURES to an existing absolute directory for optional PNG
captures of the synthetic desktop (requires Gdk 3 introspection).
MAGICBOOK_FILES_METRICS=1 enables diagnostic timings on stderr, including
first batch and fully sorted model since navigation began. Neither measures
paint time. The benchmark samples only the application process. Test under
real i3 and Picom with typical content before drawing hardware conclusions.

## Private live image

The second private image installs a separate magicbook-files package with
GVfs backends, accessible via Super+Ctrl+E or Applications in Super+M.
Super+E and the directory MIME association stay with Thunar. The live
overlay is disposable. Use only synthetic data for testing.
