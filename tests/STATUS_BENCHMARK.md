# Status backend comparison

These opt-in tests target the deployed six-block MagicBook profile and a
laptop with a battery, i3status 2.15, a working Pulse-compatible default
sink and both battery adapters. Run from the repository root as the desktop
user. No installer uses the benchmark profile. Each command writes JSON
lines to stdout except the standalone adapter replay, which writes text.

## Recreate the candidate

The test version is the [i3status-rs 0.36.2 source revision](https://github.com/greshake/i3status-rust/tree/db4d4c384730050dfbb8e68202d8db3848c665e9).
It was built with its bundled Cargo.lock, default PulseAudio support and
the release profile with thin LTO. Download the
[crate archive](https://static.crates.io/crates/i3status-rs/i3status-rs-0.36.2.crate)
for the exact published manifest and lockfile. Use an isolated build tree. The build
needs a recent Rust toolchain, GCC/G++, Make, CMake, Perl, libclang with
headers, pkg-config, libpulse and libsensors development files. Run
`cargo build --release --locked` inside the verified crate source. Set
`candidate` to the absolute path of the resulting i3status-rs binary.
The tools and theme managers do not need these extra dependencies.

| Verification | SHA-256 |
|---|---|
| Crate archive | `0da495ef567873bd5b9b13d5518b65c8aa6c14155b3ebd600ad383ec8c2d0cdd` |
| Crate Cargo.lock | `80fd9540df0330cb1eefdf2e5f9f40035a2ea50e882ae0e4ab7269cc246cf584` |

The [candidate profile](status-rs.toml) uses six blocks. It polls battery,
disk, memory and clock at five seconds, subscribes to PulseAudio and
watches the parent of a temporary marker. A custom block runs a small
shell command at startup, on events and on explicit refresh. The marker
directory has to exist when the watch starts. This test supplies it.
The battery icon progression uses twenty equal bins. The approximate RAM
threshold is tied to the reference laptop. Do not install this fixture.

## Run

```sh
python3 -B tests/bench_status.py --live --seconds 60
python3 -B tests/bench_status.py "$candidate" --rounds 3 --seconds 30
python3 -B tests/bench_status.py "$candidate" --trace
python3 -B tests/status_battery.py "$candidate"
python3 -B tests/status_audio.py "$candidate" "$pulse_binary" "$pulse_module_directory"
python3 -IB tests/bench_battery.py "$HOME/.local/libexec/magicbook/i3-battery-icons"
```

* Live observation only reads the installed i3bar child pipeline. The
  other modes create independent sessions with private pipes and send
  signals exclusively to new trials. They leave the i3bar renderer out of
  scope. Do not press the audio or keep-awake keys during timed runs.
  The existing shortcuts send refresh signals to all i3status instances.
* The main run shuffles launch order with seed 42. It samples one extra
  candidate at a time one second after the first complete frame, checks
  the observed Pulse state, and tries four marker transitions in round
  one. It then runs all four side by side for a matched observation window
  after a two-second settling period. The login session remains active.
* Each paired row reports median memory and thread samples at five-second
  intervals including endpoints, plus total frames, pipe bytes and charged
  storage I/O over that window. RSS sums double count shared pages. PSS
  divides shared pages among all mappers, so compare results within a
  scenario. CPU milliseconds and scheduled slices are differences of
  /proc task schedstat for thread IDs with matching start times at both
  ends. These omit short-lived threads and children. Scheduled slices are
  not hardware wakeups. Inspect thread churn and separate exec traces.
* The trace needs strace. It counts successful execve calls in new groups
  and deletes its scratch logs. No performance samples use tracing.
* The battery test requires bubblewrap and user namespaces. It exposes
  synthetic supply files at /sys/class/power_supply inside each child
  namespace with a read-only view of the host. Values include thresholds,
  a worn battery and missing hardware. Compare the recorded semantic
  fields across candidates. The test does not draw the Pango output.
* For the audio test, point pulse_binary and pulse_module_directory to a
  compatible PulseAudio executable and its modules. The test loads only a
  null sink and a private Unix socket in a temporary directory. It checks
  the sink identity and addresses that socket explicitly on every change.
  Timings include pactl. Repeat with `--refresh` to leave 150 ms between
  operations and signal only the test i3status producer after each change.
  i3status-rs gets no signal because the actual bindings target i3status.
  This does not test PipeWire reconnects or hardware.
* The replay checks semantic agreement on 202 synthetic frames and repeats
  a 10,000-frame workload seven times. Filter-only latency is distinct from
  full backend startup and time to redraw the bar.

## Decision rule

Preserve all essential behavior, require at least 3 MiB lower steady PSS
than the deployed backend, and reject periodic child creation or new
CPU/wakeup regressions. Require less than 10 ms warm p95 added processing.
A candidate that fails an early gate does not need an hour-long soak.
Before any rollout, repeat on a clean session, verify suspend/resume and
refresh bindings, exercise every theme and run sustained energy trials.
