"""Integration tests. Always run via tests/theme.sh."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

home = Path.home()
assert home.name == "test home" and home.parent.name.startswith("tmp.")
assert os.environ["DISPLAY"] != os.environ["ORIGINAL_DISPLAY"]
assert os.environ["DBUS_SESSION_BUS_ADDRESS"] != os.environ["ORIGINAL_BUS"]
assert Path(os.environ["XDG_RUNTIME_DIR"]).parent == home.parent
assert "I3SOCK" not in os.environ
i3 = home / ".config/i3/config"
status = home / ".config/i3status/config"
gtk3 = home / ".config/gtk-3.0/settings.ini"
gtk4 = home / ".config/gtk-4.0/settings.ini"
dmenu = home / ".local/bin/dmenu"
state = home / ".local/state/magicbook/palette.json"
files = [i3, status, dmenu, gtk3, gtk4]
# Never start any of the laptop's real autostart commands in this test.
template = Path("configs/i3/config").read_text()
bar = template.split("\nbar {\n", 1)[1].split("\n}\n", 1)[0]
clients = "\n".join(line for line in template.splitlines() if line.startswith("client."))
# Use the actual binding, without including any real autostart commands.
guide_key = next(l for l in template.splitlines() if l.startswith("bindsym $mod+k "))
assert guide_key == "bindsym $mod+k exec --no-startup-id ~/.local/bin/keybindings"
# Only allow the specific reviewed launch commands into this test session.
bindings = {
    "m": "desktop-launch center", "t": "desktop-launch themes",
    "Ctrl+e": "desktop-launch files", "c": "desktop-launch code",
    "Escape": "power-menu", "Delete": "awake-toggle",
}
shortcuts = ""
for combo, target in bindings.items():
    line = f"bindsym $mod+{combo} exec --no-startup-id ~/.local/bin/{target}"
    assert template.splitlines().count(line) == 1, line
    shortcuts += line + "\n"
tools = home / ".local/bin"
# Real Dmenu, CLI and launcher. Substitute the apps and power helpers only.
shutil.copyfile(sys.argv[1], tools / "magicbook")
(tools / "magicbook").chmod(0o755)
launcher = Path("scripts/desktop-launch").read_text()
assert launcher.count("/usr/bin/code") == 1
(tools / "desktop-launch").write_text(launcher.replace("/usr/bin/code", '"$bin/code"'))
(tools / "desktop-launch").chmod(0o755)
for name in ["code", "magicbook-files", "awake-toggle", "power-menu"]:
    (tools / name).write_text('#!/bin/sh\nbasename "$0" >> "$HOME/launches"\n')
    (tools / name).chmod(0o755)
i3.write_text("# i3 config file (v4)\nfont pango:monospace 10\nset $mod Mod4\n"
              + "# Key: Show keybindings\n" + guide_key + "\n" + shortcuts
              + "# Key: Example suspend\nbindsym F8 nop\nbar {\n"
              + "\n".join(line for line in bar.splitlines() if "status_command" not in line)
              + "\n}\n" + clients + "\n")
gtk3.write_text("[Settings]\ngtk-cursor-theme-name=Adwaita\n# user note\n")
gtk4.write_text("[Settings]\ngtk-application-prefer-dark-theme=false\ngtk-font-name=Sans 12\n")
original = {p: (p.read_bytes(), p.stat().st_mode) for p in files}


def theme(*args, fail=None):
    proc = subprocess.run([sys.argv[1], "theme", *args], text=True, capture_output=True, timeout=15)
    if fail:
        assert proc.returncode and fail in proc.stderr, (args, proc.stdout, proc.stderr)
    else:
        assert not proc.returncode, (args, proc.stdout, proc.stderr)
    return proc.stdout


def xf(*args):
    return subprocess.check_output(["xfconf-query", "-c", "xfce4-terminal", *args], text=True).strip()


def xprop(name):
    return xf("-p", "/color-" + name)


def gtk_preference(version):
    # Read the property from a new GTK process, independent of the INI parser.
    code = """
import ctypes as c, sys
version = sys.argv[1]
gtk = c.CDLL("libgtk-" + version + ".so." + ("0" if version == "3" else "1"))
assert gtk.gtk_init_check(None, None) if version == "3" else gtk.gtk_init_check()
gtk.gtk_settings_get_default.restype = c.c_void_p
settings = c.c_void_p(gtk.gtk_settings_get_default())
assert settings
value = c.c_int(-1)
gtk.g_object_get(settings, b"gtk-application-prefer-dark-theme", c.byref(value), None)
print(value.value)
"""
    return subprocess.check_output([sys.executable, "-IB", "-c", code, version], text=True).strip()


def picker_test():
    # XTEST events are confined to the authenticated Xvfb created by theme.sh.
    import ctypes as c
    assert Path(os.environ["XAUTHORITY"]).name == "Xauthority"
    x = c.CDLL("libX11.so.6")
    xt = c.CDLL("libXtst.so.6")
    x.XOpenDisplay.restype = c.c_void_p
    d = c.c_void_p(x.XOpenDisplay(None))
    assert d

    def key(symbol):
        keycode = x.XKeysymToKeycode(d, symbol)
        assert keycode
        for pressed in (1, 0):
            xt.XTestFakeKeyEvent(d, keycode, pressed, 0)
        x.XSync(d, 0)

    def choose(confirm):
        proc = subprocess.Popen([sys.argv[1], "theme", "pick"])
        try:
            time.sleep(0.35)
            assert proc.poll() is None
            for char in "section 9":
                key(ord(char))
            key(0xff0d)  # Return
            time.sleep(0.35)
            assert proc.poll() is None
            if confirm:
                key(0xff54)  # Down from Cancel to Apply
            key(0xff0d)
            assert proc.wait(timeout=5) == 0
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=3)

    def wait_for_menu(visible):
        for _ in range(50):
            # A closing menu can vanish between XQueryTree and GetGeometry.
            result = subprocess.run(["xwininfo", "-root", "-tree"], text=True,
                                    capture_output=True, timeout=3)
            tree = result.stdout
            if result.returncode:
                if not any(msg in result.stderr for msg in ("Bad Window", "Bad Drawable")):
                    raise AssertionError(result.stderr)
            elif ("dmenu" in tree.lower()) == visible:
                return
            time.sleep(0.05)
        raise AssertionError((visible, tree))

    # Confirm i3's real grab, help-only behavior and cancellation.
    guide = home / ".local/bin/keybindings"
    listing = subprocess.check_output([guide, "--list"], text=True)
    assert "Super+K" in listing and "Example suspend" in listing
    for finish in (0xff1b, 0xff0d):
        super_key = x.XKeysymToKeycode(d, 0xffeb)
        xt.XTestFakeKeyEvent(d, super_key, 1, 0)
        key(ord("k"))
        xt.XTestFakeKeyEvent(d, super_key, 0, 0)
        x.XSync(d, 0)
        wait_for_menu(True)
        for char in "suspend":
            key(ord(char))
        key(finish)
        wait_for_menu(False)
    print("PASS Super+K, loaded shortcuts, search, Escape and Enter")
    choose(False)
    assert not state.exists()
    choose(True)
    assert json.loads(state.read_text())["name"] == "section-9"
    theme("restore", "palette")
    def shortcut(symbol, ctrl=False):
        mods = [x.XKeysymToKeycode(d, 0xffeb)]
        if ctrl:
            mods.append(x.XKeysymToKeycode(d, 0xffe3))
        for mod in mods:
            xt.XTestFakeKeyEvent(d, mod, 1, 0)
        key(symbol)
        for mod in reversed(mods):
            xt.XTestFakeKeyEvent(d, mod, 0, 0)
        x.XSync(d, 0)

    events = home / "launches"

    def launched(name):
        for _ in range(60):
            if events.exists() and events.read_text().strip():
                assert events.read_text().splitlines() == [name]
                events.unlink()
                return
            time.sleep(0.05)
        raise AssertionError(name)

    for symbol, ctrl, name in [(0xff1b, False, "power-menu"), (0xffff, False, "awake-toggle"),
                               (ord("c"), False, "code"), (ord("e"), True, "magicbook-files")]:
        shortcut(symbol, ctrl)
        launched(name)
    print("PASS Super+Esc, Super+Delete, Super+C and Super+Ctrl+E with stub targets")

    # The Control Center checks the built-in helper baseline before launch.
    shutil.copyfile("scripts/desktop-launch", tools / "desktop-launch")
    # Observe prompts as each real menu opens, including returns to parent pages.
    saved = dmenu.read_text()
    dmenu.write_text(saved.replace("exec /usr/bin/dmenu", 'echo "$*" >> "$HOME/prompts"\nexec /usr/bin/dmenu'))
    prompts = home / "prompts"
    seen = []

    def prompt(expected):
        for _ in range(80):
            if prompts.exists() and len(lines := prompts.read_text().splitlines()) > len(seen):
                seen.append(lines[-1])
                assert len(lines) == len(seen) and "-p " + expected in seen[-1], (expected, lines)
                wait_for_menu(True)
                time.sleep(0.07)
                return
            time.sleep(0.05)
        raise AssertionError((expected, seen))

    def enter(text, expected=None):
        for char in text:
            key(ord(char))
        key(0xff0d)
        if expected:
            prompt(expected)

    def back(expected):
        key(0xff1b)
        prompt(expected)

    center = "MagicBook Control Center"
    shortcut(ord("t"))
    prompt("Palette")
    key(0xff1b)
    wait_for_menu(False)
    shortcut(ord("m"))
    prompt(center)
    enter("appearance", "Appearance")
    enter("choose", "Palette")
    back("Appearance")
    enter("restore", "Restore original colors?")
    enter("", "Appearance")  # Cancel is the default.
    back(center)
    enter("system", "System")
    enter("memory", "System information")
    back("System")
    back(center)
    enter("audio", "Audio")
    enter("volume", "Volume")
    back("Audio")
    back(center)
    enter("diagnostics", "Diagnostics")
    enter("integrity", "Configuration integrity  /  Check failed")
    back("Diagnostics")
    back(center)
    enter("capture", "Capture")
    enter("area", "Control Center  /  Error")  # Fixture has no capture helper.
    back("Capture")
    shutil.copy("scripts/screenshot-copy", tools / "screenshot-copy")
    enter("full")
    wait_for_menu(False)
    for _ in range(60):
        captures = list((home / "Pictures/Screenshots").glob("*.png"))
        if captures:
            break
        time.sleep(0.05)
    assert len(captures) == 1 and captures[0].read_bytes().startswith(b"\x89PNG")
    print("PASS Capture menu, missing helper refusal and a real full screenshot")
    shortcut(ord("m"))
    prompt(center)
    enter("applications", "Applications")
    enter("files")
    launched("magicbook-files")
    wait_for_menu(False)
    shortcut(ord("m"))
    prompt(center)
    key(0xff1b)
    wait_for_menu(False)
    (tools / "magicbook-files").unlink()
    shortcut(ord("e"), True)
    prompt("Unavailable  /  Install magicbook-files first")
    key(0xff1b)
    wait_for_menu(False)
    assert not events.exists() and not state.exists()
    dmenu.write_text(saved)
    print("PASS Super+M and Super+T, navigation, reports, input cancellation, application and exit")
    x.XCloseDisplay(d)
    print("PASS dmenu palette sample, default cancellation and explicit apply")


def test():
    for prop in ["use-theme", "cursor-use-default", "selection-use-default"]:
        xf("-p", "/color-" + prop, "-n", "-t", "bool", "-s", "false")
    for prop in ["background", "foreground", "cursor", "cursor-foreground", "selection",
                 "selection-background", "palette"]:
        value = ";".join(["#999999"] * 16) if prop == "palette" else "#888888"
        xf("-p", "/color-" + prop, "-n", "-t", "string", "-s", value)
    baseline = xf("-lv")
    launch = ["muted-gold", "eclipse", "slate", "dune", "porcelain", "section-9",
              "hangar", "signal", "porcelain-dark", "phosphor"]
    assert [line.split()[0] for line in theme("list").splitlines()] == launch
    theme("export", "amber", fail="unknown or unsafe palette")
    for name in launch:
        palette = json.loads(theme("export", name))
        assert palette == json.loads(Path(f"rust/themes/{name}.json").read_text())
        assert "No settings changed" in theme("preview", name)
    # Old CLI names remain usable without appearing in the picker.
    for name in ("harbor", "paper"):
        assert json.loads(theme("export", name)) == json.loads(Path(f"rust/themes/{name}.json").read_text())
    assert "No settings changed" in theme("preview", "harbor")
    assert not state.exists() and not (home / ".cache/magicbook-theme").exists()
    assert all(p.read_bytes() == data for p, (data, _) in original.items())
    assert xf("-lv") == baseline
    for name in launch:
        palette = json.loads(theme("export", name))
        theme("apply", name)
        assert json.loads(state.read_text())["name"] == name
        assert xprop("background") == palette["background"]
        assert xprop("foreground") == palette["foreground"]
        assert xprop("palette") == ";".join(palette["ansi"])
        assert palette["accent"] in i3.read_text() and palette["accent"] in dmenu.read_text()
        assert palette["charging"] in status.read_text()
        assert gtk_preference("3") == gtk_preference("4") == str(int(palette["dark"]))
    theme("restore", "palette")
    assert not state.exists() and xf("-lv") == baseline
    assert all(p.read_bytes() == data for p, (data, _) in original.items())
    print("PASS all ten launch palettes, terminal colors, GTK mode and restoration")
    i3.write_text(i3.read_text()+"# a change outside the running i3 session\n")
    theme("apply", "harbor", fail="differs from disk")
    i3.write_bytes(original[i3][0])
    assert not state.exists()
    theme("apply", "../oops", fail="invalid palette")
    theme("apply", "crt", fail="invalid palette")
    profiles = home / ".config/magicbook/themes"
    profiles.mkdir(parents=True)
    sample = json.loads(theme("export", "harbor"))
    sample["foreground"] = sample["background"]
    (profiles / "sample.json").write_text(json.dumps(sample))
    theme("apply", "sample", fail="contrast")
    sample["foreground"] = "#fefefe"
    (profiles / "sample.json").write_text(json.dumps(sample))
    # Induce a real write failure after three files have been replaced.
    mode = gtk3.parent.stat().st_mode
    gtk3.parent.chmod(0o500)
    try:
        theme("apply", "sample", fail="Previous palette restored")
        assert not state.exists() and xf("-lv") == baseline
        assert all(p.read_bytes() == data for p, (data, _) in original.items())
    finally:
        gtk3.parent.chmod(mode)
    print("PASS automatic rollback after partial write failure")
    theme("apply", "sample")
    assert xprop("foreground") == "#fefefe" and "#fefefe" in dmenu.read_text()
    assert gtk_preference("3") == gtk_preference("4") == "1"
    assert state.stat().st_mode & 0o777 == 0o600
    assert "Already matches" in theme("apply", "sample")
    assert all(p.stat().st_mode == mode for p, (_, mode) in original.items())
    assert xprop("palette") == ";".join(sample["ansi"])

    def dmenu_drift():
        # This stripped i3 fixture intentionally differs from the real profile.
        result = subprocess.run([sys.argv[1], "drift", "--json"], capture_output=True,
                                text=True, timeout=5)
        assert result.returncode == 1
        return next(row for row in json.loads(result.stdout)["items"]
                    if row["key"] == "scripts/dmenu")

    assert dmenu_drift()["data"]["managed"]
    themed = dmenu.read_text()
    dmenu.write_text(themed + "# independent change\n")
    assert dmenu_drift()["level"] == "fail"
    dmenu.write_text(themed)
    print("PASS managed palette distinguished from independent script edits")
    assert sample["accent"] in i3.read_text() and sample["charging"] in status.read_text()
    print("PASS preview, custom JSON, contrast, i3, GTK 3/4, dmenu and Xfconf")
    with (home / ".cache/magicbook-theme/lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        theme("apply", "paper", fail="in progress")
    theme("apply", "paper")
    assert gtk_preference("3") == gtk_preference("4") == "0"
    current = xprop("background")
    xf("-p", "/color-background", "-s", "#123456")
    theme("restore", "palette", fail="independent edit")
    assert xprop("background") == "#123456"
    xf("-p", "/color-background", "-s", current)
    gtk3.write_text(gtk3.read_text().replace("Adwaita", "OtherCursor"))
    assert "Preview only" in theme("preview", "restore") and state.exists()
    theme("restore")
    assert not state.exists() and xf("-lv") == baseline
    for p, (data, mode) in original.items():
        if p == gtk3:
            data = data.replace(b"Adwaita", b"OtherCursor")
        assert (p.read_bytes(), p.stat().st_mode) == (data, mode), p
    print("PASS multi-profile restoration, palette lock, drift refusal and independent cursor edit")
    # Simulate a crash after only part of the target had reached the desktop.
    theme("apply", "harbor")
    journal = json.loads(state.read_text())
    journal["pending"] = journal["active"]
    journal["active"] = journal["baseline"]
    state.write_text(json.dumps(journal))
    dmenu.write_bytes(original[dmenu][0])
    theme("apply", "paper", fail="interrupted")
    theme("restore", "palette")
    assert xf("-lv") == baseline and not state.exists()
    print("PASS interrupted transition recovery")
    picker_test()
    path = dmenu.with_suffix(".backup")
    dmenu.rename(path)
    dmenu.symlink_to(path)
    theme("apply", "harbor", fail="regular file")
    assert not state.exists() and path.read_bytes() == original[dmenu][0]
    print("PASS redirected file refusal")
    dmenu.unlink()
    path.rename(dmenu)
    state.symlink_to(home/"no-such-file")
    theme("apply", "harbor", fail="unsafe palette state")
    assert state.is_symlink() and not state.exists()
    state.unlink()
    cache=home/".cache/magicbook-theme"
    cache.rename(cache.with_suffix(".prior"))
    cache.symlink_to(home)
    theme("apply","harbor",fail="redirected theme directory")
    assert not (home/"lock").exists() and not state.exists()
    cache.unlink()
    print("PASS dangling palette state and redirected lock refusal")


wm = subprocess.Popen(["i3", "-c", i3], stdout=subprocess.DEVNULL)
try:
    time.sleep(0.6)
    assert wm.poll() is None
    test()
finally:
    wm.terminate()
    wm.wait(timeout=4)
