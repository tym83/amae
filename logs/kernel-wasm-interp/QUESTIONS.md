# Step 3 of the kernel design: where the design and the tree disagreed

The contract is `docs/design/kernel.md`, step 3 of section 14:
`lib/wasm.amae` on hosted, the `shared/wasm` set, `wasm-differential`,
snapshot moves with wasm3 and WAMR and `bench-wasm`. Each question records
what the design says, what the tree showed, the options, and the one taken,
marked [chosen]. None of them blocked the step.

## Q1 — f64 square root without libm

Section 6.8 lists the operations that come from C (`kl_fp_*`); `f64.sqrt` is
not among them, and an Amae decimal has no square root.

- Add `kl_fp_sqrt` to the kernel layer: changes the design's closed symbol
  list of 6.2, which `test_kernel_layer.py` will check literally.
- [chosen] `wasm_f64_sqrt` in Amae, the bit-by-bit integer square root of the
  53-bit significand (55 result bits, with a sticky remainder), rounded half
  to even. It is exact by construction and checked by `wasm-differential`,
  which draws `f64.sqrt` in every batch. It costs about 300 steps, and the
  instruction is rare in protocol modules.

## Q2 — The signatures of `kl_fp_*` and where `fp.c` lives now

6.2 names the functions and their purpose, not their types, and puts the
kernel layer in `runtime/kernel/`, which step 4 creates with the platform.

- [chosen] `runtime/kernel/fp.c` now, holding only the `kl_fp_*` functions and
  their `amae_c_kl_fp_*` aliases; it is freestanding (no libc, no libm), so
  step 4 links it unchanged into the kernel image. Values cross the bridge as
  bit patterns in whole numbers (an f32 in the low 32 bits), so NaN payloads
  survive. The truncations take a bytes argument as their last parameter and
  write a flag into it (0 exact, 1 NaN, 2 out of range), from which the
  interpreter raises the trap; bytes come last because of the reserved-word
  scan of step 2 (kernel-c Q15). On hosted the host program links `fp.o` with
  `bin/tc --link`.

## Q3 — The stack limit of the C hosts' command line

`amae-wasm --stack-size N` mirrors wasm3, where N is the byte size of the
engine stack. The interpreter's stacks are fixed by the design: 1,024 call
frames and 256 KiB of value-stack slots (`wasm_engine_stack_bytes`).

- [chosen] The wrapper accepts `--stack-size` and keeps the fixed 262,144
  bytes; a different N prints a note. Every call checks the callee's whole
  frame (locals plus its deepest operand stack) against the remaining slots,
  so exhaustion is a trap `call stack exhausted` at the call, never a fault.

## Q4 — How a hosted Amae program reads a module and writes a snapshot

The reference hosts read files named on the command line; an Amae program
has neither argv nor file input for bytes.

- [chosen] `tests/wasm/host-amae/amae-wasm` (Python) keeps the C hosts'
  command line, grants the module, the start event's strings, waiting
  letters and the two snapshot slots as regions through `AMAE_REGIONS`,
  passes numbers in `AMAE_WASM_*` variables, and turns the program's lines
  (`o`, `e`, `l`, `t`, `s`, `f`, `x`) back into output, files and the exit
  code. Everything of spec sections 6 and 7 (event encoding, import
  semantics, debt, snapshot layout and checksum) is Amae, in `lib/wasm.amae`;
  the wrapper only moves bytes. The slot "snapout" has the 2 MiB of a
  context slot, as in the kernel.

## Q5 — The broker and journal modes of the C hosts

The C hosts also join a broker of several instances (`--machine`, `--slot`)
and record or replay journals (`--journal-out`, `--journal-in`). The design
asks the interpreter for the shared set, the differential, snapshot moves and
the benchmark.

- [chosen] `amae-wasm` implements the single-instance program mode with every
  option of spec section 6 (letters, presence, letter-full refusals, timers,
  continue, answers -38 without a lineage store, steps and letters out,
  snapshots in and out) and refuses the broker and journal options as
  unknown. The relations kernel reaches the broker's role through the rings of
  step 4, not through a socket.

## Q6 — The snapshot's `source` for the Amae engine

`so_snapshot.source` is the kernel that wrote it: the C hosts write 0 (time
kernel, wasm3) or 1 (graph kernel, WAMR) and name the other as target.

- [chosen] 2 (`SO_KERNEL_TABLE`, the relations kernel) with target 0. A wasm3
  or WAMR host accepts it, since restore checks the magic, sizes, phase,
  checksum and module identity, not the source.

## Q7 — A compiler limit met on the way: names fade in long statements

`perform wasm_code with` fifteen arguments compiled into a call of
`wasm_cod`: the compiler (`compiler.amae`, which runs as an Amae program)
keeps the ritual's name in a variable that fades while the argument list is
parsed. Rituals of more than about a dozen arguments therefore cannot be
performed.

- Fix the compiler: touches the bootstrap seed and the byte-identical
  hosted output this step must keep.
- [chosen] `wasm_code` takes its section facts as one list. The limit is
  recorded here for the compiler's owners.

## Q8 — Opcode counts for the coverage of `wasm-differential`

The design asks that each run execute every MVP opcode ten times, counted in
the interpreter under test.

- Count every instruction at run time: a statement per instruction, which
  doubles the cost of the hot loop in every run.
- [chosen] `wasm_load` with counting set keeps, for each straight run of
  instructions, the opcodes it holds, and emits a counting instruction before
  the run's last (control) instruction; `wasm_counts` multiplies. `unreachable`
  ends a straight run like a branch, so it is counted when it traps. A run
  cut short by a trap in its middle is not counted, so the counts are a lower
  bound.

## Q9 — `unreachable` ten times when at most a fifth of the modules trap

`unreachable` runs only in a module that then traps, at most once.

- [chosen] Every sixth generated module ends with a trap, and every other
  one of those with `unreachable`: a batch of 120 modules (the default) has
  20 trapping modules, a sixth, and runs `unreachable` ten times.

## Q10 — Modules of the spec `.wast` files that use later proposals

`tests/wasm/spec/bulk.wast` and `call.wast` contain modules with
reference-typed element segments and multi-value types, which wasm3 and
WAMR accept and the interpreter refuses at load by design.

- [chosen] For lib/wasm.amae such a module counts as skipped when the
  loader's refusal names a proposal (`... which is not accepted`); every
  other module of the five files must load and answer as the C hosts do.

## Q11 — A shared/wasm module where no single change alters the answer

The mutation check of wasm-differential changes one constant of every
module of the OS set and expects a different answer. `call-runaway` traps on
call depth whatever its constants are, and `unreachable` has no constant
and no argument at all.

- [chosen] For every module the check tries each integer and float constant,
  then each memory offset, then each argument, one change at a time, and
  takes the first change that alters wasm3's outcome; lib/wasm.amae must give
  that changed outcome. A module where no change alters wasm3's outcome is
  reported and skipped; fewer than 15 checked modules fail the gate. With
  the OS pin of tests/limits.json, 17 modules are checked and 2 skipped.

## Q12 — The programs of the snapshot moves

The design asks for snapshot moves between lib/wasm.amae and wasm3/WAMR in
both directions; it names no programs.

- [chosen] Six golden programs that cross engines many times between
  calls: `classics-producer-consumer` (letters between souls),
  `classics-sleep-sort` (timers), `classics-ping-pong`, `classics-factorial`,
  `bytes` (memory growth) and `classics-philosophers` (five souls sharing
  forks). `examples-hello` was dropped: it ends in its first call, so no
  snapshot ever crosses an engine. Each runs four ways (Amae
  first or second, with wasm3 and with WAMR), a snapshot after every call
  and the engines taking turns, and must give the recording. The OS set's
  own snapshot case moves Amae to wasm3 and to WAMR and back as well.

## Q13 — What bench-wasm measures on hosted

Section 8 asks for numbers on QEMU TCG and on hardware; step 3 asks for
bench-wasm on hosted, and no shell module exists yet.

- [chosen] On hosted, bench-wasm measures: instructions per second over
  every returning case of the OS set (the fuel the interpreter charged, one
  unit per instruction plus bulk sizes, divided by the time of `wasm_run`);
  the fuel of one pass as the instructions of 80 ms at that rate, leaving a
  fifth of the 100 ms for slower runs; the median `amae_step` of a compiled
  Amae shell (tests/kernel/bench/shell.amae) answering fifteen lines sent as
  letters, as the latency of one shell event; and `gs_match` for 64 modules
  and four processors of sixteen slices (tests/kernel/bench/gs-match.amae),
  the difference between five passes and none. gs_match is the relations
  kernel's own code, compiled natively, not a module the interpreter runs,
  so this program is compiled by bin/tc and timed as a process (the best of
  three runs); its number is `kernel_hosted_gs_match_64_ms`. Run through the
  interpreter, one pass took over an hour, which measures nothing the kernel
  does. `--record` writes them into
  tests/limits.json under `wasm_interp_*`; the TCG and hardware numbers
  belong to the bare-metal steps, which run the same programs.

## Q14 — The cost of an instance passed by value

Bytes in Amae are copied wherever they go, and an instance is a list whose
first items are the linear memory and the value stack. Every ritual that
takes the instance (`wasm_run`, `wasm_status`, `wasm_fuel`, `wasm_result`)
copies them in and out. With the 29 pages of a compiled Amae program this is
about 6 ms per call on hosted, whatever the call runs; with the one page of
the OS set's modules it is negligible.

- Keep the memory in a region, which is shared rather than copied: it needs
  a region per instance, which hosted grants only from a file at start, and
  `memory.grow` would have to stay inside a region sized to the limit.
- [chosen] Keep the design's bytes, and have bench-wasm report both the
  latency of a shell event on hosted and the instructions it runs
  (`wasm_interp_shell_event_fuel`), so the kernel steps can carry the
  latency to TCG and hardware from their own instruction rate. Moving the
  memory into a region is left to the kernel step that runs modules from
  the partition table's regions.
