# EV2-088 desktop interaction baseline

**Complete: 27 fresh workers passed in 540.53s on 5 December 2026.** This baseline precedes the
EV2-089–093 hierarchy, keyboard and appearance changes. It measures inspection
in Edit mode, with static Position/Appearance entities and small Parent groups;
it does not measure running organism throughput.

The [benchmark program](../../tools/desktop_interaction_benchmark.py) runs each
population/configuration/repeat in a fresh, serial process. Populations are
1,000, 3,000 and 10,000; each case has three workers, three warmup cycles and ten
retained samples per worker. Reported medians and nearest-rank p95 values use
all 30 raw samples of the same metric. Min/max and worker reports retain noise
and process variation. Construction/import costs are separate from interaction
timings.

| Configuration | Visible native windows | Constructed windows |
| --- | --- | --- |
| `main_only` | Simulation | Simulation |
| `entities_only` | Entities | Simulation, Entities |
| `all_five` | Simulation, Entities, Components, Systems, World | All five |

The hidden Simulation owner in `entities_only` is counted explicitly. Windows
overlap on the recorded virtual display; five visible top levels does not mean
five unobscured screens. Refresh counters include hidden roles, and auxiliary
refresh methods have separate counters.

Timing domains remain distinct: synchronous desktop refresh; refresh plus Qt
pending-event/paint processing; session selection including subscriber work;
Qt field/search or mouse callbacks; and native xdotool input through observed
state plus a new paint. Native timings include process startup, X11 IPC, Qt
dispatch and observation overhead. Focus, resets and correctness checks sit
outside measured spans. QtTest mouse timings are labeled separately from native
input. No fixed settling delay is added inside native timing spans.

Every worker checks the supported world fingerprint, component-store order,
RNG, history token, dirty state and tick. Selection/camera/filter changes are
intentional presentation operations. All native windows share one controller
and session. The sole simulation timer remains inactive throughout sampling;
one explicit timeout emission in Edit calls advance exactly once and advances
zero world ticks. More windows must not create more simulation clocks.

Memory samples record current Linux RSS and process peak RSS in KiB after
imports, fixture construction, desktop construction, warmup, sampling and
shutdown. They describe whole processes, including Qt/NumPy/caches, input
instrumentation, retained fixture data and the detached correctness oracle;
they are not per-window allocations or a promise that shutdown
returns RSS to its import value.

The source manifest/archive retain the measured runtime, benchmark and helper
sources, SHA-256 values, Git identity/dirty-source summary and dependency
provenance. Archive allowlists exclude settings, recovery data, display
credentials, `.git`, virtual environments and unrelated files. Source drift
rejects the batch. Use that archive when reproducing this older baseline after
later runtime changes.

The 10,000-entity case is an inspection stress measurement, not a realtime
capacity promise. Physical dual monitors, mixed DPI, Wayland, Windows and macOS
remain outside this X11 baseline. Later EV2-095 compares measured costs before
choosing an optimization; EV2-088 itself changes no editor runtime behaviour.

## Recorded results

The [verification record](interaction-baseline-verification.json) embeds all nine
pooled cases and links the hashed worker reports. The
[frozen source archive](../../docs/artifacts/editor-v2-scale088-source.tar.gz)
retains the measured implementation. The run used an AMD Ryzen 5 5500U, 12 affinity
CPUs, WSL2 Linux 5.15, 7,785,648 KiB total RAM, Python 3.12.3, NumPy 2.5.4 and
Qt/PySide6 6.12.1. Container CPU/memory limits were unavailable. The authenticated
virtual X11 screen was 1800×1000 at 96 logical DPI/DPR 1; xdotool was 3.20160805.1.

Values below are median/p95 in milliseconds, N=30 per populated cell. A dash
means that editor window was hidden or absent for that input domain.

| Entities | Configuration | Refresh + pending paints | Native Entities search, including IPC | Native viewport Fit, including IPC |
| --- | --- | --- | --- | --- |
| 1,000 | `main_only` | 35.04/44.24 | — | 43.09/52.36 |
| 1,000 | `entities_only` | 9.56/11.82 | 127.75/147.93 | — |
| 1,000 | `all_five` | 71.23/94.76 | 135.31/157.10 | 45.15/54.33 |
| 3,000 | `main_only` | 75.87/103.78 | — | 82.42/110.51 |
| 3,000 | `entities_only` | 22.67/50.51 | 226.49/253.21 | — |
| 3,000 | `all_five` | 124.67/169.65 | 231.20/265.01 | 84.92/108.35 |
| 10,000 | `main_only` | 218.42/314.91 | — | 230.98/276.45 |
| 10,000 | `entities_only` | 71.59/121.10 | 566.95/662.87 | — |
| 10,000 | `all_five` | 344.32/414.94 | 564.08/678.59 | 228.42/280.10 |

After-sample RSS across workers ranged from 120.7 to 202.4 MiB; maximum process
peak was 210.6 MiB. Those whole-process numbers include the retained oracle and
allocator variation. They do not estimate each window's incremental memory.
All 27 workers retained tick 0, zero active application timers and zero advance
calls during sampling. One explicit timeout called the controller exactly once
without advancing the world. World/store/RNG/history/dirty invariants passed.

Focused benchmark tests passed 29 cases in 0.70s, including 17 new cases. A small
native smoke passed all three configurations before the retained run. Native
input deadlines, source drift and state violations are failures, not samples
that are discarded from a successful result.

Reproduce the measured revision by extracting the source archive to a temporary
directory, installing the recorded desktop dependencies and running its archived
`source/tools/desktop_interaction_benchmark.py` under an authenticated X11 setup.
The archive includes helper source and dependency checksums, not installed X11
binaries or display credentials. The exact retained command is in the JSON
record; use a new empty output directory for each run.
