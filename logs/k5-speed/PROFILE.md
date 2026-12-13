# K5 interpreter performance

## Inputs and measurement

Base: `3aaf990`. Protocol compiled with this worktree's compiler/runtime and
bonds, using the OS's protocol platform adapted to the current runtime.
Module: 623324 bytes, SHA256
`5fb5ac48c175119c9789f9140d4c39b2cd0ee82cf0a60464212871f1a1640560`.
The source OS worktree is read-only. All builds and execution are in the pod.

`tests/kernel/wasm_speed_prepare.py` prepares an isolated OS tree with explicit
lock hashes and the compatibility changes described in QUESTIONS.md. Build it
with `nice make -j4 m1b-images`. `tests/kernel/wasm_speed.py` runs either hosted
or the OS's actual m1b QEMU TCG machine. Neither script is in existing targets.

Fuel is the interpreter's meter: original wasm instruction charges plus bulk
byte and grow-page charges. It is not a hardware instruction count. Hosted
sends a start and four timers, with 32 memory pages and a 10000-round module
budget. The kernel receives the real OS event stream. Compare variants within
a mode, accounting for event fuel; do not compare absolute step latency across
these different traces. Load is timed separately from instantiation and init.
Kernel load timing has whole-second resolution, as in the OS's existing log.

## Baseline hosted

Command in `/work/k5-speed`:

```
python3 tests/kernel/wasm_speed.py hosted build/k5/os/build/protocol.wasm --steps 5 --output build/k5/base-hosted.json
python3 tests/kernel/wasm_speed.py hosted build/k5/os/build/protocol.wasm --steps 5 --profile --output build/k5/base-profile.json
```

Uninstrumented: load 3.272 s, start 24.808 s / 15788462 fuel;
four timers 0.467, 0.462, 0.458, 0.465 s, total 1402199 fuel,
757127 fuel/s after start, 644811 fuel/s including start.
These first measurements overlap OS preparation on the shared pod; later
comparisons need to account for this. The pod has 96 visible CPUs but an
8-CPU cgroup quota and other users' processes. Profile timings are not rates.

## Profile

GCC `-O2 -pg`, gprof, five events; flat profile saved separately.
128545607 calls to the hosted event pump; `S31` is `wasm_run`, with
116061787 Amae statement executions, approximately 6.75 per measured fuel.
The loader already resolves control flow and decodes LEB128 at load; the run
loop uses fixed 16-byte records, byte-backed locals, value/call stacks, and
several superinstructions. Reimplementing predecode would duplicate it.

| Function | Sampled self CPU | Calls |
|---|---:|---:|
| hand_over_world | 38.70% | 128545607 |
| t_int | 8.50% | 247541708 |
| amae_world_event (inlined scheduler included) | 8.20% | 128545608 |
| t_var | 7.70% | 269748518 |
| S31 (wasm_run statement dispatcher) | 6.39% | 116061787 |
| t_bin | 3.74% | 141459137 |
| keep | 2.23% | 22773460 |
| step_over | 2.06% | 257091212 |
| t_load | 2.06% | 106951083 |

Disassembly confirms `hand_over_world` probes sixteen 4-KiB stack pages on
*every call*, before examining its sources: its 64-KiB read buffer triggers
GCC's default stack-clash protection even when no input is available. This
is hosted-specific and cannot explain the kernel's low rate.

The scheduler also allocates, copies and frees the runnable-soul pointer
snapshot every Amae round, even for one soul. Kernel allocation scans the
entire boundary-tag heap; #72 changes that allocator. Avoiding the allocation
for small worlds is independent of the allocator and preserves the round's
snapshot (new souls must still wait until the next round).

## Remaining measurements

Kernel baseline, #72, implementation variants and full regression results
are pending. No kernel speedup or 10x result is claimed by this checkpoint.

## Runtime changes (initial hosted measurements)

The small-world round snapshot removes one allocate/copy/free cycle per Amae
statement without changing scheduling, patience, fading or the snapshot's
lifetime. The hosted input buffer has platform lifetime, avoiding its stack
probes while retaining the same reads and world-event delivery order.

| Variant | Load s | Start s | Later fuel/s |
|---|---:|---:|---:|
| Base | 3.272 | 24.808 | 757127 |
| #72, interpreter runtime only | see heap-hosted.json | see heap-hosted.json | 805399 |
| Stack round snapshot | 2.340 | 20.930 | 715408 |
| Snapshot + hosted input buffer | see pump-hosted.json | see pump-hosted.json | 1119967 |

These runs use the first module hash above and overlap other work on the pod.
The small later-step differences are not sufficient evidence of a win/loss.
The stack-probe removal has independent profile/disassembly evidence. Five
assignment fusions reduced `wasm_run` statement calls from 116061787 to
114600300 on the same original fuel trace (1.26%); they do not remove the
interpreter's fundamental per-statement scheduling and boxed-value costs.

The first kernel trace loaded in 279 s, but later showed protocol JSON faults
from a newly activated elsewhere handshake in the legacy OS adapter. It is
**not** a valid comparison baseline. The preparation script now consumes those
presence/space events in the legacy adapter, and kernel benchmarks reject
protocol faults. Corrected-module measurements are pending.

Validation so far: bootstrap passed (83 s), ddc passed (53 s), hosted golden
recordings 148 passed, 0 failed (100 s). The full matrix remains in progress.
