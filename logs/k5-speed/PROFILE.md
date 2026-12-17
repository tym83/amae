# K5 interpreter performance

## Reproduction and measurement contract

Base: `3aaf990`. #72: `e1ed6f8`, applied to a scratch source copy in the pod;
its original worktree and the OS worktree remain untouched. All builds, tests,
profiles and QEMU runs use `/work/k5-speed` through `logs/pod.sh`.

The fixed protocol is 623347 bytes, SHA256
`edce6ef6d36d86315b24791d8e301301536a80551578d9d7f24ae8561025d452`.
It was built with the base Amae compiler/runtime and current bonds, using the
OS protocol build script. Every interpreter-only variant below interprets this identical file;
the protocol's runtime is not changed when comparing interpreter variants.
`tests/kernel/wasm_speed_prepare.py` prepares the isolated OS tree and records
its exact source tree hashes and compatibility adaptations. Current bonds,
new platform hooks and consuming presence/space in the legacy JSON adapter
are necessary for this older OS source to use the requested current toolchain.
See QUESTIONS.md. The first module/trace predating that adapter correction is
not a valid kernel baseline.

Inside the pod (OS_COPY is a copied selfos-rk tree; DEPS has its pinned sources):

```sh
export TMPDIR=/work/k5-speed/build/k5/tmp
mkdir -p "$TMPDIR"
python3 tests/kernel/wasm_speed_prepare.py --os OS_COPY --out build/speed-os --deps DEPS
(cd build/speed-os && nice make -j4 m1b-images)
python3 tests/kernel/wasm_speed.py hosted build/speed-os/build/protocol.wasm --steps 5 --output build/native.json
python3 tests/kernel/wasm_speed.py hosted build/speed-os/build/protocol.wasm --steps 5 --profile --output build/profile.json
python3 tests/kernel/wasm_speed.py kernel --os build/speed-os --steps 5 --timeout 3600 --output build/tcg.json
```

To compare interpreter-only variants, build each isolated relations image and
pass `--image variant/build/relations-g1.elf` to kernel mode, retaining the same
OS copy, peers and protocol. Hosted `--input-mode bytes` is the default and
matches the OS's owned module buffer; `--input-mode region` diagnoses argument
copy costs. `--load-only` isolates validation/predecode. `--profile` writes
`build/wasm-speed/gprof.txt`; profiled rates are never used as ordinary rates.
These scripts are intentionally outside the Makefile and existing tests.

The reported unit is wasm **fuel/s**, following the OS's counter: original
wasm instructions plus bulk-byte and grow-page charges. It is not a hardware
instruction count. Hosted sends a start and four fixed TIMER events with 32
pages, a 10000-round module budget and the reference host's machine refusals.
TCG runs the OS's actual m1b machine with real peer/lineage events. Compare
variants within a mode; these are different event traces. Each JSON contains
every event's fuel and latency. Load excludes instantiation and amae_init;
kernel load has the OS logger's whole-second precision; hosted `now` has
one-millisecond precision.

The final runs use Ubuntu GCC 13.3.0, Clang 18.1.3 and QEMU 8.2.2. The OS
machine is q35/TCG with seven vCPUs, 2 GiB guest RAM and OVMF. The shared pod
has an 8-CPU cgroup quota (`800000 100000`), 16 GiB RAM and other users' processes. Wall time
is noisy; hosted JSON also records total child CPU time. Small differences
are not evidence of a speedup. The pod was evicted during early measurements;
completed results survived, interrupted runs were restarted. Subsequent
TMPDIRs live on /work to avoid the pod's 4-GiB ephemeral-storage limit.

## What the profiles found

The base already predecodes code into fixed 16-byte records with decoded
immediates, resolved branches and block ends. It already has a weighted
binary dispatch tree, several fused instructions, byte-backed locals, value
and call stacks. There is no runtime LEB128 decoding in the instruction loop.

The original borrowed-region profile executes 116061787 `wasm_run` Amae
statements (S31), about 6.75 statements per measured fuel, and calls the
scheduler/event pump 128545607 times. Selected self CPU samples:

| Function | Region input | Calls |
|---|---:|---:|
| hand_over_world | 38.70% | 128545607 |
| t_int | 8.50% | 247541708 |
| amae_world_event, including inlined scheduler | 8.20% | 128545608 |
| t_var | 7.70% | 269748518 |
| S31 / wasm_run | 6.39% | 116061787 |
| t_bin | 3.74% | 141459137 |
| keep | 2.23% | 22773460 |
| step_over | 2.06% | 257091212 |
| t_load | 2.06% | 106951083 |

That first hosted driver used a borrowed region, hiding the OS's largest load
cost. Repeating with owned bytes and the corrected module puts `keep` at
**69.49% / 51.14 sampled CPU seconds** for the entire five-event run; the load
itself takes 56.423 s with instrumentation. Passing `bin` into `wasm_leb`
deep-copies the entire 623-KB owned module on every immediate. The borrowed
region does not copy its backing memory. The loader-only region profile has
8578213 statements in `wasm_code`, 3873917 in `wasm_leb`, and 140444 ritual
calls. This is repeated whole-module copying, not unavoidable decoding work.

Disassembly also shows sixteen 4-KiB stack probes in `hand_over_world` on
every round: its automatic 64-KiB input buffer triggers GCC stack-clash
protection before checking whether input exists. This is hosted-specific.

The scheduler allocates/copies/frees its runnable-soul snapshot every round,
even for one soul. The kernel allocator already uses power-of-two free lists
in `runtime/kernel/pf.c`; #72's allocator changes affect bare/wasm, not that
allocator. Its kernel benefit comes from shared core list/map handling.
Generic variable lookup, temporary boxed arithmetic values, dispatch and
fading/step bookkeeping remain substantial per-instruction work.

## Changes and controlled experiments

1. Use a stack snapshot for worlds with at most 16 souls, retaining the
   original heap fallback and round snapshot semantics. No scheduling,
   patience or fading rule changes.
2. Give the hosted input buffer static lifetime, removing the stack probes.
   World-event handling and copied input remain unchanged.
3. Fuse five producer/local.set sequences: constant, local copy, local plus
   constant, and local-address i32/i64 loads. Never cross segment/branch
   boundaries. Original validation, maximum stack, fuel and opcode counts
   remain intact. On the original trace this reduces wasm_run statement calls
   from 116061787 to 114600300, only **1.26%**, not an order of magnitude.
4. Decode single-byte LEB128 values in place; copy at most 5/10 bytes to the
   existing decoder for longer values. Preserve malformed/overflow checks.
   This removes whole-module argument copies at all 57 internal call sites.

Rejected scratch experiments: caching the dispatch opcode in an Amae variable
adds a scheduled statement and did not help; inline C value constructors,
explicit fixed-width byte loads/stores and hosted LTO did not show a reliable
improvement. In one matched run fixed-width loads consumed 14.079 CPU seconds
versus 13.294 for the existing byte implementation. These exploratory comparisons are hosted only; no TCG acceleration is
inferred from them. None is in the final code.

The final owned-byte profile reduces `keep` from 51.14 to 0.71 sampled CPU
seconds (4.82% of the final sample). Remaining self CPU: `t_int` 15.08%,
`t_var` 12.57%, wasm_run 12.57%, scheduler/event delivery 8.15%, `t_bin` 5.50%,
`t_load` 3.94%. There are still 126034210 scheduled/event-pump calls and
114600264 wasm_run statement calls. The data-copy pathology is removed;
generic expression evaluation and scheduling are the remaining bottleneck.
The final loader still executes 9537101 statements in wasm_code and 1836552
in wasm_leb, at least 11.37 million between those two routines alone. This
explains why eliminating the large copies leaves a load time measured in
tens of seconds under TCG rather than making loading instantaneous.

## Final measurements

Hosted, owned bytes, uninstrumented (five events):

| Variant | Load s | Start s | Later fuel/s | Later / base | Total child CPU s |
|---|---:|---:|---:|---:|---:|
| Base | 31.493 | 23.312 | 705327 | 1.00x | 48.800 |
| #72 | 32.792 | 22.706 | 722034 | 1.02x | 50.837 |
| Stack round snapshot | 29.777 | 22.010 | 818559 | 1.16x | 48.790 |
| + hosted buffer | 27.178 | 10.653 | 1441101 | 2.04x | 37.127 |
| + assignment fusions | 52.489 | 11.278 | 1282883 | 1.82x | 61.827 |
| + bounded LEB (final) | 1.398 | 10.714 | 1407823 | 2.00x | 12.674 |

The final hosted load is 22.53x faster than base; subsequent-event throughput
is 2.00x. These individual shared-pod timings are not statistical estimates.
In particular the fusion stage's load timing varies sharply; the profile
supports the bounded-copy change, not a load improvement from fusion.

`*-owned-hosted.json` and `*-valid-kernel.json` support the final comparisons.
The earlier `base-hosted.json`, `heap-hosted.json`, `round-hosted.json` and
`pump-hosted.json` are historical borrowed-region measurements of the first
module and must not be substituted into these comparisons.

TCG, five events (the hosted-buffer change is absent from kernel binaries):

| Variant | Load s | Start s | Later fuel/s | Later / base | Later step range s |
|---|---:|---:|---:|---:|---:|
| Base | 293 | 288.387 | 60418 | 1.00x | 5.721–12.322 |
| #72 | 263 | 264.808 | 67706 | 1.12x | 5.098–10.529 |
| Stack round snapshot | 258 | 257.777 | 69648 | 1.15x | 4.800–10.141 |
| + assignment fusions (contended) | 260 | 286.140 | 42113 | 0.70x | 6.449–17.033 |
| + bounded LEB (final, first run) | 48 | 278.132 | 70224 | 1.16x | 4.685–9.935 |
| + assignment fusions (repeat) | 260 | 230.669 | 70244 | 1.16x | 4.881–9.927 |
| + bounded LEB (final, repeat) | 24 | 220.283 | 72576 | 1.20x | 5.052–9.911 |

The first fusion run overlapped the eight-job poison regression and was
heavily contended (its last presence step took 17.033 s). It is retained as
observed evidence, not attributed to a dispatch regression. The fusion repeat
is consistent with the round-snapshot result, not evidence of a large fusion
speedup. Both final runs measure **70.2–72.6 thousand fuel/s**, with load times
**24–48 s** (6.10–12.21x faster than base). Execution improves only 1.16–1.20x
on these later-event aggregates. The final repeat starts in 220.283 s;
startup latency also remains far outside a 1.25-s budget.

A second hosted series uses `nice -n 10` for every variant, unlike the first
series's mixed default/nice launches. It retains CPU and wall time separately:

| Variant | Load s | Start s | Later fuel/s | Child CPU / wall s |
|---|---:|---:|---:|---:|
| Base | 48.717 | 24.794 | 695531 | 50.432 / 75.654 |
| #72 | 47.973 | 38.324 | 468960 | 52.400 / 89.322 |
| Stack round snapshot | 28.131 | 20.889 | 705328 | 48.713 / 51.088 |
| + hosted buffer | 28.216 | 10.673 | 1491692 | 38.654 / 39.899 |
| + assignment fusions | 77.029 | 10.438 | 1227838 | 64.508 / 88.737 |
| + bounded LEB | 1.257 | 10.864 | 1422100 | 12.320 / 13.198 |

The two final native observations agree at 1.41–1.42 million later fuel/s;
the two base observations agree at 0.696–0.705 million. Load wall times vary
more. The full native process CPU falls from 48.8–50.4 s to 12.3–12.7 s;
this includes load, initialization and all five events. Do not interpret the
shared-pod fluctuations in #72 or fusion wall times as isolated causal gains.

## Rebuilding the protocol runtime

The fixed-module tables deliberately isolate interpreter performance. A
second module also applies #72 to the Amae runtime compiled **inside** the
protocol. It is 623710 bytes, SHA256
`e2a109bb370f1d5c1d8b74d9145491f6955efc4d1ca83204002057e388bab9b1`.
The protocol interface checker passed. `heap-full-inputs.json` records its
source tree; `wasm_speed.py kernel MODULE --os OS_COPY --image IMAGE` selects
this module without overwriting the fixed baseline module or peer images.

On the fixed hosted event trace, the four later events fall from 1402191 to
1324189 fuel, a 5.56% reduction. Startup falls from 15788462 to 15748880 fuel,
only 0.25%. This is reduced guest work, separate from interpreter throughput.

| Interpreter / protocol runtime | Hosted load s | Hosted start s | Later fuel/s |
|---|---:|---:|---:|
| #72 / #72 | 27.291 | 22.017 | 811390 |
| Final / #72 | 1.229 | 10.060 | 1506472 |

Here “Final / #72” uses this branch's final interpreter image, with #72 only
inside protocol.wasm; it does not claim that #72 is merged into this branch.
The final runtime also produces a third protocol module: 623472 bytes,
SHA256 `4056eafa5e9626001d41641e258aef88ce4ace15a7959151874b0e3d0ece09c9`.
Its interface check passed. On hosted, Final / Final loads in 1.382 s,
starts in 10.637 s and delivers 1393868 later fuel/s. Its later-event work is
1324175 fuel, 5.56% below the original module; startup is 15739504 fuel.
TCG results for rebuilt protocol modules:

| Interpreter / protocol runtime | Load s | Start s | Later fuel/s | Later step range s |
|---|---:|---:|---:|---:|
| #72 / #72 | 256 | 241.875 | 62442 | 6.211–11.367 |
| Final / #72 | 22 | 218.033 | 74657 | 4.311–9.338 |
| Final / Final | 23 | 233.964 | 71539 | 4.627–9.897 |

Rebuilding both components with the final runtime therefore still leaves
ordinary steps at 4.627–9.897 s. Guest-runtime changes do not close the gap
to the 1.25-s step budget. All these observations retain shared-pod timing
noise; no tenfold end-to-end execution improvement is claimed.

## Achievable rate and the OS budget

The final code still schedules about 6.7 Amae statements per measured wasm
fuel, constructs hundreds of millions of generic expression values, and
looks up durable variables repeatedly. Resolving branches and decoding LEB
was already done before execution; moving decoding out of the loop cannot
supply another execution speedup. The new load optimization fixes a separate
argument-copy problem. #72 closes only a small part of the measured gap.

The measured execution scale is approximately 70–73 thousand fuel/s in this
TCG setup, not the roughly 600 thousand needed for a tenfold improvement over
the base. As an engineering estimate, aggressive dispatch/runtime tuning
within the current per-statement, generic-value design might reach roughly
100–150 thousand fuel/s: 70–73 thousand fuel/s at roughly 6.7 statements
per fuel corresponds to about half a million scheduled statements/s. Cutting
the dispatch tree down toward 3–4 statements per fuel at a similar statement
cost suggests that range; stack access, arithmetic, calls and expression
values remain, and statement costs are not uniform. This is **not a measured result or a proven upper bound**.
It needs a new benchmark before being used as an OS budget assumption.

A credible route to an order of magnitude would require a different hot
execution path: for example, execute a straight predecoded segment in a
compact C primitive without generic Value construction and Amae scheduling
for every comparison and stack operation. That path would need the same
trap, fuel, validation and snapshot contract and a new correctness campaign;
it is not implemented here. Simply batching ordinary Amae rounds would alter
observable scheduling/fading semantics and is not an acceptable shortcut.

The 1.25-s per-step budget is not met. Even the smallest measured ordinary
steps take several seconds; the start event alone consumes about 15.8 million
fuel and is reported separately. No tenfold execution improvement is claimed.

## Correctness

The final interpreter passed `nice make -j4 test-wasm-interp`: 264 checks,
35 OS modules, 168 rejected modules, 4782 .wast checks passed / 6 skipped,
210 golden runs, and 24 snapshot chains with 668 crossings between Amae,
wasm3 and WAMR. No existing golden recordings were changed.
Additional completed commands in the pod (`nice make -j4 TARGET`):

| Target | Result |
|---|---|
| bootstrap | passed, 74 s |
| ddc | passed, 36 s |
| test (glibc) | 148 passed, 0 failed |
| numcheck | 10000000 random + 14185 boundary doubles + 21 parsing cases passed |
| test-bare | 129 passed, 0 failed; 19 excluded; 210 golden boots; 24 compile errors; 5 exit codes |
| test-wasm | 1196 checks, 0 failed; each engine 4856 .wast checks / 4 skipped; 420 golden runs; 105 alternating chains / 5840 snapshots; 210 replays; 24 compile errors; 210 -O0 runs |
| test-poison | 83/83 sites reached, 127 programs, 441 compared runs, 0 failures; mutation fixture caught |
| test-letters | first 47/48; flood/wasm3 then passed 3/3 separate retries; full retry 48/48 |
| test-machine | every scenario passed |
| test-kernel | join passed; kernel layer 17 passed, 0 failed |

`python3 tests/kernel/wasm-gen/run.py --seed SEED --count 120 --jobs 2`
passed for seeds 1, 42 and 2026 (360 generated modules). The first letters
failure said `ana is absent`; it is retained in the results, not suppressed
or fixed by increasing a timeout. Contention is a likely cause, not proven.
The first full Python discovery ran 372 tests in 695.634 s, with 4 skipped
and two errors in the known `test_amae.Parting` flake:
`test_a_pod_that_comes_back_under_its_own_name` and
`test_waits_for_the_replacement` timed out in `life.wait(timeout=10)`.
An isolated `python3 -m unittest test_amae.Parting -v` retry passed 7/7.
The isolated musl golden run (`cd build/k5/musl && nice make -j4 CC=musl-gcc test`)
passed 148/148 in 82 s. The second full discovery ran 372 tests in 535.762 s, again with 4 skipped
and one timeout in `Parting.test_a_pod_that_comes_back_under_its_own_name`.
No clean full-suite run was obtained; this known flake is an explicit
remaining validation exception. All other discovered tests passed. Orphaned
children from both timed-out runs were killed by their completed process
groups; unrelated pod work was not touched.

## Commits and integration limits

The implementation is committed on `perf/wasm-dispatch`; nothing was pushed.
The OS checkout and #72 worktree remain read-only. Preparation changes only
isolated pod copies. In particular the old OS build needs current bonds and
platform hooks, the legacy presence/space adapter correction, and
`--patience=0` for compiling the larger generated kernel. These adaptations
are reproducible in wasm_speed_prepare.py, not edits to the OS checkout.

Not achieved: tenfold interpreter execution or the 1.25-s step budget.
Not obtained: a clean full Python discovery run, due solely to the documented
Parting timeouts; isolated Parting and all other regression targets passed.
The proposed C segment execution path and the estimated 100–150k rate are
not implemented or measured. No claim is made that local tuning has proved
an absolute performance ceiling.
