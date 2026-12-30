#!/usr/bin/python3
"""Check volume and mute only on a new PulseAudio server with one null sink."""
import argparse
import os
import signal
from pathlib import Path
import subprocess as sp
import tempfile
import time

from bench_status import LABELS, drain, emit, trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('pulse_bin', type=Path)
    parser.add_argument('modules', type=Path)
    parser.add_argument('--refresh', action='store_true',
                        help='simulate the binding with PID-targeted i3status refresh')
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='bar-silent-', dir='/tmp') as tmp:
        base = Path(tmp)
        sock = base/'native'
        address = 'unix:' + str(sock)
        env = dict(HOME=tmp, PATH='/usr/bin:/bin', XDG_RUNTIME_DIR=tmp,
                   PULSE_RUNTIME_PATH=tmp, PULSE_STATE_PATH=tmp, LC_ALL='C',
                   DBUS_SYSTEM_BUS_ADDRESS='unix:path='+tmp+'/no-bus',
                   DBUS_SESSION_BUS_ADDRESS='unix:path='+tmp+'/no-bus')
        if 'LD_LIBRARY_PATH' in os.environ:
            env['LD_LIBRARY_PATH'] = os.environ['LD_LIBRARY_PATH'] + ':' + str(opts.modules.resolve())
        cmd = [opts.pulse_bin.resolve(), '-n', '--daemonize=no', '--use-pid-file=no',
               '--realtime=no', '--high-priority=no', '--exit-idle-time=-1',
               '-p', opts.modules.resolve(), '-L', 'module-null-sink sink_name=bar_fixture',
               '-L', 'module-native-protocol-unix socket='+str(sock)+' auth-anonymous=1']
        server = sp.Popen(cmd, env=env, stdout=sp.DEVNULL)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError('private sound server exited')
                if sock.is_socket():
                    break
                time.sleep(.03)
            if not sock.is_socket():
                raise TimeoutError('no private socket')
            os.environ['PULSE_SERVER'] = address

            def pactl(*args):
                return sp.check_output(['/usr/bin/pactl', '--server='+address, *args],
                                       env=env, text=True, timeout=3).strip()

            if pactl('get-default-sink') != 'bar_fixture':
                raise RuntimeError('wrong sound server')
            for label in LABELS:
                pactl('set-sink-volume', 'bar_fixture', '32%')
                with trial(label, opts.binary.resolve()) as s:
                    drain([s], 2, lambda: s.latest['audio'] == '32%')
                    times = []
                    for action, setting, expected in [('volume', '67%', '67%'),
                                                     ('mute', '1', 'muted'), ('mute', '0', '67%')]:
                        if opts.refresh:
                            drain([s], .15)
                        t = time.monotonic()
                        pactl('set-sink-'+action, 'bar_fixture', setting)
                        if opts.refresh and label != 'upstream':
                            os.kill(s.producer, signal.SIGUSR1)
                        drain([s], 6, lambda: s.latest['audio'] == expected)
                        times.append(round(1000*(time.monotonic()-t), 3))
                    emit(case='null_sink_refresh' if opts.refresh else 'null_sink', label=label, volume_mute_unmute_ms=times)
        finally:
            if server.poll() is None:
                server.terminate()
            server.wait(timeout=5)


if __name__ == '__main__':
    main()
