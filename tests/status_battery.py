#!/usr/bin/python3
"""Read synthetic battery states through a private, read-only sysfs view."""
import argparse
import os
from pathlib import Path
import re
import tempfile

from bench_status import HERE, HOME, LABELS, Stream, drain, emit


def fixture(root, status, tenths, full):
    power = root/'power'
    power.mkdir()
    if status == 'Absent':
        return power
    battery = power/'BAT0'
    battery.mkdir()
    fields = dict(name='BAT0', type='Battery', status=status, present=1, scope='System',
                  charge_now=tenths*1000, charge_full=full*1000, charge_full_design=1000000,
                  current_now=32000, voltage_now=8000000, voltage_min_design=8000000,
                  capacity=min(100, 100*tenths//full))
    for key, value in fields.items():
        (battery/key).write_text(f'{value}\n')
    (battery/'uevent').write_text(''.join(f'POWER_SUPPLY_{k.upper()}={v}\n' for k,v in fields.items()))
    return power


def read(label, binary, power, cfg):
    if label == 'upstream':
        cmd = [binary, cfg]
    else:
        profile = HOME/'.config/i3status/config'
        cmd = ['/usr/bin/i3status', '-c', profile]
        if label != 'plain':
            filt = HOME/'.local/bin'/('battery-filter' if label == 'current' else 'i3-battery-icons')
            cmd = ['/bin/sh', '-c', '/usr/bin/i3status -c "$1" | "$2"', 'bench', profile, filt]
    # Only the new process sees the test battery. No host mount or sysfs changes.
    cmd = ['bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
           '--ro-bind', power, '/sys/class/power_supply', '--die-with-parent', '--', *cmd]
    s = Stream(cmd, dict(os.environ, BAR_FIXTURE=str(power.parent)))
    try:
        drain([s], 5, lambda: s.battery is not None)
        b = s.battery
        text = b['full_text']
        pct = re.search(r'([0-9.,]+)%', text)
        return dict(pct=float(pct[1].replace(',', '.')) if pct else None,
                    glyph=next((s for s in text if '' <= s <= ''), None),
                    bolt='' in text, red=b.get('color', '').lower().startswith('#ff6666'),
                    green='#88cc88' in text, missing='No battery' in text,
                    pango=b.get('markup') == 'pango')
    finally:
        s.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    args = parser.parse_args()
    cases = [('Discharging', t, 1000) for t in [0, 149, 150, 349, 350, 599, 600, 849, 850, 1000]]
    cases.extend([('Charging', 149, 1000), ('Charging', 600, 1000), ('Full', 1000, 1000),
                  ('Not charging', 650, 1000), ('Discharging', 140, 900),
                  ('Charging', 780, 900), ('Absent', 0, 1000)])
    for status, tenths, full in cases:
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root = Path(tmp)
            power = fixture(root, status, tenths, full)
            cfg = root/'config.toml'
            cfg.write_text((HERE/'status-rs.toml').read_text().replace('@DIR@', tmp))
            values = {k: read(k, args.binary.resolve(), power, cfg) for k in LABELS}
            emit(case='synthetic', status=status, design_pct=tenths/10, full_health_pct=full/10,
                 **values)


if __name__ == '__main__':
    main()
