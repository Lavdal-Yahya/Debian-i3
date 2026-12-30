#!/usr/bin/python3
"""Measure disposable copies of the six-block status command on this laptop."""
import argparse
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import random
import re
import selectors
import signal
import statistics
import subprocess as sp
import tempfile
import time

HERE = Path(__file__).resolve().parent
HOME = Path.home()
LABELS = ['plain', 'python', 'current', 'upstream']
CLOCK = time.monotonic


def emit(**data):
    print(json.dumps(data, sort_keys=True), flush=True)


def counters(pids):
    """PSS/private in KiB, runtime and scheduling counters per surviving TID."""
    result = dict(pss=0, private=0, rss_sum=0, threads=0, read_bytes=0, write_bytes=0)
    tasks = {}
    for pid in pids:
        root = Path('/proc') / str(pid)
        mem = {k: int(v) for k, v in re.findall(r'^(\w+):\s+(\d+) kB', (root/'smaps_rollup').read_text(), re.M)}
        result['pss'] += mem['Pss']
        result['private'] += mem['Private_Clean'] + mem['Private_Dirty']
        result['rss_sum'] += mem['Rss']
        for k, v in re.findall(r'^(read_bytes|write_bytes): (\d+)', (root/'io').read_text(), re.M):
            result[k] += int(v)
        for tid in (root/'task').iterdir():
            try:
                start = (tid/'stat').read_text().rsplit(')', 1)[1].split()[19]
                cpu, _, runs = map(int, (tid/'schedstat').read_text().split())
                tasks[tid.name, start] = cpu, runs
            except FileNotFoundError:
                continue
    result['threads'] = len(tasks)
    return result, tasks


def summarize(samples):
    first, last = samples[0][0], samples[-1][0]
    a, b = samples[0][1], samples[-1][1]
    common = a.keys() & b.keys()
    return dict(**{k: statistics.median(m[k] for m, _ in samples)
                   for k in ('pss', 'rss_sum', 'private', 'threads')},
                peak_pss=max(m['pss'] for m, _ in samples),
                pss_delta=last['pss']-first['pss'],
                read_bytes=last['read_bytes']-first['read_bytes'],
                write_bytes=last['write_bytes']-first['write_bytes'],
                stable_threads=len(common), changed_threads=len(a.keys() ^ b.keys()),
                cpu_ms=round(sum(b[t][0]-a[t][0] for t in common)/1e6, 4),
                timeslices=sum(b[t][1]-a[t][1] for t in common))


def pulse():
    def request(field):
        return sp.check_output(['/usr/bin/pactl', 'get-sink-'+field, '@DEFAULT_SINK@'],
                               text=True, env=dict(os.environ, LC_ALL='C'), timeout=3)
    return 'muted' if 'yes' in request('mute') else re.search(r'(\d+)%', request('volume'))[0]


def describe(blocks):
    if len(blocks) != 6:
        return None
    if any(block.get('markup') != 'pango' for block in blocks):
        raise ValueError('expected Pango markup')
    text = [b['full_text'] for b in blocks]
    plain = [re.sub('<[^>]+>', '', s).strip() for s in text]
    if not (re.search(r'(muted|\d+%)', plain[0]) and '%' in plain[1]
            and '' in plain[2] and '' in plain[3] and '|' in plain[3]
            and re.fullmatch(r'\d{4}-\d\d-\d\d \d\d:\d\d', plain[4]) and '' in plain[5]):
        raise ValueError('unexpected six-block payload')
    return dict(audio=re.search(r'(muted|\d+%)', plain[0])[0],
                percent=float(re.search(r'([\d.,]+)%', plain[1])[1].replace(',', '.')),
                icon=next((s for s in plain[1] if '\uf240' <= s <= '\uf244'), None),
                bolt='' in plain[1], disk=plain[2], memory=plain[3], clock=plain[4],
                awake='#c8b58f' in text[5].lower())


class Stream:
    def __init__(self, cmd, env):
        self.start = CLOCK()
        self.proc = sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, start_new_session=True, env=env)
        self.pending = b''
        self.frames = self.size = 0
        self.ready = self.latest = self.battery = None
        self.header = False

    def read(self):
        chunk = os.read(self.proc.stdout.fileno(), 65536)
        if not chunk:
            raise RuntimeError('unexpected EOF')
        self.size += len(chunk)
        self.pending += chunk
        if len(self.pending) > 1048576:
            raise ValueError('oversize record')
        while b'\n' in self.pending:
            line, self.pending = self.pending.split(b'\n', 1)
            line = line.strip(b' ,\r')
            if not line or line == b'[':
                continue
            value = json.loads(line)
            if isinstance(value, dict):
                self.header = value.get('version') == 1
                continue
            if not self.header:
                raise ValueError('missing protocol header')
            self.frames += 1
            if len(value) == 6:
                self.battery = value[1]
                if 'No battery' in self.battery['full_text']:
                    continue
            frame = describe(value)
            if frame:
                if self.ready is None:
                    self.ready = round(1000*(CLOCK()-self.start), 3)
                self.latest = frame

    def close(self):
        # Only signal the private process group created above.
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGTERM)
            try:
                self.proc.wait(timeout=3)
            except sp.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()


def drain(streams, duration, until=None):
    deadline = CLOCK() + duration
    with selectors.DefaultSelector() as sel:
        for s in streams:
            sel.register(s.proc.stdout, selectors.EVENT_READ, s)
        while CLOCK() < deadline:
            for key, _ in sel.select(max(0, deadline-CLOCK())):
                key.data.read()
            if until and until():
                return
    if until:
        raise TimeoutError('no matching frame before deadline')


@contextmanager
def trial(label, binary, trace=None):
    with tempfile.TemporaryDirectory(prefix='bar-', dir='/tmp') as tmp:
        root = Path(tmp)
        marker = root/'awake'
        marker.mkdir()
        env = dict(os.environ, BAR_FIXTURE=str(marker))
        if label == 'upstream':
            cfg = (HERE/'status-rs.toml').read_text().replace('@DIR@', str(marker))
            file = root/'trial.toml'
            file.write_text(cfg)
            cmd = [binary, file]
        else:
            cfg = (HOME/'.config/i3status/config').read_text()
            old = str(HOME/'.cache/i3-awake/enabled')
            if cfg.count(old) != 1 or not re.search(r'(?m)^\s*interval\s*=\s*5\s*$', cfg):
                raise ValueError('unexpected status profile')
            file = root/'trial.conf'
            file.write_text(cfg.replace(old, str(marker/'enabled')))
            cmd = ['/usr/bin/i3status', '-c', file]
            if label != 'plain':
                adapter = HOME/'.local/bin'/('battery-filter' if label == 'current' else 'i3-battery-icons')
                cmd = ['/bin/sh', '-c', '/usr/bin/i3status -c "$1" | "$2"', 'bench', file, adapter]
        if trace is not None:
            cmd = ['strace', '-ff', '-qq', '-e', 'trace=execve', '-o', trace, '--', *cmd]
        s = Stream(cmd, env)
        try:
            drain([s], 6, lambda: s.ready is not None)
            s.marker = marker/'enabled'
            if trace is not None:
                yield s
                return
            s.pids = [s.proc.pid]
            if label in ('current', 'python'):
                children = Path(f'/proc/{s.proc.pid}/task/{s.proc.pid}/children')
                s.pids += list(map(int, children.read_text().split()))
                if len(s.pids) != 3:
                    raise RuntimeError('unexpected pipeline')
            if label == 'current' and not any(Path(f'/proc/{p}/exe').resolve() ==
                    HOME/'.local/libexec/magicbook/i3-battery-icons' for p in s.pids):
                raise RuntimeError('native adapter missing')
            s.producer = next(p for p in s.pids if Path(f'/proc/{p}/comm').read_text().strip()
                              == ('i3status-rs' if label == 'upstream' else 'i3status'))
            yield s
        finally:
            s.close()


def marker_probe(s, use_signal):
    durations = []
    for enabled in (True, False, True, False):
        t = CLOCK()
        if enabled:
            s.marker.touch()
        else:
            s.marker.unlink()
        if use_signal:
            os.kill(s.producer, signal.SIGUSR1)
        drain([s], 2, lambda: s.latest['awake'] == enabled)
        durations.append(round((CLOCK()-t)*1000, 3))
        drain([s], .12)
    return durations


def snapshot(label, binary, run):
    with trial(label, binary) as s:
        drain([s], 1)
        mem, _ = counters(s.pids)
        frame = s.latest
        expected = ''[sum(frame['percent'] >= n for n in [15, 35, 60, 85])]
        result = dict(case='single', run=run, label=label, ready_ms=s.ready, processes=len(s.pids),
                      **mem, battery_pct=frame['percent'], glyph_ok=expected == frame['icon'],
                      charging_bolt=frame['bolt'], audio_match=frame['audio']==pulse(),
                      clock_match=frame['clock']==time.strftime('%Y-%m-%d %H:%M'))
        if run == 1:
            if label == 'upstream':
                result['watch_ms'] = marker_probe(s, False)
            result['signal_ms'] = marker_probe(s, True)
        emit(**result)


def paired(labels, args, run):
    with ExitStack() as stack:
        ss = {k: stack.enter_context(trial(k, args.binary)) for k in labels}
        drain(ss.values(), 2)
        records = {k: [counters(s.pids)] for k, s in ss.items()}
        before = {k: (s.frames, s.size) for k, s in ss.items()}
        ref = ss['current'].latest
        checks = {k: {f: s.latest[f] == ref[f] for f in ref} for k, s in ss.items()}
        start = CLOCK()
        load = os.getloadavg()[0]
        for end in range(5, args.seconds+1, 5):
            drain(ss.values(), start + end - CLOCK())
            for k, s in ss.items():
                records[k].append(counters(s.pids))
        elapsed = round(CLOCK()-start, 3)
        for k, s in ss.items():
            frames, size = before[k]
            emit(case='paired', label=k, run=run, seconds=elapsed, load1=load,
                 frames=s.frames-frames, stream_bytes=s.size-size, same_as_current=checks[k],
                 **summarize(records[k]))


def trace_helpers(labels, binary):
    # Keep the observer out of performance samples. Report counts only.
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        for label in labels:
            path = Path(tmp)/label
            with trial(label, binary, path) as s:
                def calls():
                    return sum('execve(' in line and '= 0' in line
                               for log in path.parent.glob(label+'.*')
                               for line in log.read_text().splitlines())
                drain([s], 1)
                initial = calls()
                if initial == 0:
                    raise RuntimeError('missing exec trace')
                drain([s], 11)
                steady = calls()
                if label == 'upstream':
                    marker_probe(s, False)
                emit(case='exec_trace', label=label, startup=initial,
                     extra_execs_11s=steady-initial, watch_execs_4_changes=(
                     calls()-steady if label == 'upstream' else None))


def observe(seconds):
    """Observe only. This path never creates a client or sends a signal."""
    def children(p):
        return [Path('/proc')/x for x in (p/'task'/p.name/'children').read_text().split()]
    found = []
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if proc.stat().st_uid != os.getuid() or (proc/'comm').read_text().strip() != 'i3bar':
                continue
            for shell in children(proc):
                group = [shell, *children(shell)]
                if {str((p/'exe').resolve()) for p in group} == {
                        '/usr/bin/dash', '/usr/bin/i3status',
                        str(HOME/'.local/libexec/magicbook/i3-battery-icons')}:
                    found.append(group)
        except (PermissionError, FileNotFoundError, ProcessLookupError):
            continue
    if len(found) != 1:
        raise RuntimeError('expected one live MagicBook pipeline under i3bar')
    group = found[0]
    names = [(p/'comm').read_text().strip() for p in group]
    samples = []
    start = CLOCK()
    load = os.getloadavg()[0]
    for step in range(0, seconds+1, 5):
        time.sleep(max(0, start + step - CLOCK()))
        parts = [counters([p.name]) for p in group]
        if step == 0:
            emit(case='live_parts', pss=dict(zip(names, [v[0]['pss'] for v in parts])))
        samples.append(({k: sum(m[k] for m, _ in parts) for k in parts[0][0]},
                        {k: v for _, threads in parts for k, v in threads.items()}))
    emit(case='live', seconds=round(CLOCK()-start, 3), load1=load, **summarize(samples))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path, nargs='?', help='built i3status-rs executable')
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--seconds', type=int, default=30)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--live', action='store_true', help='passive observation of the existing bar')
    mode.add_argument('--trace', action='store_true', help='separate exec tracing of new trials')
    args = parser.parse_args()
    if args.rounds < 1 or args.seconds < 5 or args.seconds % 5:
        parser.error('positive rounds and a multiple of five seconds required')
    if args.live:
        return observe(args.seconds)
    if not args.binary:
        parser.error('provide the upstream binary or use --live')
    args.binary = args.binary.resolve(strict=True)
    if args.trace:
        return trace_helpers(LABELS, args.binary)
    rng = random.Random(42)
    labels = LABELS.copy()
    for run in range(1, args.rounds+1):
        rng.shuffle(labels)
        for label in labels:
            snapshot(label, args.binary, run)
        paired(labels, args, run)


if __name__ == '__main__':
    main()
