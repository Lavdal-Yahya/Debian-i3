"""Exercise the actual Bash helper against a sequence of isolated RandR snapshots."""
from pathlib import Path
import subprocess
import tempfile

HELPER = Path(__file__).resolve().parents[1]/'scripts/monitor-setup'
QUERY, CHECK = '--query', '--current'
PANEL = 'eDP-1 connected primary 1920x1080+0+0 (normal left inverted right)\n   1920x1080 60.01*+\n'
OFF = 'HDMI-1 disconnected (normal left inverted right)\n'
TARGET = 'HDMI-1 connected\n   2560x1440 59.95+ 60.00\n'
ABOVE = PANEL.replace('+0+0', '+0+1440') + 'HDMI-1 connected 2560x1440+0+0\n   2560x1440 59.95*+ 60.00\n'
PLACE = '--output HDMI-1 --mode 2560x1440 --rate 59.95 --above eDP-1'
PRIMARY = '--output eDP-1 --primary'
ENABLE = PRIMARY + ' --auto'
ORIGIN = '--output eDP-1 --pos 0x0'
count = 0


def check(snapshots, calls, *, code=0, contains='', arguments=(), **overrides):
    global count
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        # No DISPLAY, no host session, and no access to the real xrandr.
        overrides.setdefault("MAGICBOOK_DISPLAY_PROFILE", "magicbook")
        env = dict(PATH=tmp, HOME=tmp, **overrides)
        for tool in ('bash', 'awk', 'timeout'):
            (directory/tool).symlink_to('/usr/bin/'+tool)
        mock = directory/'xrandr'
        mock.write_text("""#!/bin/sh
printf '%s\\n' "$*" >> "$HOME/calls"
case "$1" in
    --query|--current)
        n=0
        if [ -f "$HOME/n" ]; then read -r n < "$HOME/n"; fi
        echo "$((n+1))" > "$HOME/n"
        [ -f "$HOME/frame$n" ] || exit 3
        exec /bin/cat "$HOME/frame$n" ;;
    *) exit "${SWITCH_FAIL:-0}" ;;
esac
""")
        mock.chmod(0o755)
        for n, text in enumerate(snapshots):
            (directory/f'frame{n}').write_text(text)
        p = subprocess.run([HELPER, *arguments], env=env, capture_output=True, text=True, timeout=4)
        log = directory/'calls'
        actual = log.read_text().splitlines() if log.exists() else []
        assert (p.returncode, actual) == (code, calls), (p, actual, calls)
        assert contains in p.stdout+p.stderr, (contains, p)
        count += 1


# Correct laptop-only and stacked layouts do no configuration work.
check([PANEL+OFF], [QUERY])
check([ABOVE], [QUERY])
check([ABOVE.replace('59.95', '59.94')], [QUERY])
check([PANEL+OFF], [QUERY], arguments=['--dry-run'], contains='No changes.')
check([PANEL+TARGET], [QUERY], arguments=['--dry-run'], contains=PLACE)
check([PANEL+TARGET, ABOVE], [QUERY, PLACE, CHECK])
check([ABOVE.replace('59.95*+ 60.00','59.95+ 60.00*'), ABOVE], [QUERY, PLACE, CHECK])
check([ABOVE.replace('2560x1440+0+0', '2560x1440+1+0'), ABOVE], [QUERY, PLACE, CHECK])
check([ABOVE.replace('+0+1440', '+0+0'), ABOVE], [QUERY, PLACE, CHECK])
check([PANEL+TARGET.replace('59.95+', '59.94*+'), ABOVE.replace('59.95','59.94')],
      [QUERY, PLACE.replace('59.95','59.94'), CHECK])
check([PANEL+TARGET.replace('59.95+', '59.94 59.95+ 59.96'), ABOVE], [QUERY, PLACE, CHECK])
check([PANEL+TARGET.replace('59.95+', '59.96+'), ABOVE.replace('59.95','59.96')],
      [QUERY, PLACE.replace('59.95','59.96'), CHECK])

# Do not borrow modes from another connector or turn off a newly plugged screen.
other_modes = 'DP-1 connected\n   2560x1440 59.95\n'
check([PANEL+'HDMI-1 connected\n   1920x1080 59.95*\n'], [QUERY], contains='Unsupported')
check([PANEL+'HDMI-1 connected\n   2560x1440 60.00\n'+other_modes], [QUERY], contains='Unsupported')
check([PANEL+'HDMI-1 unknown connection\n'+other_modes], [QUERY], contains='unknown')
check([PANEL], [QUERY], contains='absent')
check([PANEL+TARGET+'DP-1 connected 1280x720+1920+0\n'], [QUERY], contains='Another output')
check([PANEL.replace('+0+0', '+0+1440')+OFF, PANEL+OFF], [QUERY, ORIGIN, CHECK])
stale = PANEL.replace('+0+0', '+0+1440')+'HDMI-1 disconnected 2560x1440+0+0\n'
check([stale, PANEL+OFF], [QUERY, ORIGIN+' --output HDMI-1 --auto', CHECK])
check([PANEL.replace(' primary','')+OFF, PANEL+OFF], [QUERY, PRIMARY, CHECK])
check([PANEL.replace(' primary','')+TARGET, ABOVE], [QUERY, PRIMARY+' '+PLACE, CHECK])

# Replan after bringing up an inactive panel. An unplug cancels the external step.
inactive = 'eDP-1 connected\n   1920x1080 60.01+\n'+TARGET
check([inactive, PANEL+TARGET, ABOVE], [QUERY, ENABLE, CHECK, PLACE, CHECK])
check([inactive, PANEL+OFF], [QUERY, ENABLE, CHECK])
check([inactive], [QUERY], arguments=['--dry-run'], contains='recheck')
check([inactive, inactive], [QUERY, ENABLE, CHECK], code=1, contains='Skipping')
check([inactive], [QUERY, ENABLE], code=1, SWITCH_FAIL='1')
check([PANEL+TARGET], [QUERY, PLACE], code=1, SWITCH_FAIL='1')
check([PANEL+TARGET, PANEL+OFF], [QUERY, PLACE, CHECK], code=1, contains='did not settle')
check([PANEL+TARGET, PANEL+TARGET], [QUERY, PLACE, CHECK], code=1)
check([PANEL+TARGET], [QUERY, PLACE, CHECK], code=1, contains='query')
check([], [QUERY], code=1)
check([''], [QUERY], code=1)
check([TARGET], [QUERY], code=1)
check(['eDP-1 disconnected\n'+TARGET], [QUERY], code=1)
check([PANEL+PANEL+OFF], [QUERY], code=1)

# A custom pair can use a different size and rate. Invalid overrides stop before probing.
def custom(data):
    return (data.replace('eDP-1','LVDS-1').replace('HDMI-1','DP-2')
            .replace('2560x1440','1920x1080').replace('59.95','60.01').replace('+0+1440','+0+1080'))


check([custom(PANEL+TARGET),custom(ABOVE)], [QUERY,custom(PLACE),CHECK],
      MAGICBOOK_INTERNAL_OUTPUT='LVDS-1', MAGICBOOK_EXTERNAL_OUTPUT='DP-2',
      MAGICBOOK_HDMI_MODE='1920x1080', MAGICBOOK_HDMI_RATE='60.01')
for key, value in [('INTERNAL_OUTPUT','HDMI-1'), ('EXTERNAL_OUTPUT','--off'),
                   ('EXTERNAL_OUTPUT','x; exit 2'), ('HDMI_RATE','0.0'), ('HDMI_RATE','60Hz'),
                   ('HDMI_MODE','0x0'), ('HDMI_MODE','1080p')]:
    check([], [], code=1, **{'MAGICBOOK_'+key:value})
check([], [], code=2, arguments=['--force'])
check([], [], code=2, arguments=['--dry-run','--apply'])
portable = dict(MAGICBOOK_DISPLAY_PROFILE="portable")
pair = custom(PANEL + TARGET)
extended = custom(PANEL) + "DP-2 connected 1920x1080+1920+0\n"
extend = "--output DP-2 --auto --right-of LVDS-1"
check([pair, extended], [QUERY, extend, CHECK], **portable)
check([pair], [QUERY], arguments=["--dry-run"], contains=extend, **portable)
check([pair, pair], [QUERY, extend, CHECK], code=1, **portable)
for current in (extended, pair+"DVI-0 connected\n", "Virtual-1 connected 800x600+0+0\n",
                pair.replace("LVDS-1 connected primary 1920x1080+0+0", "LVDS-1 connected"),
                "HDMI-A-0 connected primary 1920x1080+0+0\n"):
    check([current], [QUERY], **portable)
check([PANEL.replace(" primary","")+TARGET+"DP-2 connected primary 800x600+0+0\n"], [QUERY])
print(f'PASS {count} isolated display cases including no-op, recovery, hotplug and verification')
