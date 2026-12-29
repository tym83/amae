# Profile of one protocol step of the relations kernel

The task: one step of the relations kernel of self-modifying-os (the
protocol module of milestone 1B, `build/protocol.wasm`, 602,407 bytes, run
by `lib/wasm.amae` inside the kernel) must fit the 1.25 s budget of
docs/design/kernel.md 8.2, which `tests/m0b.py` checks as "every amae_step
within 1.25 s", the largest later step included. The OS protocol stays as
it is; only the Amae toolchain changes.

All runs below are in the workshop pod amae-build-2 (8 CPUs, shared with
another agent, load average 11 to 13 during the TCG runs).

## How it was measured

- Hosted: `tests/kernel/wasm_speed.py hosted build/protocol.wasm --steps 5`
  (the same module and events as m0b, on Linux), under callgrind for
  instruction counts.
- Kernel: the OS's m1b machine under QEMU 8.2.2 TCG, with the relations
  image built from this tree (`tools/build-relations.sh` in a copy of the OS
  tree whose `tools/amae.lock` points at this tree). A TCG plugin counted
  executed guest instructions per translation block and per vCPU; the
  counts were mapped to symbols with the image's link map. `perf` is not
  available in the pod.

## Where the time went at cd68d33

Hosted, callgrind, five events: 125.55 G instructions, about 7,300 per wasm
instruction (fuel) and about 1,000 per Amae statement. Each wasm
instruction costs about 6.7 statements of `wasm_run` (the dispatch tree of
`if byte (ps shr 20) of code < N`, the work, `ps = ...`, `return to next`),
and every statement is one round of the scheduler.

| function | share |
|---|---|
| amae_world_event (the round, inlined) | 16.3% |
| t_var | 12.5% |
| t_load | 8.6% |
| t_bin | 8.0% |
| t_mach | 6.4% |
| S31 (the unit of wasm_run) | 6.3% |
| step_over | 5.4% |
| hand_over_world, amae_main, machine_events (hosted loop) | 11.8% |
| t_int, t_jz, t_store, scars_now, keep | 7.3% |

In the kernel under TCG, processor 1 of the relations partition (the
interpreter) showed the same picture: amae_world_event 22%, t_var 10.1%,
t_load 8%, t_bin 7%, amae_memcpy 7% (a byte loop), t_mach 5.5%, S64 5.3%,
step_over 5.2%, and the echo soul's `wait 1 seconds` (S9, t_sleep,
kl_monotonic_ns, clock_now) about 10%. Processor 0 spins in t_receive at
100%, but the host is not saturated by it. A step costs about 7,000 guest
instructions per fuel natively and in the kernel alike, and TCG runs about
500 to 700 M guest instructions a second, so the lever is the instruction
count. An experiment that read the PM timer less often (TSC-gated) changed
nothing measurable (timer step 4.70 s) and was dropped.

## What changed and what it gave

| | cd68d33 | after |
|---|---|---|
| hosted, callgrind, five events | 125.55 G | 65.73 G (after the fast paths) |
| hosted, later timer step | 0.216 s | 0.106 s |
| hosted, start event | 10.7 s | 5.4 s |
| TCG, load of the module | 23 s | 14 s |
| TCG, start event (15.75 M fuel) | 229 s | 84 s |
| TCG, timer step (324,000 fuel) | 4.4 to 4.5 s | 1.53 to 1.63 s |
| TCG, step of 1,056,000 fuel | 14.9 s | 5.5 s |
| TCG, step of 1,608,000 fuel | not reached | 8.6 s |

The m0b speed check on the final head (`tests/m0b.py`, 40 minutes, the OS
tree at b31423e with its Amae pin pointed at this branch, pod load average
about 12) gave 1225 later steps, median 323,307 fuel in 1.670 s, the
largest 4,781,444 fuel in 24.27 s, 199,562 wasm instructions a second
through the host (cd68d33: about 72,000), and still failed: every later
step took more than 1.25 s, the smallest (321,289 fuel) 1.62 s.

1. Fast paths in compiled code (runtime/fast.h, compiler.amae): an
   expression made only of variables, numbers, checked arithmetic,
   comparisons, machine words and loads from own bytes gets an inline F
   function that gives up at the first value it does not handle; jumps,
   lets of numbers and stores into bytes are inlined as well.
2. Keeping the image under the 4 MiB disk slot of the OS (cold G
   functions, no fast path for a lone number or variable, cold wrappers
   for the slow cases of jump, let and store), and the slot address
   multiplied at run time so that the OS invariant checker finds no store
   at offset 0x300 or 0x310.
3. Cheaper rounds: step_over returns at once when nothing is left to free,
   attempt looks the instruction up once, eight-byte memcpy and memset,
   and the scars check inline.

## What is left: the round itself

After these changes processor 1 spends, per round (one Amae statement of
either soul), about 555 guest instructions:

| part | instructions per round |
|---|---|
| the round and the step of a soul (amae_world_event, inlined one_round and attempt) | about 267 |
| the work of wasm_run (S64 and its E functions) | about 130 |
| the echo soul's `wait 1 seconds` (S9, t_sleep, clock_now, kl_monotonic_ns, pf_wall_seconds) | about 100 |
| scars_now, pf_step, amae_memcpy and the rest | about 60 |

Even the smallest later step (about 320,000 fuel) needs about 256,000 fuel
a second to fit 1.25 s, and the largest step of the 40 minutes (4.78 M
fuel) about 3.8 M a second, 19 times the rate of this branch. At TCG's
725 M guest instructions a second that is about 190 guest instructions per
wasm instruction, and with 6.7 statements per wasm instruction about 28 per
round, while the work of wasm_run alone takes about 130 per round (about
870 per wasm instruction). Even if the round and the echo soul cost
nothing, the largest step would stay about 4.6 times over the budget. The rest of
the gap cannot be closed by speeding up the runtime alone; it needs fewer
statements per wasm instruction (see QUESTIONS.md).
