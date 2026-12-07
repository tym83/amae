---
title: Write an operating-system kernel in Amae
status: draft
tier: 2
authors: [tym83]
reviewers:
  buyer: agent-proof:buyer
  maintainer: agent-proof:maintainer
  sre: agent-proof:sre
  security: agent-proof:security
  red-team: agent-proof:red-team
  newcomer: agent-proof:newcomer
review-closes: 2026-12-10
---

# Write an operating-system kernel in Amae

## 1. Summary

The self-modifying operating system (`tym83/self-modifying-os`) runs three
kernels on one machine, each written in a different language, which keep each
other alive and rewrite each other. Two of them exist: the time kernel in C and
the graph kernel in Lisp. The third, the relations kernel, is to be written in
Amae, and it must run the operating system's protocol modules with a
WebAssembly interpreter that is itself written in Amae. Today Amae can compile
a program for bare x86-64 without libc (PR 1 of `freestanding.md`) and as a
WebAssembly module (PR 2), but a program cannot read a byte of memory it did
not allocate, cannot compute a CRC, cannot answer an interrupt and cannot run
on two processors at once. This design adds the smallest set of language and
runtime capabilities that lets the relations kernel be an Amae program: byte
buffers and machine words, memory regions granted by the partition table, a
declared bridge to C for the few instructions a language should not own,
interrupts as events, one world per processor, state that does not fade, and an
entry point that receives the kernel's boot record. Everything the kernel
decides (rings, heartbeats, the relief of a silent neighbour, the interpreter)
stays in Amae.

## 2. Glossary

- **Relations kernel**: kernel 2 of the operating system, the one written in
  Amae. Its duties are fixed by `shared/spec.md` of the operating system,
  section 5 ("Joining kernel"), and by sections 2–4 and 6–8 it refers to.
- **Partition**: the processors, memory and devices one kernel owns, described
  by a record in the partition table (`shared/spec.md` section 1).
- **Handoff code**: the one accepted piece of machine code that starts and
  stops processors and kernels (section 4 of the spec). Only it may send
  INIT/SIPI, write the APIC interrupt command register or change the APIC base.
- **Ring**: a one-directional letter queue between two kernels in shared memory,
  with CRC32C, sequence numbers and epochs (spec section 2).
- **Heartbeat**: a counter word each kernel increments every second in its own
  status page, plus a heartbeat letter to each neighbour (spec section 3).
- **Relief**: what a kernel does when a neighbour has been silent on both paths
  for five seconds and the third kernel confirms it: it restarts the neighbour
  through the handoff code (spec sections 3–4).
- **Module**: a WebAssembly module compiled from Amae (PR 2 of
  `freestanding.md`) that carries the protocol; it receives events (spec
  section 6) and can be snapshotted and moved (spec section 7).
- **Kernel layer**: the C and assembly files under `runtime/kernel/` that this
  design adds; it holds only what the language cannot or should not express.
- **Bytes**: a new kind of Amae value, a fixed-length buffer of bytes.
- **Region**: a bytes value that is a view onto physical memory the partition
  table grants this kernel, with read or write rights from the table.
- **Machine word**: a whole number treated as a 64-bit pattern by the new bit
  and wrapping operations, without Amae's overflow check.
- **Fading**: Amae's rule that a variable not read for 50 steps loses detail
  (reference, "Memory"). Kernel state must not fade; relationships may.

## 3. Context and problem

PR 1 made the runtime independent of libc and booted every golden program on a
Multiboot test kernel; PR 2 makes the same program a WebAssembly module with an
event interface. Neither gives a program access to the machine. A read-only
pass over the operating system and over Amae (inventory in
`logs/kernel-caps/INVENTORY.md`, every claim with file and line) found twenty
duties of the relations kernel and ten gaps in Amae. The decisive ones:

- Amae has five kinds of values (whole, decimal, text, list, map). A
  WebAssembly page held as a list of whole numbers takes 3 MiB instead of
  64 KiB, so the interpreter's memory, the rings and the partition table cannot
  be lists.
- Whole numbers are checked 64-bit integers: overflow is an error, `/` rounds
  towards minus infinity, there are no bit operations. CRC32C, FNV-1a and every
  WebAssembly integer instruction need wrapping arithmetic and bits.
- Unread variables fade every 50 steps; a partition table or a ring sequence
  number that fades breaks the protocol.
- One world per program, with a global heap, scratch arena and console lock;
  the spec gives each kernel two processors.
- No interrupt reaches a soul; `now` is wall seconds rounded to milliseconds.
- The bare entry expects a Multiboot information pointer, links at 1 MiB and
  initialises all four COM ports; the spec's joining kernel is an ELF64 at
  `0x30100000` entered in long mode with the boot record in `rdi`, the
  processor slot in `rsi`, the APIC ID in `rdx`, and owns COM3 only.

Until these exist, the third partition is held by a second instance of the
graph kernel ("graph-b"), which the operating system added for its milestone
1A so that rounds have three kernels. The relations kernel replaces graph-b
when it passes the same acceptance.

## 4. Goals and non-goals

Goals, each checked by the test plan (section 12):

1. An Amae program can be linked as the relations kernel's ELF, is entered by
   the handoff code per spec section 5, and passes `tools/check-inv2.sh` of the
   operating system.
2. The kernel joins a running system: it reads its partition record, loads its
   own GDT, IDT and page tables with the table's write rights, initialises its
   status page, opens its rings and sends BOOT to both neighbours.
3. Rings follow spec section 2 exactly, in Amae: CRC32C, sequences, epochs,
   corruption detection, reset, reports, retained full sends and the space
   signal; the operating system's ring tests pass against it from both peers.
4. The heartbeat counter advances every second from the APIC timer interrupt
   and a heartbeat letter leaves every second, even while a module runs; a
   neighbour silent on both paths for five seconds is relieved after the third
   kernel's confirmation.
5. A WebAssembly interpreter written in Amae (`lib/wasm.amae`) passes all 35
   modules of the operating system's `shared/wasm/` inside the kernel, runs
   Amae modules through the event interface of spec section 6, and moves
   snapshots to and from wasm3 and WAMR per spec section 7.
6. The relations kernel can take every role the time and graph kernels take
   after the operating system's milestone 1A: it serves the module imports
   `lineage_read`, `lineage_write`, `slot_stop` and `slot_start` for real
   (lineage on disk, atomic write of a decision, boot slots, in the formats
   of `shared/spec.md` on the operating system's branch `feat/m1a`, which
   are the source), and it can be the target, the author and the witness of
   a round, the relief of a silent neighbour, and the leader when the role
   matching assigns it (goal 11).
7. Kernel state (partition table copy, ring counters, lineage, module memory,
   interpreter stacks) never fades; a test runs N turns without events and
   compares that state byte for byte.
8. Two processors run two worlds without shared mutable language structures;
   they talk by copied letters.
9. Everything above is reachable from Amae source; the kernel layer in C stays
   under 1,500 lines, and section 6.2 lists every function it may export.
10. Hosted, bare and wasm programs that do not use the new features behave
   byte for byte as before; the seed learns every new construct first, and
   `make ddc` stays green.
11. The relations kernel's image is reproducible: two builds of the same
    source in different directories give byte-identical `relations.elf`, so a
    witness in a round can compare hashes (deterministic compiler and seed
    output, `SOURCE_DATE_EPOCH`, path mapping with `-ffile-prefix-map`, no
    build timestamps).
12. The kernel realises the operating system's paradigm (6.10): allocation by
    stable matching with consent, scheduling by trust, wounds instead of kill,
    mediation of disputes, parting through `part_reconcile`.

Non-goals:

- A general systems-programming dialect: no raw pointers, no pointer
  arithmetic, no unchecked casts. Memory is reached through regions only.
- Device drivers beyond COM3 and the local APIC timer; the spec gives the
  relations kernel no other device.
- A fast WebAssembly engine. The interpreter must meet the time budget of
  section 8, not compete with wasm3.
- Changes to the spec's formats. Where the kernels and the spec disagreed, the
  operating system decided (section 17).
- Making the time or graph kernel reusable as a library; their code is read for
  reference only.

## 5. User stories

1. As the operating system's author, I write the relations kernel in Amae, so
   the three-language design holds and the kernels can rewrite each other.
2. As a kernel in a round, I see the relations kernel beat, answer letters and
   relieve a silent neighbour exactly as the C and Lisp kernels do.
3. As an Amae programmer on hosted Linux, I can use bytes, machine words and
   `use c function` in ordinary programs and test them without QEMU.
4. As the person reading a failure, I get the line, the region and the offset
   of an out-of-bounds access, not a triple fault.
5. As the maintainer of Amae, I can see every place the language touches the
   machine in one directory and one list.

## 6. Proposal

### 6.1 What the programmer writes

A minimal kernel, with all new constructs marked:

```
use c function apic_eoi                                      # new: a declared C function
use c function crc32c_step whole, whole gives whole

soul kernel is
    let table = region "partition table"                    # new: a view granted by the table
    let mine = region "status page"
    let beat = 0
    when interrupt "timer"                                   # new: interrupts are events
        beat = beat +% 1                                     # new: wrapping addition
        release u64 beat at 8 in mine                        # new: ordered store
        perform apic_eoi
    let b = bytes 32                                          # new: a byte buffer
    put u32 0xC0FFEE at 0 in b                                # new: little-endian store
    say "crc " + (crc32c_step of (u32 0 of b), 0)
end
```

The constructs, in the style of the reference:

| Construct | Meaning |
|---|---|
| `bytes n` | a new buffer of `n` zero bytes; `length of b` is `n` |
| `byte i of b`, `u16 i of b`, `u32 i of b`, `u64 i of b` | the unsigned little-endian value at offset `i` (from 0); `u64` returns the 64-bit pattern as a whole number |
| `s16`, `s32` (`i of b`) | the same, sign-extended |
| `put u32 x at i in b` (and `byte`, `u16`, `u64`) | stores the low bits of `x` |
| `acquire u32 i of r`, `release u32 x at i in r` (and `u64`) | ordered loads and stores for shared memory; on aligned offsets only |
| `copy n from a at i to b at j`, `fill b at i with x for n` | bulk moves, overlap allowed |
| `region "NAME"` | a bytes view of a memory area granted to this kernel (6.4); an error where none is granted |
| `a +% b`, `a -% b`, `a *% b` | addition, subtraction and multiplication modulo 2⁶⁴ |
| `a band b`, `a bor b`, `a bxor b`, `bnot a` | bit operations on 64-bit patterns |
| `a shl n`, `a shr n`, `a sar n`, `a rotl n`, `a rotr n` | shifts and rotations; `n` is taken modulo 64 |
| `low 32 of x`, `signed 32 of x` (also 8 and 16) | the low bits, zero- or sign-extended |
| `a udiv b`, `a urem b`, `a ult b`, `a ule b` | unsigned division, remainder and comparisons of 64-bit patterns; division by zero is an error |
| `clz of x`, `ctz of x`, `popcount of x` | bit counts of a 64-bit pattern |
| `bits of d`, `decimal of bits w` | a decimal's IEEE-754 bit pattern and back |
| `use c function NAME [types] [gives type]` | declares a function of the kernel layer or of a linked C object (6.3) |
| `when interrupt "NAME"` | a handler run when the named interrupt arrived (6.5) |
| `durable x = e` | a variable that never fades (6.6) |
| `on entry` | the soul that runs first and receives the boot record (6.7) |
| `cpu` | the processor slot this world runs on, 0 or 1 |

Machine operations take whole numbers and never fail on overflow: a 64-bit
pattern above 2⁶³ − 1 is the negative whole number with the same bits, as
in two's complement. The existing `+ - * /` keep their checked meaning, so no
program changes behaviour. The new words are contextual, not reserved, except
`bytes`, `durable` and `interrupt`, which join the reserved list; the golden
programs use none of them (checked by the build).

Bytes values do not fade, are copied when assigned like lists, and are passed
to rituals by reference like lists. A region is a bytes value whose storage is
not on the heap; copying a region copies its bytes into a fresh buffer.

### 6.2 The kernel layer

`runtime/kernel/` is the only new C and assembly. It provides, and the design
lists here everything it may export:

| Function | Purpose |
|---|---|
| `_start` (asm) | entry per spec section 5: saves `rdi`, `rsi`, `rdx`, switches to the processor's stack, calls `kernel_main` |
| `kernel_main(boot, slot, apic)` | validates the boot record, builds region descriptors from the partition record, starts the world of this processor |
| `kl_load_gdt`, `kl_load_idt`, `kl_load_cr3` | descriptor and page-table loads |
| `kl_build_tables(record)` | builds the page tables from the partition table's rights (6.4) |
| ISR stubs (asm) | save registers and FP state, increment the interrupt's counter, push a fixed-size entry into the processor's interrupt mailbox, send EOI for the timer, `iretq` |
| `kl_apic_timer(hz)`, `kl_apic_eoi()` | the local APIC timer and end-of-interrupt (not the ICR) |
| `kl_monotonic_ns()` | time from the calibrated APIC timer and TSC |
| `kl_com3_write`, `kl_com3_read` | the one serial port the partition owns |
| `kl_handoff(entry, args...)` | the eight typed SysV calls into the handoff code |
| `kl_crc32c(crc, region, off, len)` | optional SSE4.2 acceleration; the Amae version in `lib/kernel/crc.amae` is the reference and both run in tests |
| `kl_fp_f32_round`, `kl_fp_f32_add`, `kl_fp_f32_sub`, `kl_fp_f32_mul`, `kl_fp_f32_div`, `kl_fp_f32_sqrt` | f32 arithmetic with single rounding, which Amae decimals (double) cannot give |
| `kl_fp_nearest`, `kl_fp_min`, `kl_fp_max` | round-half-even to integral, and `min`/`max` with signed zeros and NaN propagation per WebAssembly |
| `kl_fp_trunc_i32`, `kl_fp_trunc_u32`, `kl_fp_trunc_i64`, `kl_fp_trunc_u64` | truncation to integers with an out-of-range flag for the trap |

It does not contain ring logic, the heartbeat schedule, silence detection,
relief, the interpreter, or any decision. `tests/test_kernel_layer.py` counts
its lines (limit 1,500) and compares its exported symbols with this table.

The image is checked by `tools/check-inv2.sh` of the operating system on the
final linked ELF in the pod: no INIT/SIPI, no ICR access, no `wrmsr` other than
to `IA32_EFER`, no VMX/SVM/GETSEC. The bare test kernel of PR 1 writes
`IA32_APIC_BASE` in `runtime/bare/time.c`; the kernel layer does not, and the
check enforces it.

### 6.3 `use c function`

```
use c function NAME
use c function NAME T1, T2, ... gives T
```

`T` is `whole`, `decimal` or `bytes`. A `whole` becomes `int64_t`, a `decimal`
`double`, and `bytes` a pair `(uint8_t *, size_t)` valid only for the duration
of the call; the C side may not keep the pointer. The compiler emits a
prototype `int64_t amae_c_NAME(...)` and a wrapper that checks the arity and
kinds and fails with the line on a mismatch. `perform NAME` calls a function
without a result; `NAME of a, b` calls one with a result. On hosted and bare a
program with `use c function` links an object passed with `--link file.o`; on
wasm the declaration is rejected (a module may import only the seven `amae`
functions). Names are checked against `[a-z_][a-z0-9_]*`. The seed learns the
declaration before the compiler uses it.

The bridge exists for the kernel layer; an Amae program cannot reach an
arbitrary symbol, because the linker rejects an undefined `amae_c_*` symbol and
the kernel image links only `runtime/kernel/`.

### 6.4 Regions

At entry `kernel_main` reads the partition record and builds a fixed table of
region descriptors: name, physical base, length, rights (read, write) and kind
(ordinary memory or MMIO). The names are fixed by the spec: `"partition
table"`, `"status page"` (own, writable), `"status page N"` (neighbours,
read-only), `"ring S to D header"`, `"ring S to D data"`, `"ring S to D
consumer"`, `"context"` (own snapshot slots), `"image store"` (read-only),
`"heap"`, and `"apic"` (MMIO, with the ICR offsets 0x300 and 0x310 masked out:
an access there is an error before it reaches the hardware). Page tables map
exactly these regions with exactly these rights, so a write the language would
refuse also faults in hardware.

`region "NAME"` returns the view; every access checks the offset and length
against the descriptor and the right, and fails with the line, region name and
offset. MMIO regions allow only aligned 32-bit accesses. On hosted, regions
come from a file given by `AMAE_REGIONS` (name, size, rights, backing file),
so ring and table code runs in ordinary tests; on wasm `region` is rejected.

### 6.5 Interrupts as events

The ISR stubs do not run Amae. Each processor has a mailbox of 256 fixed
entries (vector, count, time) and one counter per vector. The round loop of PR
2 already waits for events; on the kernel it drains the mailbox between soul
steps and wakes the souls waiting in `when interrupt "NAME"`. Names: `"timer"`
(APIC timer, 10 Hz per spec), `"letter"` (VEC_LETTER from a neighbour),
`"space"` (space notice), `"com3"`. A mailbox overflow is counted and reported
as an event with the lost count; the counters themselves never lose ticks.

The heartbeat word does not wait for Amae: the timer ISR increments it in the
status page every tenth tick, as the time and graph kernels do. The heartbeat
letter is sent by Amae from the `"timer"` handler. The round budget of the
kernel world (6.8) keeps every pass between two mailbox drains under 100 ms,
so the letter leaves on time even while a module runs.

### 6.6 State that does not fade

`durable x = e` declares a variable that fading never touches. Bytes values,
regions and the interpreter's stacks never fade regardless of the variable
that holds them. Relationships, trust and ordinary variables fade as before;
the kernel's decisions read durable state and signed lineage, and may consult
fading impressions only as advice. A test runs the kernel for 10,000 turns
without events and compares the partition-table copy, ring counters, lineage
and module memory byte for byte with their state before.

### 6.7 Entry and one world per processor

`on entry` marks the soul that runs first; it sees `region "boot record"`, a
read-only view of the boot record, and `cpu`. The global state of the runtime
(the heap, the scratch arena, the doomed list, temporaries, the console lock,
time) moves into a per-processor context reached from the world, so each
processor runs its own world with its own heap from the `"heap"` region split
in two. Worlds share nothing mutable. Letters between the two worlds of the
kernel use a private single-producer ring with the same framing as spec
section 2; only processor 0 owns the external rings, and processor 1 sends
through it. The release word of spec section 5 (`D3` in the inventory) is a
durable word in the image, zero at load, released by processor 0 after setup
and acquired by processor 1 before it starts its world.

### 6.8 The interpreter

`lib/wasm.amae` is a WebAssembly 1.0 interpreter with bulk memory and mutable
globals, written in Amae with bytes and machine words:

- the loader validates sections, types, control and limits per the MVP
  specification and rejects every post-MVP feature the operating system's
  rejection modules test, at load, never by a trap;
- code is predecoded into a bytes buffer with resolved branch targets;
- the value stack, call frames and linear memory are bytes buffers with fixed
  limits (1,024 frames, 64 KiB of operands, memory limit from the start
  event); exhaustion is a trap;
- f64 `add`, `sub`, `mul`, `div` and `sqrt` use Amae decimals, which are IEEE
  doubles, so the relations kernel does not compute them with the same
  compiler as the time kernel; only the operations of 6.2 named `kl_fp_*`
  come from C, and `test_kernel_layer.py` checks that exact list; integer
  instructions use machine words;
- the host side implements spec sections 6 and 7: events, imports, snapshots
  in the kernel's context slots, transfer to and from wasm3 and WAMR;
- execution is metered by instruction fuel; when fuel runs out the interpreter
  returns to the round loop with its Wasm stack in bytes buffers and resumes
  on the next turn. Snapshots are taken only between `amae_step` calls, as
  the spec requires.

### 6.9 Building the kernel

```
bin/tc kernel/relations.amae --platform=kernel -o relations.o
make kernel PROG=kernel/relations.amae      # build/kernel/relations.elf, ELF64 at 0x30100000
make test-kernel                             # QEMU with the operating system's other two kernels
```

`--platform=kernel` is bare with the kernel layer instead of the Multiboot
test kernel. `make test-kernel` checks out the operating system at the commit
pinned in `tests/limits.json`, builds the time and graph kernels there, and
boots all three.

### 6.10 How the relations kernel is built

The capabilities above serve one purpose: a kernel in which everything it
does is a relationship. The operating system's design (`docs/design.ru.md`
6.0) fixes the paradigm; this section states how the kernel realises it with
the bonds library (`lib/bonds.amae`) and which tests show it in the main loop
rather than in a comment. The kernel itself lives in `tym83/self-modifying-os`
(step 5 of the rollout); Amae provides the language, the library and this
contract.

**Souls.** Every module instance, every device and every processor is a soul.
A processor soul (`cpu 0`, `cpu 1`) offers time slices; a device soul (the
COM3 port, the APIC timer, each ring endpoint) offers its service; a module
soul wants time, memory pages and the devices its imports use. The kernel's
own duties are souls too: `heart` (the heartbeat), `courier` (the rings),
`watcher` (silence and relief), `keeper` (lineage and boot slots) and
`mediator`. They live in the world of processor 0, except a processor's own
soul and the module souls placed on processor 1.

**One turn.**

1. Events: the round loop drains the interrupt mailbox and the rings and hands
   each event to the soul it concerns (a letter to the module that is its
   recipient, a timer tick to `heart`, a space notice to `courier`).
2. Matching: modules propose to processor time slices and to memory pages;
   processors and the page pool rank modules by `trust_relate` from their
   history (steps finished within budget, letters answered, wounds healed).
   `gs_match` produces a stable matching, and an allocation happens only with
   the consent of both sides: a module that does not accept a slice is not
   forced, and a processor that has withdrawn consent from a module does not
   run it. The matching is recomputed each turn from the bonds, so the
   scheduler has no separate priority table.
3. Steps: each matched module gets `amae_step` calls on its processor until
   its fuel for the turn is spent or it waits. The heartbeat letter and ring
   service run between calls, never after a whole turn.
4. Consequences: a step that finished within its budget warms trust; a step
   that ran out of fuel without returning, or trapped, is a wound to the
   processor soul that hosted it, recorded by `trust_relate` with a wounding observation and a scar.
   Trust fades per turn (`trust_forgive` heals small wounds over time), so an
   old failure stops counting once the module behaves.

**A hung module** is not killed. It is wounded each turn it does not return;
its trust falls, it loses the matching to better-behaved modules and gets
fewer slices, and when no processor will consent to it any more it stops
running without a signal. If its neighbours waited on it, they see absence
through `presence` events as the spec requires. Its memory stays allocated while a page soul still holds the bond. A faded
bond does not free the pages by itself: module memory is durable, and the
pages return to the pool only by an explicit decision of `part_reconcile`,
taken after a snapshot of the module has been written to the kernel's context
slot, so that the module can be restored on another kernel.

**Disputes** over a device or a write into a shared region (two modules want
COM3, two souls want the same context slot) go to `mediator`, which runs
`mediate_observe` and records the outcome with `mediate_record`, so
the next dispute between the same parties starts from history.

**Parting** is the kernel leaving for rebuilding in a round: `part_reconcile`
takes the leaving souls and the resources they hold (`{id, accepting,
departing}` and `{id, kind, can_move, holder, ready}`, as agreed with the
operating system) and decides what moves to the accepting kernel and what is
released, before the handoff code stops the partition.

**What fades.** Allocations, trust, matching and disputes live in
relationships and fade when nothing renews them, which is how the kernel
forgets idle state. The machine part does not fade: the partition-table copy,
ring counters and epochs, lineage, module memory and the interpreter's stacks
are `durable` or bytes (6.6). The kernel never decides from a faded value
alone: allocation decisions re-read the durable owner table, and a bond that
faded below the threshold means "released", not "unknown".

**Tests that show the paradigm** (in `make test-kernel`, on the real kernel):

| Behaviour | Test | Pass |
|---|---|---|
| allocation is a stable matching | three modules with known histories, one processor's slices | the slices go to the `gs_match` result; the kernel's log shows no blocking pair; changing one trust value changes the allocation |
| consent | a module that refuses slices; a processor that withdrew consent | neither is forced; the slice goes to the next stable partner |
| a hang is a wound | a module looping with fuel exhausted every turn | it receives a wound each turn, its trust falls, its share of slices falls to zero within N turns, no kill; its partner gets `presence` absent |
| forgiveness | the same module starts returning | its trust recovers over turns and it is matched again |
| mediation | two modules write the same shared slot | `mediator` decides, the loser waits, the bond is recorded and used in the next dispute |
| parting | the kernel is rebuilt in a round | `part_reconcile` output is what the handoff and the accepting kernel apply; nothing held is lost |
| fading | 10,000 idle turns | relationships fade, durable state is byte-identical, no allocation decision used a faded value |

## 7. Alternatives considered

1. **Write the relations kernel's machinery in C and only its policy in
   Amae.** Rejected: rings, the interpreter and relief are the kernel; the
   operating system's design requires the third language to carry them, and a
   C core would make the kernel a C kernel with an Amae script.
2. **Raw pointers and casts in Amae.** Rejected: every bug would be a triple
   fault, and the spec's write rights would be enforced only by page tables.
   Regions give the same reach with checked bounds and a readable error.
3. **Typed machine integers (`u32`, `i64` as kinds).** Rejected for now: a
   new numeric tower touches every operator and the seed; explicit machine
   operations on whole numbers are enough for CRC, FNV and the interpreter
   and leave existing semantics alone.
4. **Reuse wasm3 through `use c function`.** Rejected: the operating system
   requires the third engine to be written in Amae, and a C engine would
   quietly replace it.

## 8. Quality attributes

1. **Liveness under load.** With a module looping on maximal fuel, the
   heartbeat counter advances every second and a heartbeat letter leaves
   within 1.1 s of the previous one, over 600 s on QEMU TCG. Test: `kernel
   heartbeat-under-load`.
2. **Interpreter throughput.** On QEMU TCG the interpreter executes at least
   20,000 Wasm instructions per second of the `shared/wasm` mix; on hardware
   (KVM in the pod) at least 500,000. The start event's round budget for the
   relations kernel is chosen from this measurement so that one `amae_step`
   takes at most 1.25 s (a quarter of the 5 s absence period). The
   operating system's shell needs a reply within 16 ms per event from the
   leader; `bench-wasm` measures the latency of one shell event through the
   interpreter on TCG and on hardware. If it fits, the relations kernel may be
   matched to the leader role; if not, it does not take that role, and the
   role matching of the operating system decides, not a separate rule. Test:
   `bench-wasm`, recorded in `tests/limits.json`.
3. **No fading of kernel state.** Byte-identical comparison after 10,000 idle
   turns. Test: `kernel durable-state`.
4. **Bounded native code.** Kernel layer ≤ 1,500 lines and exactly the symbols
   of 6.2. Test: `test_kernel_layer.py`.
5. **Unchanged programs.** All golden programs byte-identical on hosted, bare
   and wasm. Test: the existing golden jobs.

## 9. Compatibility and upgrade

New reserved words `bytes`, `durable`, `interrupt` would break a program that
uses them as names; none of the golden programs, examples, `compiler.amae` or
the Amaenetes operators do (checked by a test over the tree). Other new words
are contextual. Hosted programs gain bytes, machine words, `use c function`
and regions from a file; wasm modules gain bytes and machine words but reject
`use c function`, `region` and `when interrupt`. The seed learns every
construct before `compiler.amae` uses it; `make bootstrap` and `make ddc` run
in every PR. Downgrade: a program that uses none of the new constructs
compiles with the previous compiler.

## 10. Security

The operating system is an experiment, and a generation written to subvert its
neighbours stays outside the threat model (as in `freestanding.md` section
10). What this design does guard: an Amae program cannot write memory the
partition table does not grant it (regions plus page tables), cannot reach the
APIC ICR or start processors (masked offsets plus `check-inv2.sh`), and cannot
call C beyond the kernel layer (link-time check). These protect against
mistakes, which are the real risk.

## 11. Operational readiness

The kernel logs to COM3 in the format of the other kernels' logs. Signals: the
heartbeat counter, the mailbox overflow count, ring reset and loss counters in
the status page, interpreter traps and fuel exhaustion counts. On a fault the
IDT handler writes the vector, `rip`, the faulting address and the current
soul and line to COM3 and stops the processor; the neighbours see silence and
relieve it, which is the operating system's own recovery path. Rollback: the
third partition goes back to graph-b, which remains buildable.

## 12. Test plan

| Behaviour | Level | Test | Pass |
|---|---|---|---|
| bytes, machine words (story 3) | hosted | golden programs `bytes`, `machine-words`, `crc32c` (vectors from RFC 3720), `fnv1a` | identical on hosted, bare, wasm |
| bounds and rights (story 4) | hosted | regions from `AMAE_REGIONS`; out-of-bounds read, write to a read-only region, ICR offset | error with line, region and offset, exit 1 |
| `use c function` | hosted + bare | a linked object with each signature; arity and kind mismatch; undefined symbol | calls work; mismatch is a compile or link error |
| seed and DDC | build | `make bootstrap`, `make ddc` | green |
| entry and tables (goal 1, 2) | kernel | `test-kernel join`: three kernels in QEMU, QMP snapshot of the relations kernel's page tables | rights equal the partition table; BOOT received by both neighbours |
| invariant 2 | kernel | `tools/check-inv2.sh` on the final ELF | passes; a fixture with `wrmsr` to `IA32_APIC_BASE` fails |
| ICR masked at run time | kernel | an Amae program computes offset 0x300 and 0x310 and writes through `region "apic"` | an error with line, region and offset before any access; QEMU's APIC trace shows no ICR write; the static checker alone would not see this address |
| reproducible image (goal 11) | build | build `relations.elf` twice in two directories with different paths | byte-identical SHA-256 |
| roles of milestone 1 (goal 6) | kernel | the operating system's round tests with the relations kernel as target, author, witness, relief and leader; lineage and slot imports served for real | same results as for time and graph |
| paradigm (goal 12) | kernel | the tests of 6.10 | as listed there |
| rings (goal 3) | kernel | the operating system's ring tests with the relations kernel as sender and receiver, including corruption, reset and full ring | identical counters to time↔graph |
| heartbeat and relief (goal 4) | kernel | `heartbeat-under-load`; stop the graph kernel; stop the relations kernel | letters every second; relief after 5 s with third confirmation; neighbours relieve the relations kernel |
| interpreter (goal 5) | hosted + kernel | all 35 `shared/wasm` modules in hosted Amae and in the kernel; every golden Amae module through the event interface; snapshot moves Amae↔wasm3 and Amae↔WAMR | expected results; rejections at load |
| fading (goal 6) | kernel | `durable-state` | byte-identical |
| two worlds (goal 7) | kernel | letters between the two processors, 10⁶ round trips; ThreadSanitizer build on hosted with two worlds in two threads | no lost letter, no race report |
| kernel layer (goal 8) | build | `test_kernel_layer.py` | ≤ 1,500 lines, exact symbols |
| unchanged programs (goal 9) | all | golden jobs | byte-identical |
| throughput | kernel | `bench-wasm` on TCG and KVM | numbers of section 8 |

## 13. Risks

1. **The interpreter is too slow on TCG.** Mitigation: predecoding, fuel
   batches, measured budget; the round budget is chosen from the measurement,
   and KVM in the pod is the reference for hardware.
2. **Per-processor context misses a global.** Mitigation: the ThreadSanitizer
   test with two worlds, and a build check that `runtime/core` has no mutable
   file-scope variable.
3. **The seed grows too much.** Mitigation: the seed learns the constructs as
   runtime calls; generated code stays a single runtime call per case, as now.
4. **Spec changes during implementation.** Mitigation: `make test-kernel`
   pins the operating system's commit; the two sessions agree on changes in
   `shared/spec.md` before code.
5. **IEEE edge cases in the interpreter.** Mitigation: the kernel layer's
   `kl_fp_*` follow the spec bit for bit; `f64-bits` and `nan` modules plus
   the official float tests run on hosted.

## 14. Rollout plan

1. `feat/kernel-words`: bytes, machine words, `durable` (seed first), hosted
   tests, golden programs; bare and wasm support them.
2. `feat/kernel-c`: `use c function`, regions on hosted from `AMAE_REGIONS`.
3. `feat/kernel-wasm-interp`: `lib/wasm.amae` on hosted, all `shared/wasm`
   modules, snapshot moves with wasm3 and WAMR, `bench-wasm` on hosted.
4. `feat/kernel-platform`: the kernel layer, `--platform=kernel`, entry, two
   worlds, interrupts as events, `make test-kernel` join.
5. `feat/relations-kernel` in `tym83/self-modifying-os`, whose main content
   is the paradigm of 6.10: souls for processors, devices and modules,
   allocation by stable matching with consent, scheduling by trust, wounds
   instead of kill, mediation and parting, on top of rings, heartbeat,
   relief, the roles of milestone 1 and the interpreter. The relations kernel
   replaces graph-b in the rounds.

Each PR merges after green CI; reverting one removes its features only.

## 15. Decisions

### ADR-K1: Machinery in Amae, instructions in C

The kernel layer holds only what needs a specific instruction or an interrupt
context; every decision and every protocol is Amae. Confirmation:
`test_kernel_layer.py` (lines and symbols).

### ADR-K2: Regions instead of pointers

Confirmation: bounds and rights tests on hosted; page-table snapshot in
`test-kernel join`.

### ADR-K3: Machine operations on whole numbers, not new numeric kinds

Confirmation: golden programs `machine-words`, `crc32c`, `fnv1a`; the
interpreter passing `shared/wasm`.

## 16. Open questions

None blocking. The operating system's decisions on the partition-table CRC
coverage, snapshot slots for all three partitions and the corruption-report
fallback are recorded in section 17 and will be normative in its
`shared/spec.md` (branch `feat/m1a`).

## 17. Review log

- 2026-12-07, agreement with the operating system's session: the event and
  snapshot layout of spec sections 6–7 (commit 8aaca94) is the single source
  for PR 2 and for the interpreter's host side. Of nine mismatches between the
  spec and the two kernels found by the inventory, the operating system made
  three contract decisions: the partition-table CRC covers exactly the
  generated structure (1,056 bytes now), every partition has context and
  snapshot slots and the transfer target is chosen by kernel ID, and the
  corruption report falls back to the reverse ring whenever the third kernel
  is not RUNNING. It fixes the other six in its milestone 1A with regression
  tests, and runs a second graph kernel in the third partition until the
  relations kernel arrives.
- 2026-12-07, review by the operating system's session: accepted 6.2–6.5,
  6.7–6.9 and this log. Six changes made: the paradigm of the kernel (new
  6.10, goal 12, rollout step 5); the roles of milestone 1 with lineage and
  slots served for real (goal 6); a reproducible image (goal 11); a run-time
  ICR test, because the static checker cannot see a computed address; f64
  arithmetic from Amae decimals and an exact `kl_fp_*` list; the 16 ms shell
  budget deciding through role matching whether the kernel may lead.
