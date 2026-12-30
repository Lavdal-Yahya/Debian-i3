"""Desktop helper contracts. No live bus, display, power or signal targets."""
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def executable(path, body):
    path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
    path.chmod(0o700)


def run(name, *args, ok=True, data=b"", **extra):
    result = sp.run([SCRIPTS / name, *args], env=env | extra, input=data,
                    capture_output=True, timeout=8)
    assert (result.returncode == 0) == ok, (name, args, result.returncode, result.stderr)
    return result.stdout


def power():
    executable(bin / "dmenu", r'''
cat > "$HOME/options"
case "$5" in
    Power) echo "$FIRST"; exit "${STATUS:-0}" ;;
    *failed*) echo error > "$HOME/message" ;;
    *) echo "${SECOND:-Cancel}"; exit "${CONFIRM_STATUS:-0}" ;;
esac''')
    for tool in ("systemctl", "i3-msg", "i3lock"):
        executable(bin / tool, r'''
echo "${0##*/} $*" >> "$HOME/requests"
exit "${FAIL:-0}"''')
    requests = home / "requests"
    for choice in ("", "Cancel", "shutdown", "Reboot\nLock", "Reboot; echo unsafe"):
        run("power-menu", FIRST=choice, SECOND="Confirm")
    run("power-menu", FIRST="Lock", STATUS="1")
    run("power-menu", FIRST="Lock", STATUS="2", ok=False)
    for choice, action in (("Reboot", "systemctl --no-block reboot"),
                           ("Shut down", "systemctl --no-block poweroff"),
                           ("Log out", "i3-msg exit")):
        run("power-menu", FIRST=choice)
        assert (home / "options").read_text() == "Cancel\nConfirm\n"
        run("power-menu", FIRST=choice, SECOND="Confirm", CONFIRM_STATUS="1")
        run("power-menu", FIRST=choice, SECOND="Confirm\nCancel")
        assert not requests.exists()
        run("power-menu", FIRST=choice, SECOND="Confirm")
        assert requests.read_text().strip() == action
        requests.unlink()
    run("power-menu", FIRST="Lock")
    run("power-menu", FIRST="Suspend", FAIL="1", ok=False)
    assert requests.read_text().splitlines() == ["i3lock ", "systemctl --no-block suspend"]
    assert (home / "message").is_file()
    (bin / "dmenu").rename(home / "redirect")
    (bin / "dmenu").symlink_to(home / "redirect")
    for tool in ("power-menu", "dmenu_run"):
        run(tool, FIRST="Lock", ok=False)
    run("keybindings", "--list", ok=False)
    print("PASS power allowlist, cancellation, confirmation, failed request and missing session")


def capture():
    executable(bin / "scrot", '''
for file do :; done
cp "$HOME/png" "$file"
exit "${FAIL:-0}"''')
    executable(bin / "xclip", '''
[ "${CLIP_FAIL:-0}" = 0 ] || exit 1
if [ "$#" = 6 ]; then cat "$6"; else cat; fi > "$HOME/clipboard"''')
    executable(bin / "grabc", 'printf "%s" "$COLOR"')
    clip = home / "clipboard"
    clip.write_bytes(b"old")
    directory = home / "Pictures/Screenshots"
    png = home / "png"
    png.write_bytes(b"\x89PNG\r\n\x1a\ntruncated")
    run("screenshot-copy", "area", ok=False)
    run("screenshot-copy", "full", FAIL="1", ok=False)
    assert not list(directory.iterdir())
    for color in ("", "#fe12", "#001122\n#334455", "#123456x"):
        run("color-picker-copy", COLOR=color, ok=False)
    assert clip.read_bytes() == b"old"
    run("color-picker-copy", COLOR="#aBcD09\n")
    png.write_bytes(png.read_bytes()[:8] + b"\0\0\0\0IEND\xaeB`\x82")
    run("screenshot-copy", "area", CLIP_FAIL="1", ok=False)
    assert clip.read_bytes() == b"#aBcD09"
    run("screenshot-copy")
    assert clip.read_bytes() == png.read_bytes()
    files = list(directory.iterdir())
    assert len(files) == 2
    for path in files:
        assert path.suffix == ".png" and path.read_bytes() == png.read_bytes()
        assert path.stat().st_mode & 0o077 == 0
    directory.rename(home / "saved")
    directory.symlink_to(home / "saved")
    run("screenshot-copy", ok=False)
    directory.unlink()
    directory.parent.rmdir()
    directory.parent.symlink_to(home / "saved")
    run("screenshot-copy", ok=False)
    assert not (home / "saved/Screenshots").exists()
    print("PASS capture cancellation, truncation, permissions, clipboard failure and color validation")


def awake():
    executable(bin / "pkill", 'echo "$*" >> "$HOME/refresh"')
    executable(bin / "xset", r'''
echo "$*" >> "$HOME/log"
if [ "$*" = q ] && [ "${BAD:-0}" = 0 ]; then
    printf 'timeout: 123 cycle: 456\nStandby: 10 Suspend: 20 Off: 30\nDPMS is Enabled\n'
fi
[ "$*" != "${FAIL:-none}" ]''')
    log = home / "log"
    marker = home / ".cache/i3-awake/enabled"
    run("awake-toggle", BAD="1", ok=False)
    assert log.read_text() == "q\n"
    run("awake-toggle", "on", FAIL="-dpms", ok=False)
    assert log.read_text().splitlines()[1:] == [
        "q", "s off", "-dpms", "s 123 456", "dpms 10 20 30", "+dpms"]
    assert not marker.exists() and not (home / "refresh").exists()
    run("awake-toggle", "login")
    assert not (home / "refresh").exists()
    children = [sp.Popen([SCRIPTS / "awake-toggle"], env=env) for _ in range(2)]
    assert [p.wait(timeout=8) for p in children] == [0, 0]
    assert not marker.exists() and len((home / "refresh").read_text().splitlines()) == 2
    print("PASS Caffeinate snapshot validation, partial rollback, quiet login and concurrent toggles")


def filters():
    wire = b'{"version":1}\n[\n, [null,42,{"name":"battery","full_text":null}]\n, [\xff]\n'
    wire += b" " * (1024 * 1024 + 1) + b'[{"name":"battery","full_text":"\\uf240 3%"}]\n'
    block = [{"name": "battery", "full_text": "\uf0e7 35,5 %"}, None]
    wire += b", " + json.dumps(block).encode() + b"\r\n"

    def run_raw():
        return run("battery-filter", data=wire)

    assert run_raw() == wire
    native = home / ".local/libexec/magicbook/i3-battery-icons"
    native.parent.mkdir(parents=True)
    native.symlink_to(bin / "dmenu")
    assert run_raw() == wire
    fallback = bin / "i3-battery-icons"
    executable_fallback = SCRIPTS / fallback.name
    fallback.write_bytes(executable_fallback.read_bytes())
    fallback.chmod(0o700)
    expected = run_raw()
    assert expected.startswith(wire.rsplit(b"\n", 2)[0] + b"\n, ")
    assert expected.endswith(b"\r\n")
    assert json.loads(expected.splitlines()[-1][2:])[0]["full_text"] == "\uf0e7 \uf242 35,5 %"
    assert run("battery-filter", data=expected) == expected
    native.unlink()
    if len(sys.argv) == 2:
        native.write_bytes(Path(sys.argv[1]).read_bytes())
        native.chmod(0o700)
        actual = run_raw()
        # serde_json sorts object keys. Compare the transformed block as JSON.
        assert actual.rsplit(b"\n", 2)[0] == expected.rsplit(b"\n", 2)[0]
        assert actual.endswith(b"\r\n")
        assert json.loads(actual.splitlines()[-1][2:]) == json.loads(expected.splitlines()[-1][2:])
        native.unlink()
    print("PASS oversized and malformed status frames, charging indicator and raw fallback")

    # Map only the packaged absolute targets into the private fixture.
    guest = (ROOT / "tools/live/guest.sh").read_text()
    for name, path, target, args in (
            ("desktop-launch", bin / "magicbook", "/usr/bin/magicbook", ["center"]),
            ("battery-filter", native, "/usr/libexec/magicbook/i3-battery-icons", [])):
        assert f"ln -sfn {target} /home/live/{path.relative_to(home)}" in guest
        replacement = Path(tmp) / path.name
        executable(replacement, 'echo "packaged $*"')
        path.symlink_to(replacement)
        if name == "desktop-launch":
            run(name, *args, ok=False)
        else:
            assert run_raw() == expected
        fixture = Path(tmp) / name
        executable(fixture, (SCRIPTS / name).read_text().replace(target, str(replacement)))
        assert run(fixture, *args) == ("packaged " + " ".join(args) + "\n").encode()
    print("PASS private live-image link fixtures and rejection of unrelated targets")


with TemporaryDirectory() as tmp:
    home = Path(tmp) / "test % home"
    bin = home / ".local/bin"
    bin.mkdir(parents=True)
    # Keep real power commands and process signalling off the search path.
    for tool in ("awk", "cat", "cp", "date", "dirname", "flock", "id", "mkdir",
                 "mktemp", "mv", "od", "readlink", "rmdir", "tail", "timeout", "tr", "unlink"):
        (bin / tool).symlink_to(Path("/usr/bin") / tool)
    env = dict(HOME=str(home), PATH=str(bin), LC_ALL="C.UTF-8")
    power()
    capture()
    awake()
    filters()

# Map only the backlight class into a private fixture. No host controls.
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    panels = root / "panels"
    launch = root / "launch"
    executable(launch, (SCRIPTS / "desktop-launch").read_text().replace("/sys/class/backlight", str(panels)))
    (root / "timeout").symlink_to("/usr/bin/timeout")
    executable(root / "brightnessctl", 'echo "$*"')
    env = dict(HOME=tmp, PATH=tmp)
    assert sp.run([launch, "dimmer"], env=env, capture_output=True).returncode
    panel = panels / "amdgpu_bl0"
    panel.mkdir(parents=True)
    for maximum, floor in ((120000,1200), (255,3), (7,1)):
        (panel/"max_brightness").write_text(f"{maximum}\n")
        for action, step in (("brighter","+5%"),("dimmer","5%-")):
            assert sp.check_output([launch,action],env=env,text=True).strip() == (
                f"-c backlight -d amdgpu_bl0 --min-value={floor} set {step}")
    (panels / "second").symlink_to(panel)
    assert sp.run([launch, "brighter"], env=env, capture_output=True).returncode
    print("PASS device selection, ambiguity and rounded brightness floors")
