"""Smoke tests and process snapshots. Run only through tests/files.sh."""
from pathlib import Path
import ctypes as c
import os
import re
import subprocess as sp
import sys
import time

home = Path.home()
assert home.name == "test home" and home.parent.name.startswith("tmp.")
assert os.environ["DISPLAY"] != os.environ["ORIGINAL_DISPLAY"]
assert os.environ["DBUS_SESSION_BUS_ADDRESS"] != os.environ["ORIGINAL_BUS"]
assert Path(os.environ["XAUTHORITY"]).name == "Xauthority"
assert Path(os.environ["XDG_RUNTIME_DIR"]).parent == home.parent
binary = Path(sys.argv[1])
mode = sys.argv[2]
thunar = binary == Path("/usr/bin/thunar")
if thunar:
    for k, kind, value in [
        ("last-window-width", "int", "1000"),
        ("last-window-height", "int", "640"),
        ("last-view", "string", "ThunarDetailsView"),
        ("last-show-hidden", "bool", "false"),
        ("last-sort-column", "string", "THUNAR_COLUMN_NAME"),
        ("last-sort-order", "string", "GTK_SORT_ASCENDING"),
        ("last-image-preview-visible", "bool", "false"),
        ("misc-thumbnail-mode", "string", "THUNAR_THUMBNAIL_MODE_NEVER"),
    ]:
        sp.run(["xfconf-query", "-c", "thunar", "-p", "/" + k, "-n", "-t", kind,
                "-s", value], check=True)


def capture(name):
    if "FILES_TEST_CAPTURES" not in os.environ:
        return
    import gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    root = Gdk.get_default_root_window()
    img = Gdk.pixbuf_get_from_window(root, 0, 0, root.get_width(), root.get_height())
    img.savev(str(Path(os.environ["FILES_TEST_CAPTURES"]) / (name + ".png")), "png", [], [])


def mapped(proc):
    for _ in range(400):
        assert proc.poll() is None, proc.returncode
        tree = sp.check_output(["xwininfo", "-root", "-tree"], text=True)
        for row in tree.splitlines():
            if re.search(r'\d{3,4}x\d{3,4}\+', row) and ("Thunar" in row or "MagicBook Files" in row):
                return row.strip().split()[0]
        time.sleep(.01)
    raise AssertionError("no application window")


def fixture(count):
    folder = home / ("Library-" + str(count))
    folder.mkdir()
    for i in range(count):
        name = (".hidden-" if i % 10 == 0 else "Document-") + f"{i:06}.txt"
        (folder / name).touch()
    return folder


def measure(folder):
    t0 = time.monotonic()
    metrics = home / "measure.log"
    with metrics.open("w") as log:
        proc = sp.Popen([binary, folder], stderr=log)
    try:
        win = mapped(proc)
        elapsed = (time.monotonic() - t0) * 1000
        time.sleep(2)
        geometry = sp.check_output(["xwininfo", "-id", win], text=True)
        assert "Map State: IsViewable" in geometry
        print(re.search(r"Width: (\d+)", geometry)[1], re.search(r"Height: (\d+)", geometry)[1])
        if not thunar:
            expected = int(folder.name.split("-")[1])
            for _ in range(400):
                if f"visible={expected*9//10} total={expected}" in metrics.read_text():
                    break
                assert proc.poll() is None, metrics.read_text()[-500:]
                time.sleep(.1)
            else:
                raise AssertionError(metrics.read_text()[-500:])
            print(metrics.read_text().strip(), flush=True)
        smaps = Path(f"/proc/{proc.pid}/smaps_rollup").read_text()
        mem = dict(re.findall(r"^(Pss|Rss):\s+(\d+)", smaps, re.M))
        print(binary.name, folder.name, "window ms", round(elapsed, 1), "KiB", mem, flush=True)
        capture(binary.name + "-" + folder.name)
        if mode == "large":
            stat = Path(f"/proc/{proc.pid}/stat")
            ticks = sum(map(int,stat.read_text().split()[13:15]))
            time.sleep(2)
            print("CPU ticks in 2s after ready", sum(map(int,stat.read_text().split()[13:15]))-ticks)
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=4)


if mode == "bench":
    for count in [100, 10000]:
        folder = fixture(count)
        for _ in range(3):
            measure(folder)
elif mode == "large":
    measure(fixture(100000))

def exercise():
    assert not thunar
    from gi import require_version
    require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    for n in ("Documents", "Desktop", "Downloads", "Pictures", "Music", "Videos"):
        (home / n).mkdir()
    start = home / "Documents"
    (start / "Design").mkdir()
    (start / "Notes").mkdir()
    (start / "Test denied").mkdir(mode=0)
    (start / "Archive").mkdir()
    (start / "Archive" / "one.txt").write_text("Example")
    (start / ".dotfile").touch()
    (start / "Project brief.md").write_text("# Project brief\n\nReview the new file navigator and record first impressions.\n\n- Explore folders\n- Check search and keyboard controls\n- Compare memory use\n")
    img = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 80, 40)
    img.fill(0x82C5B2FF)
    img.savev(str(start / "Seaside.png"), "png", [], [])
    (start / "Roadmap.txt").write_text("Pick a folder to explore.")
    (start / "Link").symlink_to(start / "Archive", target_is_directory=True)
    (start / "Brochure.pdf").write_bytes(b"PD\0F")
    raw = os.path.join(os.fsencode(start), b"Work-\xff")
    os.mkdir(raw)
    (Path(os.fsdecode(raw)) / "ok.txt").touch()
    before = [(f.name, f.lstat().st_mtime_ns) for f in start.iterdir()]
    big = fixture(10000)
    log = home / "metrics"
    x = c.CDLL("libX11.so.6")
    xt = c.CDLL("libXtst.so.6")
    x.XOpenDisplay.restype = c.c_void_p
    display = c.c_void_p(x.XOpenDisplay(None))
    assert display

    def key(symbol, modifier=None):
        if isinstance(symbol, str):
            symbol = ord(symbol)
        def send(sym, pressed):
            code = x.XKeysymToKeycode(display, sym)
            assert code
            xt.XTestFakeKeyEvent(display, code, pressed, 0)
        if modifier:
            send(modifier, 1)
        send(symbol, 1)
        send(symbol, 0)
        if modifier:
            send(modifier, 0)
        x.XSync(display, 0)
        time.sleep(.04)

    ctrl, alt, enter, esc = 0xffe3, 0xffe9, 0xff0d, 0xff1b

    def type_text(text):
        for char in text:
            key(char)

    def wait(pattern):
        for _ in range(240):
            assert proc.poll() is None, log.read_text()
            if re.search(pattern, log.read_text()):
                time.sleep(.12)
                return
            time.sleep(.03)
        raise AssertionError((pattern, log.read_text()[-1300:]))

    def search(q):
        key("f", ctrl)
        key("a", ctrl)
        type_text(q)
        key(enter)
        time.sleep(.16)

    def location(name):
        key("l", ctrl)
        type_text(name)
        key(enter)

    with log.open("w") as out:
        proc = sp.Popen([binary, start], stderr=out)
        try:
            win = int(mapped(proc), 16)
            x.XSetInputFocus(display, win, 2, 0)
            xt.XTestFakeMotionEvent(display, 0, 1180, 740, 0)
            x.XSync(display, 0)
            wait("ready generation=1 visible=10 total=11")
            capture("files-start")
            key("1", ctrl)
            wait("grid=true")
            capture("files-grid")
            key("2", ctrl)
            wait("grid=false")
            key("3", alt)
            wait("sort Modified asc")
            key("3", alt)
            wait("sort Modified desc")
            key("2", alt)
            wait("sort Size asc")
            key("1", alt)
            wait("sort Name asc")
            key("h", ctrl)
            wait("filter visible=11")
            key("h", ctrl)
            search("project")
            key(0x20)
            wait("preview text")
            capture("files-text")
            key(0x20)
            search("seaside")
            key(0x20)
            wait("preview image")
            capture("files-image")
            key(0x20)
            search("archive")
            key(enter)
            wait("ready generation=2 visible=1 total=1")
            key(0xff51, alt)
            wait("ready generation=3 visible=10")
            key(0xff53, alt)
            wait("ready generation=4 visible=1")
            key(0xff52, alt)
            wait("ready generation=5 visible=10")
            search("work")
            key(enter)
            wait("ready generation=6 visible=1")
            key(0xff08)
            wait("ready generation=7 visible=10")
            search("denied")
            key(enter)
            wait("error generation=8 Permission denied")
            capture("files-denied")
            key(0xff51, alt)
            wait("ready generation=9 visible=10")
            location("missing")
            wait("error generation=10 Folder not found")
            key(0xff51, alt)
            wait("ready generation=11 visible=10")
            (start / "new").touch()
            wait("patch generation=11 visible=11")
            (start / "new").unlink()
            wait("patch generation=11 visible=10")
            key(0xffc2)  # F5
            wait("ready generation=12 visible=10")
            # An explicit navigation supersedes the large pending result.
            big.rename(home / "large")
            location("../large")
            key(0xff51, alt)
            wait("ready generation=14 visible=10")
            time.sleep(.7)
            assert "generation=13 visible" not in log.read_text().split("ready generation=14")[-1]
            assert sorted(before) == sorted((f.name, f.lstat().st_mtime_ns) for f in start.iterdir())
            key("q", ctrl)
            assert proc.wait(timeout=5) == 0
            assert "CRITICAL" not in log.read_text(), log.read_text()
            print("PASS navigation, previews, errors, non-UTF-8 directory, monitoring and cancellation")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=4)
            x.XCloseDisplay(display)
            print(log.read_text()[-1200:])


def interactions():
    assert not thunar
    start = home / "Library"
    start.mkdir()
    (start / "Archive").mkdir()
    for n in ("alpha", "bravo", "charlie", "delta"):
        (start / (n + ".txt")).write_text(n)
    log = home / "actions.log"
    def x(*args):
        sp.run(["xdotool", *map(str, args)], check=True, timeout=4)
        time.sleep(.16)
    def key(key):
        x("key", key)
    def drag(x1, y1, x2, y2):
        x("mousemove", x1, y1, "mousedown", 1)
        for step in range(1, 11):
            x("mousemove", x1 + (x2-x1)*step//10, y1 + (y2-y1)*step//10)
        x("mouseup", 1)
    def check(fn):
        for _ in range(40):
            if fn():
                return
            assert proc.poll() is None
            time.sleep(.05)
        capture("failed")
        raise AssertionError(log.read_text()[-900:])
    def focus_dialog():
        tree = sp.check_output(["xwininfo", "-root", "-tree"], text=True)
        windows = [line.split()[0] for line in tree.splitlines()
                   if re.search(r'\d{3,4}x\d{2,4}\+', line) and line.strip().startswith("0x")
                   and line.split()[0] != win]
        assert windows, tree[:1000]
        x("windowfocus", windows[0])
    with log.open("w") as out:
        proc = sp.Popen([binary, start], stderr=out)
        try:
            win = mapped(proc)
            x("windowfocus", win)
            check(lambda: "ready generation=1" in log.read_text())
            key("F1")
            focus_dialog()
            capture("shortcuts")
            key("Escape")
            x("windowfocus", win)
            # Dot-file churn must not navigate, steal focus or reset selection.
            key("ctrl+a")
            for i in range(3):
                (start / ".session-log").write_text("x" * (i+1))
                time.sleep(.23)
            assert log.read_text().count("ready generation=") == 1
            assert re.findall(r"selected=(\d+)", log.read_text())[-1] == "5"
            key("ctrl+shift+a")
            check(lambda: re.findall(r"selected=(\d+)", log.read_text())[-1] == "0")
            key("ctrl+s")
            focus_dialog()
            x("type", "*.txt")
            key("Return")
            x("windowfocus", win)
            check(lambda: re.findall(r"selected=(\d+)", log.read_text())[-1] == "4")
            key("ctrl+shift+a")
            key("ctrl+t")
            check(lambda: "tabs=2" in log.read_text())
            capture("tabs")
            key("ctrl+Tab")
            key("ctrl+w")
            check(lambda: log.read_text().count("tabs=1") == 2)
            key("ctrl+shift+t")
            check(lambda: log.read_text().count("tabs=2") == 2)
            key("ctrl+w")
            check(lambda: log.read_text().count("tabs=1") == 3)
            x("mousemove", 220, 155, "click", 3)
            capture("menu-item")
            check(lambda: "menu count=1" in log.read_text())
            key("Escape")
            x("mousemove", 450, 460, "click", 3)
            check(lambda: "menu count=0" in log.read_text())
            key("Escape")
            drag(410, 340, 310, 187)
            capture("rubber-list")
            check(lambda: re.findall(r"selected=(\d+)", log.read_text())[-1] == "3")
            key("ctrl+1")
            capture("grid-before")
            drag(780, 310, 330, 115)
            capture("rubber-grid")
            check(lambda: re.findall(r"selected=(\d+)", log.read_text())[-1] == "4")
            drag(373, 114, 237, 114)
            capture("drop")
            check(lambda: "drop accepted" in log.read_text())
            focus_dialog()
            key("Return")
            check(lambda: len(list((start / "Archive").iterdir())) == 4)
            x("windowfocus", win)
            key("ctrl+2")
            key("ctrl+shift+n")
            focus_dialog()
            x("type", "folder")
            key("Return")
            check(lambda: (start / "folder").is_dir())
            x("windowfocus", win)
            x("mousemove", 225, 155, "click", 1)
            key("F2")
            focus_dialog()
            x("type", "renamed")
            key("Return")
            check(lambda: (start / "renamed").is_dir())
            x("windowfocus", win)
            time.sleep(.35)
            x("mousemove", 225, 190, "click", 1)
            key("ctrl+c")
            x("mousemove", 225, 155, "click", "--repeat", 2, "1")
            time.sleep(.25)
            key("ctrl+v")
            check(lambda: (start / "renamed/alpha.txt").read_text() == "alpha" if (start / "renamed/alpha.txt").exists() else False)
            time.sleep(.35)
            key("ctrl+a")
            key("ctrl+x")
            key("alt+Up")
            time.sleep(.35)
            key("ctrl+shift+n")
            focus_dialog()
            x("type", "target")
            key("Return")
            x("windowfocus", win)
            time.sleep(.35)
            x("mousemove", 225, 190, "click", "--repeat", 2, "1")
            time.sleep(.25)
            key("ctrl+v")
            check(lambda: (start / "target/alpha.txt").exists() and not (start / "renamed/alpha.txt").exists())
            time.sleep(.35)
            key("ctrl+a")
            key("Delete")
            focus_dialog()
            key("Escape")
            x("windowfocus", win)
            assert (start / "target/alpha.txt").exists()
            key("ctrl+d")
            check(lambda: (start / "target/alpha (copy).txt").exists())
            time.sleep(.35)
            key("ctrl+a")
            key("Delete")
            focus_dialog()
            key("Tab")
            key("Return")
            check(lambda: not list((start / "target").iterdir()))
            assert (home / ".local/share/Trash/files/alpha.txt").read_text() == "alpha"
            x("windowfocus", win)
            key("alt+Up")
            time.sleep(.4)
            # Drag the name in details view onto the third folder and choose Move.
            drag(223, 227, 228, 190)
            check(lambda: log.read_text().count("drop accepted") == 2)
            focus_dialog()
            key("Tab")
            key("Return")
            check(lambda: (start / "target/alpha.txt").exists() and not (start / "alpha.txt").exists())
            x("windowfocus", win)
            time.sleep(.35)
            x("mousemove", 225, 119, "click", 3)
            capture("folder-menu")
            key("Escape")
            # Walk back through the complete history from a different tab.
            key("ctrl+t")
            time.sleep(.3)
            def undo(until):
                completed = log.read_text().count("operation complete")
                key("ctrl+z")
                check(lambda: log.read_text().count("operation complete") > completed)
                check(until)
            undo(lambda: (start / "alpha.txt").exists() and not (start / "target/alpha.txt").exists())
            undo(lambda: len(list((start / "target").iterdir())) == 2)
            undo(lambda: not (start / "target/alpha (copy).txt").exists())
            undo(lambda: (start / "renamed/alpha.txt").exists())
            undo(lambda: not (start / "target").exists())
            undo(lambda: not (start / "renamed/alpha.txt").exists())
            undo(lambda: (start / "folder").exists())
            undo(lambda: not (start / "folder").exists())
            undo(lambda: not list((start / "Archive").iterdir()))
            assert (start / "alpha.txt").read_text() == "alpha"
            key("ctrl+q")
            assert proc.wait(timeout=4) == 0
            assert not re.search("CRITICAL|WARNING|panicked", log.read_text()), log.read_text()
            print("PASS menus, rubber band in both views, four-file drag/drop, create, rename, copy, cut, tabs, patterns, duplicate, Trash, cancellation and nine cross-tab undo steps")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=4)
            print(log.read_text()[-1000:])


def cross_move():
    import tempfile
    start = home / "source"
    start.mkdir()
    source = start / "sample.txt"
    source.write_bytes(b"cross device" * 5000)
    log = home / "cross.log"
    with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="files-") as tmp:
        dest = Path(tmp) / source.name
        assert start.stat().st_dev != dest.parent.stat().st_dev
        with log.open("w") as out:
            proc = sp.Popen([binary, start], stderr=out)

        def x(*args):
            sp.run(["xdotool", *args], check=True, timeout=4)
            time.sleep(.2)

        def wait(pattern):
            for _ in range(100):
                assert proc.poll() is None, log.read_text()
                if re.search(pattern, log.read_text(), re.S):
                    return
                time.sleep(.05)
            raise AssertionError(log.read_text()[-800:])

        try:
            x("windowfocus", mapped(proc))
            wait("ready generation=1 visible=1")
            x("key", "ctrl+x")
            x("key", "ctrl+l")
            x("type", tmp)
            x("key", "Return")
            wait("ready generation=2 visible=0")
            x("key", "ctrl+v")
            wait("operation complete")
            assert not source.exists() and dest.read_bytes() == b"cross device" * 5000
            x("key", "ctrl+z")
            wait("operation complete.*operation complete")
            assert source.read_bytes() == b"cross device" * 5000 and not dest.exists()
            x("key", "ctrl+q")
            assert proc.wait(timeout=4) == 0
            assert not re.search("CRITICAL|WARNING|panicked",log.read_text()), log.read_text()
            print("PASS cross-filesystem Cut, Paste and Undo")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=4)


def remote():
    """A real GVfs mount against a private, loopback-only WebDAV fixture."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    class Handler(BaseHTTPRequestHandler):
        def do_OPTIONS(self):
            self.send_response(200)
            self.send_header("DAV", "1, 2")
            self.send_header("Allow", "OPTIONS, PROPFIND, GET, HEAD")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_PROPFIND(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            path = self.path.rstrip("/") + "/"
            children = {"/": ["/Folder/", "/note.txt"], "/Folder/": ["/Folder/one.txt"]}
            if path not in children:
                self.send_error(404)
                return
            paths = [path]
            if self.headers.get("Depth") != "0":
                paths.extend(children[path])
            parts = ['<?xml version="1.0" encoding="utf-8"?><D:multistatus xmlns:D="DAV:">']
            for p in paths:
                kind = "<D:collection/>" if p.endswith("/") else ""
                parts.append(f'<D:response><D:href>{p}</D:href><D:propstat><D:prop>'
                             f'<D:resourcetype>{kind}</D:resourcetype>'
                             '<D:getcontentlength>0</D:getcontentlength>'
                             '<D:getlastmodified>Wed, 01 Jan 2025 00:00:00 GMT</D:getlastmodified>'
                             '</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>')
            blob = ("".join(parts) + "</D:multistatus>").encode()
            self.send_response(207)
            self.send_header("Content-Type", "application/xml; charset=utf-8")
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    uri = f"dav://127.0.0.1:{server.server_port}/"
    log = home / "webdav.log"
    with log.open("w") as out:
        proc = sp.Popen([binary, home], stderr=out)

    def x(*args):
        sp.run(["xdotool", *args], check=True, timeout=4)
        time.sleep(.18)

    def wait(pattern):
        for _ in range(160):
            assert proc.poll() is None, log.read_text()
            if pattern in log.read_text():
                return
            time.sleep(.05)
        capture("remote-failed")
        raise AssertionError(log.read_text()[-1200:])

    try:
        x("windowfocus", mapped(proc))
        wait("ready generation=1")
        x("key", "ctrl+k")
        x("type", uri)
        x("key", "Return")
        wait("ready generation=2 visible=2")
        capture("remote")
        x("key", "Return")
        wait("ready generation=3 visible=1")
        x("key", "alt+Up")
        wait("ready generation=4 visible=2")
        x("key", "alt+Left")
        wait("ready generation=5 visible=1")
        x("key", "ctrl+shift+n")
        x("key", "alt+Home")
        wait("ready generation=6")
        x("key", "ctrl+q")
        assert proc.wait(timeout=4) == 0
        assert not re.search("CRITICAL|WARNING|panicked", log.read_text()), log.read_text()
        print("PASS WebDAV mount, listing, child, parent, history, read-only guard and home")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=4)
        sp.run(["gio", "mount", "-u", uri], timeout=5, check=False)
        server.shutdown()
        server.server_close()

if mode == "cross":
    cross_move()
elif mode == "remote":
    remote()
elif mode == "interactions":
    interactions()
elif mode == "exercise":
    exercise()
elif mode == "tiling":
    assert not thunar and "I3SOCK" not in os.environ
    wmconfig = home / "test-i3"
    wmconfig.write_text("# i3 config file (v4)\nfont pango:monospace 10\ndefault_border pixel 1\n")
    wm = sp.Popen(["/usr/bin/i3", "-c", wmconfig], stdout=sp.DEVNULL)
    try:
        time.sleep(.6)
        assert wm.poll() is None
        folder = fixture(100)
        proc = sp.Popen([binary, folder])
        try:
            mapped(proc)
            time.sleep(.25)
            # Open a second Files window to exercise the narrow layout.
            x = c.CDLL("libX11.so.6")
            xt = c.CDLL("libXtst.so.6")
            x.XOpenDisplay.restype = c.c_void_p
            d = c.c_void_p(x.XOpenDisplay(None))
            assert d
            for sym, down in [(0xffe3, 1), (ord("n"), 1), (ord("n"), 0), (0xffe3, 0)]:
                xt.XTestFakeKeyEvent(d, x.XKeysymToKeycode(d, sym), down, 0)
            x.XSync(d, 0)
            x.XCloseDisplay(d)
            for _ in range(100):
                tree = sp.check_output(["xwininfo", "-root", "-tree"], text=True)
                if sum("MagicBook Files" in line and re.search(r"\d{3,4}x\d{3,4}\+", line) is not None for line in tree.splitlines()) >= 2:
                    break
                time.sleep(.05)
            else:
                raise AssertionError("Second Files window missing")
            time.sleep(.5)
            assert proc.poll() is None
            capture("files-tiling")
            print("PASS i3 tiling and second Files window")
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=5)
    finally:
        wm.terminate()
        wm.wait(timeout=5)
elif mode not in ("bench", "large"):
    raise SystemExit("Expected exercise, interactions, cross, remote, tiling, bench or large")
