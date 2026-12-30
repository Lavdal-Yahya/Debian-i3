"""Private X11 terminal trial. Launch through tests/terminal.sh."""
import ctypes as c
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import time
import tty

home = Path.home()
assert home.name == 'home' and home.parent.name.startswith('tmp.')
assert Path(os.environ['XDG_RUNTIME_DIR']).parent == home.parent
assert os.environ['DISPLAY'] != os.environ['ORIGINAL_DISPLAY']
assert os.environ['DBUS_SESSION_BUS_ADDRESS'] != os.environ['ORIGINAL_BUS']
assert Path(os.environ['XAUTHORITY']).name == 'Xauthority'
assert not os.environ.get('I3SOCK')

clock = time.monotonic_ns


def worker():
    tty.setraw(0)
    sample = ('\x1b[2J\x1b[HMagicBook   /   Terminal trial\r\n\r\n'
              '  Regular   \x1b[1mBold\x1b[0m   \x1b[3mItalic\x1b[0m   \x1b[4mUnderline\x1b[0m\r\n'
              '  ➜  ~/Projects   main            ✓\r\n\r\n')
    for base in (40, 100):
        sample += '  ' + ''.join(f'\x1b[{i}m    \x1b[0m ' for i in range(base, base+8)) + '\r\n'
    sample += '\r\n  ┌──────────────────────────────┐\r\n  │  Ready for keyboard input    │\r\n  └──────────────────────────────┘\r\n'
    if sys.argv[-1] == 'show':
        name = 'Alacritty' if os.environ['TERM'] == 'alacritty' else 'Xfce Terminal'
        sample = sample.replace('MagicBook   /   Terminal trial', '  MagicBook   /   '+name)
    os.write(1, sample.encode())
    (home/'ready').write_text(json.dumps([os.environ['TERM'], *os.get_terminal_size()]))
    if sys.argv[-1] == 'show':
        time.sleep(20)
        return
    assert os.read(0, 1) == b'a'
    (home/'input').write_text(str(clock()))
    pasted = b''
    while len(pasted) < len(b'paste-check'):
        pasted += os.read(0, 20)
    assert pasted == b'paste-check'
    (home/'paste').touch()
    assert os.read(0, 1) == b'b'
    data = b''.join(f'\x1b[3{i%7+1}m{i:05d}  MagicBook    abcdefghijklmnopqrstuvwxyz\x1b[0m\r\n'.encode()
                    for i in range(10000))
    begin = clock()
    view = memoryview(data)
    while view:
        view = view[os.write(1, view):]
    os.write(1, b'\x1b[6n')
    answer = b''
    while not answer.endswith(b'R') and len(answer) < 40:
        answer += os.read(0, 1)
    elapsed = (clock()-begin)/1e6
    assert re.fullmatch(rb'\x1b\[\d+;\d+R', answer), answer
    (home/'done').write_text(json.dumps([elapsed, len(data)]))
    assert os.read(0, 1) == b'q'


if sys.argv[1] == 'worker':
    worker()
    sys.exit(0)

import gi
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk
binary, mode = sys.argv[1:]
assert mode in ('bench', 'view')
assert sp.check_output(['fc-match', '-f', '%{family}', 'Terminess Nerd Font Mono'], text=True) == 'Terminess Nerd Font Mono'
config = json.loads(Path('rust/themes/muted-gold.json').read_text())
for key, value in {'font-name':'Terminess Nerd Font Mono 18', 'font-use-system':False,
                   'color-use-theme':False, 'color-background':config['background'],
                   'color-foreground':config['foreground'], 'color-bold-is-bright':True,
                   'color-palette':';'.join(config['ansi']), 'scrolling-lines':10000}.items():
    sp.run(['xfconf-query','-c','xfce4-terminal','-p','/'+key,'-n','-t',
            'bool' if isinstance(value, bool) else 'int' if isinstance(value, int) else 'string',
            '-s', str(value).lower() if isinstance(value, bool) else str(value)],check=True)

x = c.CDLL('libX11.so.6')
xt = c.CDLL('libXtst.so.6')
x.XOpenDisplay.restype = c.c_void_p
display = c.c_void_p(x.XOpenDisplay(None))
assert display


def key(symbol, mods=()):
    for sym in mods:
        xt.XTestFakeKeyEvent(display, x.XKeysymToKeycode(display, sym), 1, 0)
    for sym in (symbol, *reversed(mods)):
        code = x.XKeysymToKeycode(display, sym)
        if sym == symbol:
            xt.XTestFakeKeyEvent(display, code, 1, 0)
        xt.XTestFakeKeyEvent(display, code, 0, 0)
    x.XSync(display, 0)


def copy_sample(left):
    # Select "Regular" in the synthetic sample, using the matched 12x28 cells.
    def move(offset):
        xt.XTestFakeMotionEvent(display, 0, left+offset, 70, 0)
        x.XSync(display, 0)
        time.sleep(.07)
    move(27)
    xt.XTestFakeButtonEvent(display, 1, 1, 0)
    move(60)
    move(108)
    xt.XTestFakeButtonEvent(display, 1, 0, 0)
    x.XSync(display, 0)
    time.sleep(.1)
    key(ord('c'), (0xffe3,0xffe1))
    time.sleep(.15)
    selected = sp.check_output(['xclip','-selection','clipboard','-out'], timeout=3)
    assert selected.strip() == b'Regular', selected


def shot():
    root = Gdk.get_default_root_window()
    return Gdk.pixbuf_get_from_window(root, 0, 0, root.get_width(), root.get_height())


def capture(name):
    if 'TERMINAL_CAPTURES' in os.environ:
        dest = Path(os.environ['TERMINAL_CAPTURES'])/(name+'.png')
        shot().savev(str(dest), 'png', [], [])


def snapshot(p):
    root = Path('/proc')/str(p.pid)
    mem = {k:int(v) for k,v in re.findall(r'^(\w+):\s+(\d+) kB', (root/'smaps_rollup').read_text(), re.M)}
    ticks = sum(map(int,(root/'stat').read_text().rsplit(')',1)[1].split()[11:13]))
    return dict(pss=mem['Pss'], rss=mem['Rss'], private=mem['Private_Clean']+mem['Private_Dirty'],
                threads=len(list((root/'task').iterdir())), ticks=ticks)


def wait_for(p, marker):
    deadline = time.monotonic()+12
    path = home/marker
    while time.monotonic()<deadline:
        if p.poll() is not None:
            raise RuntimeError(f'{p.args[0]} exited with {p.returncode} waiting for {marker}')
        if path.exists() and (marker=='paste' or path.stat().st_size):
            return path
        time.sleep(.002)
    raise TimeoutError(marker)


def launch(name, show=False):
    for marker in ('ready','done','input','paste'):
        (home/marker).unlink(missing_ok=True)
    cmd = ([binary, '-v', '-e'] if name == 'alacritty' else
           ['/usr/bin/xfce4-terminal', '--disable-server', '--hide-menubar', '--hide-toolbar',
            '--hide-scrollbar', '--execute'])
    cmd += [sys.executable, '-IB', str(Path(__file__).resolve()), 'worker', 'show' if show else 'measure']
    return sp.Popen(cmd, stdout=sys.stderr)


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()


def measure(name, run):
    t = clock()
    p = launch(name)
    try:
        meta = json.loads(wait_for(p,'ready').read_text())
        ready = round((clock()-t)/1e6,2)
        time.sleep(.45)
        assert wm.poll() is None and compositor.poll() is None
        a = snapshot(p)
        time.sleep(1)
        b = snapshot(p)
        begin = clock()
        key(ord('a'))
        latency = (int(wait_for(p,'input').read_text())-begin)/1e6
        sp.run(['xclip','-selection','clipboard','-in','-loops','0'], input=b'paste-check',
               stdout=sp.DEVNULL,stderr=sp.DEVNULL,check=True)
        key(ord('v'), (0xffe3,0xffe1))
        wait_for(p,'paste')
        base = snapshot(p)
        key(ord('b'))
        elapsed, size = json.loads(wait_for(p,'done').read_text())
        time.sleep(.4)
        end = snapshot(p)
        before = shot().get_pixels()
        key(0xff55,(0xffe1,))
        time.sleep(.35)
        # Ignore the cursor on the last row. Compare the upper half only.
        upper = len(before)//2
        scroll = before[:upper] != shot().get_pixels()[:upper]
        key(0xff56,(0xffe1,))
        time.sleep(.2)
        key(ord('q'))
        assert p.wait(timeout=5) == 0
        hz = os.sysconf('SC_CLK_TCK')
        print(json.dumps(dict(name=name,run=run,term=meta[0],cells=meta[1:],ready_ms=ready,
                              key_ms=round(latency,3),trace_ms=round(elapsed,2),trace_bytes=size,
                              idle_cpu_ms=(b['ticks']-a['ticks'])*1000/hz,
                              trace_cpu_ms=(end['ticks']-base['ticks'])*1000/hz,
                              idle_pss=b['pss'],idle_rss=b['rss'],idle_private=b['private'],
                              threads=b['threads'],after_pss=end['pss'],scroll_changed=scroll,
                              paste=True)), flush=True)
    finally:
        stop(p)


wm_cfg=home/'test-i3'
wm_cfg.write_text('# i3 config file (v4)\nfont pango:monospace 10\ndefault_border pixel 0\n')
wm = sp.Popen(['/usr/bin/i3','-c',wm_cfg],stdout=sp.DEVNULL)
try:
    time.sleep(.45)
    cmd = ['/usr/bin/picom', '--config', Path('configs/picom/picom.conf').resolve()]
    if os.environ.get('TEST_XRENDER'):
        cmd.extend(['--backend','xrender','--no-vsync'])
    compositor=sp.Popen(cmd, stdout=sys.stderr)
    try:
        time.sleep(.65)
        assert wm.poll() is None and compositor.poll() is None
        if mode=='bench':
            for run in range(4):
                for name in (['xfce','alacritty'] if run%2==0 else ['alacritty','xfce']):
                    measure(name,run)
        else:
            windows=[]
            try:
                for name in ('xfce','alacritty'):
                    p=launch(name,True)
                    windows.append(p)
                    wait_for(p,'ready')
                    time.sleep(.5)
                time.sleep(.75)
                tree=sp.check_output(['xwininfo','-root','-tree'],text=True)
                assert 'Alacritty' in tree and 'Xfce4-terminal' in tree, tree[:650]
                assert all(p.poll() is None for p in windows) and compositor.poll() is None
                capture('terminal-'+mode)
                image = shot()
                pixels = image.get_pixels()
                stride, step = image.get_rowstride(), image.get_n_channels()
                # Test for text in each half. A mapped GLX window can still be black.
                for left in (0, 640):
                    bright = sum(pixels[y*stride+x*step] > 135
                                 for y in range(120) for x in range(left,left+640))
                    if bright < 100:
                        raise RuntimeError(f'No visible sample text in pane at x={left}')
                for side in (0,640):
                    copy_sample(side)
                print('PASS i3 split, both classes, visible samples, clipboard copy and Picom',mode)
            finally:
                for p in windows:
                    stop(p)
    finally:
        stop(compositor)
finally:
    stop(wm)
    x.XCloseDisplay(display)
