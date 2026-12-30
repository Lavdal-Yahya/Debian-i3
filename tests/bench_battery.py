#!/usr/bin/python3
"""Compare two owned filter processes. Never signal a pre-existing process."""
import argparse
import json
import os
from pathlib import Path
import resource
import selectors
import statistics
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]


def memory(child):
    lines = Path(f"/proc/{child.pid}/smaps_rollup").read_text().splitlines()
    kv = {a: int(b.split()[0]) for a, b in (s.split(":", 1) for s in lines if ":" in s and s.endswith("kB"))}
    return kv["Pss"], kv["Private_Clean"] + kv["Private_Dirty"]


def example():
    blocks = [{"name": name, "color": "#c8b58f", "full_text": "test"}
              for name in ("volume", "battery", "disk", "memory", "tztime", "path_exists")]
    for n in range(101):
        for glyph in ("\uf243", "\uf0e7"):
            blocks[1]["full_text"] = f"<span font_family='FontAwesome'>{glyph}</span> {n}%"
            blocks[1]["urgent"] = n < 15
            yield b"," + json.dumps(blocks, ensure_ascii=False).encode() + b"\n"


def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def replay(binary, data):
    start_cpu = cpu()
    start = time.perf_counter()
    subprocess.run([binary], input=data, stdout=subprocess.DEVNULL, check=True, timeout=10)
    return (time.perf_counter()-start)*1000, (cpu()-start_cpu)*1000


def request(child, line):
    start = time.perf_counter_ns()
    child.stdin.write(line)
    child.stdin.flush()
    with selectors.DefaultSelector() as sel:
        sel.register(child.stdout, selectors.EVENT_READ)
        if not sel.select(timeout=3):
            raise TimeoutError("no frame")
    response = child.stdout.readline()
    elapsed = (time.perf_counter_ns()-start)/1e6
    if not response:
        raise RuntimeError("unexpected exit")
    return response, elapsed


def live(binary, config):
    # Give both producer and consumer their own pipes. Only the new pair is measured.
    with subprocess.Popen(["i3status", "-c", config], stdout=subprocess.PIPE) as producer:
        with subprocess.Popen([binary], stdin=producer.stdout, stdout=subprocess.PIPE,
                              bufsize=0) as child:
            try:
                producer.stdout.close()
                pending = b""
                frames = 0
                deadline = time.monotonic()+12
                with selectors.DefaultSelector() as sel:
                    sel.register(child.stdout, selectors.EVENT_READ)
                    while frames < 2:
                        if not sel.select(max(0, deadline-time.monotonic())):
                            raise TimeoutError("i3status did not deliver two updates")
                        chunk = os.read(child.stdout.fileno(), 65536)
                        if not chunk:
                            raise RuntimeError("unexpected status EOF")
                        pending += chunk
                        while b"\n" in pending:
                            line, pending = pending.split(b"\n", 1)
                            if line.lstrip(b", ").startswith(b"[") and line.strip() != b"[":
                                blocks = json.loads(line.lstrip(b", "))
                                if not any(b.get("name") == "battery" for b in blocks):
                                    raise RuntimeError("no battery block")
                                frames += 1
                a, b = memory(producer), memory(child)
                return a[0]+b[0], b[0], b[1]
            finally:
                producer.terminate()
                child.terminate()


def main():
    args = argparse.ArgumentParser()
    args.add_argument("binary", type=Path)
    args.add_argument("--live-config", type=Path, help="also sample new i3status pairs on a 5 s config")
    opts = args.parse_args()
    bins = [ROOT/"scripts/i3-battery-icons", opts.binary.resolve()]
    lines = list(example())
    data = b"".join(lines[i % len(lines)] for i in range(10000))
    baseline = []
    for binary in bins:
        timings = []
        responses = []
        with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                for item in [b'{"version":1}\n', b'[\n']:
                    if request(child, item)[0] != item:
                        raise ValueError("header changed")
                for line in lines:
                    response, ms = request(child, line)
                    if response[:1] != b",":
                        raise ValueError("lost separator")
                    responses.append(json.loads(response[1:]))
                    timings.append(ms)
                print("Python" if not baseline else "Rust", "PSS/private KiB", memory(child),
                      "round trip p95 ms", round(sorted(timings)[191], 4), flush=True)
            finally:
                child.stdin.close()
                child.wait(timeout=3)
        if baseline and responses != baseline:
            raise ValueError("semantic mismatch")
        baseline = responses
    print("PASS: 202 matched frames")
    for i, binary in enumerate(bins):
        values = [replay(binary, data) for _ in range(7)]
        print(["Python", "Rust"][i], "10k frames median wall/CPU ms",
              [round(statistics.median(v), 3) for v in zip(*values)], flush=True)
    if opts.live_config:
        for i in [0, 1, 1, 0, 0, 1]:
            print(["Python", "Rust"][i], "pair PSS, filter PSS and private KiB",
                  live(bins[i], opts.live_config), flush=True)


if __name__ == "__main__":
    main()
