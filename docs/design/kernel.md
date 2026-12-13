---
title: Write an operating-system kernel in Amae
status: accepted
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
WebAssembly interpreter that is itself written in Amae. Amae can compile a
program for bare x86-64 without libc (PR 1 of `freestanding.md`), and PR 2 of
the same design, in progress, makes it a WebAssembly module with an event
loop, which this design builds on. Even then a program cannot read a byte of memory it did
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
4. The heartbeat word advances every second and a heartbeat letter leaves
   every second while the kernel's world is alive, also while a module runs
   and while the kernel relieves a neighbour; both stop when the world is
   wedged or processor 0 has stopped, so that the neighbours relieve the
   kernel (6.5); a neighbour silent on both paths for five seconds is
   relieved after the third kernel's confirmation.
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
   interpreter stacks) never fades, while a soul that keeps stepping (6.6).
8. Two processors run two worlds without shared mutable language structures;
   they talk by copied letters.
9. Everything above is reachable from Amae source; the kernel layer in C and
   assembly stays under 1,500 lines and 48 KiB of text, and section 6.2 lists
   every symbol it may export.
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
- Device drivers beyond what the partition grants: COM3, the local APIC
  timer through the handoff code, the PM timer, and the disk that holds the
  lineage and boot slots in the operating system's milestone 1A: a separate
  virtio-blk device (virtio 1.0, modern PCI transport) with a raw layout in
  `shared/spec.md`, no file system. The driver is written in Amae
  (`lib/kernel/virtio-blk.amae`): PCI configuration through the granted port
  range, the device's capability structures and queues through granted
  regions, buffers in the identity-mapped heap region. Which kernel owns the
  disk is decided by the operating system in its spec; the driver works in
  either case.
- A fast WebAssembly engine. The interpreter must meet the time budget of
  section 8, not compete with wasm3.
- Changes to the spec's formats made by this design. Where the kernels and the
  spec disagreed, the operating system decided (section 17), and the
  formats this design needs from its milestone 1A (snapshot slots for every
  partition, lineage storage) arrive in its spec before the rollout steps
  that use them (section 14).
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
learn "lib/kernel/layout.amae"                          # offsets generated from shared/gen

soul heart is
    let mine = region "status page"                     # new: binds a view granted by the table
    durable sent = 0                                    # new: never fades
    when interrupt "timer"                              # new: interrupts are events
        let ticks = interrupts "timer"                  # new: the exact vector counter
        if ticks / TICK_HZ > sent
            sent = ticks / TICK_HZ
            let beat = acquire u64 STATUS_BEAT of mine  # new: ordered load
            let hb = bytes HEARTBEAT_SIZE               # new: a byte buffer
            put u64 beat at HEARTBEAT_BEAT in hb        # new: little-endian store
            send courier hb
end
```

The timer interrupt's handler in C advances the beat word itself and
acknowledges the interrupt; Amae reads the word and sends the letter. Layout
constants are never written as literals: `lib/kernel/layout.amae` is generated
from the operating system's `shared/gen/` and a test fails on numeric offsets
into a region elsewhere in `lib/kernel/`.

The constructs, in the style of the reference:

| Construct | Meaning |
|---|---|
| `bytes n` | a new buffer of `n` zero bytes; `length of b` is `n` |
| `byte i of b`, `u16 i of b`, `u32 i of b`, `u64 i of b` | the unsigned little-endian value at offset `i` (from 0); `u64` returns the 64-bit pattern as a whole number |
| `s16`, `s32` (`i of b`) | the same, sign-extended |
| `put u32 x at i in b` (and `byte`, `u16`, `u64`) | stores the low bits of `x`; the existing `put e into x` is told apart by the word after the width: `put u32 into x` appends the variable `u32` |
| `acquire u32 i of r`, `release u32 x at i in r` (and `u64`) | ordered loads and stores for shared memory; on aligned offsets only |
| `copy n from a at i to b at j`, `fill b at i with x for n` | bulk moves, overlap allowed; counted against the pass budget by size (6.5) |
| `region "NAME"` | a bytes view of a memory area granted to this kernel (6.4); an error where none is granted |
| `port "NAME"`, `in u8 of p`, `out u8 x to p` (and `u16`, `u32`) | port I/O on a port range granted to the partition (COM3, the PM timer, the storage controller); an error on any other port |
| `a +% b`, `a -% b`, `a *% b` | addition, subtraction and multiplication modulo 2⁶⁴ |
| `a band b`, `a bor b`, `a bxor b`, `bnot a` | bit operations on 64-bit patterns |
| `a shl n`, `a shr n`, `a sar n`, `a rotl n`, `a rotr n` | shifts and rotations; `n` is taken modulo 64 |
| `low 32 of x`, `signed 32 of x` (also 8 and 16) | the low bits, zero- or sign-extended |
| `a udiv b`, `a urem b`, `a ult b`, `a ule b` | unsigned division, remainder and comparisons of 64-bit patterns; division by zero is an error |
| `clz of x`, `ctz of x`, `popcount of x` | bit counts of a 64-bit pattern |
| `bits of d`, `decimal of bits w` | a decimal's IEEE-754 bit pattern and back |
| `use c function NAME [types] [gives type]` | declares a function of the kernel layer or of a linked C object (6.3) |
| `when interrupt "NAME"` | a handler run when the named interrupt arrived (6.5) |
| `interrupts "NAME"` | the exact count of that interrupt on this processor, which never loses a tick even when mailbox entries are lost |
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
to rituals by reference like lists. A region is different: it is a view, and
assigning it or passing it binds the same memory, never a copy, so a store
through any name of a region reaches the shared page. `copy` is the only way
to take a region's bytes into a buffer. A hosted test with `AMAE_REGIONS`
binds a region, stores through a second name and checks that the backing
file changed.

### 6.2 The kernel layer

`runtime/kernel/` is the only new C and assembly. It provides, and the design
lists here everything it may export:

| Function | Purpose |
|---|---|
| `_start` (asm) | entry per spec section 5: saves `rdi`, `rsi`, `rdx`; loads the kernel's own static GDT and an early IDT whose handlers print the vector and `rip` to COM3 and halt the processor; switches to the processor's stack, which has an unmapped guard page beneath it and separate IST stacks for #DF and NMI; calls `kernel_main` |
| `kernel_main(boot, slot, apic)` | checks the boot record's version and bounds, builds the region and port descriptors from the partition record and starts the world of this processor; it decides nothing else |
| `kl_load_idt`, `kl_load_cr3`, `kl_invlpg` | the IDT of the running kernel and the page tables that Amae built (6.4) |
| ISR stubs (asm) | save registers and FP state, increment the vector's counter, push a fixed-size entry into the processor's mailbox, advance the beat word under the rule of 6.5, send EOI through the handoff code for every vector, `iretq` |
| `kl_ho_lapic_enable`, `kl_ho_lapic_id`, `kl_ho_lapic_eoi`, `kl_ho_lapic_timer`, `kl_ho_lapic_timer_count`, `kl_ho_send_ipi`, `kl_ho_stop_cpus`, `kl_ho_start_partition` | typed wrappers of the handoff entries of spec section 4, one per entry; every APIC operation, the VEC_LETTER wake-up after a published letter included, goes through them |
| `kl_monotonic_ns()` | time from the PM timer the partition is granted, as the time kernel does it |
| `kl_port_in8/16/32`, `kl_port_out8/16/32` | port I/O, called only by the runtime after checking the port against the granted ranges |
| `kl_fault_report` | writes vector, `rip`, faulting address, current soul and line to COM3 |
| `kl_fp_f32_round`, `kl_fp_f32_add`, `kl_fp_f32_sub`, `kl_fp_f32_mul`, `kl_fp_f32_div`, `kl_fp_f32_sqrt` | f32 arithmetic with single rounding, which Amae decimals (double) cannot give |
| `kl_fp_nearest`, `kl_fp_min`, `kl_fp_max` | round-half-even to integral, and `min`/`max` with signed zeros and NaN propagation per WebAssembly |
| `kl_fp_trunc_i32`, `kl_fp_trunc_u32`, `kl_fp_trunc_i64`, `kl_fp_trunc_u64` | truncation to integers with an out-of-range flag for the trap |

The platform functions of `runtime/platform.h` (`pf_alloc`, `pf_write`,
`pf_timer_set` and the others) have kernel versions in `runtime/kernel/pf.c`
over these functions and the per-processor context; they are part of the
counted layer. The compiler maps a `use c function NAME` to the symbol
`amae_c_NAME`; the kernel layer defines `amae_c_` aliases only for the
functions in this table that Amae calls directly: the `kl_fp_*` list and
`kl_ho_stop_cpus`, `kl_ho_start_partition`. The latter accept `bytes` and
return `whole`: the adapters check the request size before calling the typed
handoff wrapper. Amae builds the spec's `so_handoff_req` from the partition
table, chooses the target and image, and decides whether relief is allowed.
No port or other APIC wrapper is exposed.
`python3 tests/kernel/handoff.py` runs a standby relief test in QEMU: the
time kernel halts, and the Amae standby stops and restarts its processors. See the C functions section of the
reference for the calling convention.

It does not contain ring logic, CRC, the heartbeat letter, silence detection,
relief, page-table policy, the interpreter, or any decision.
`tests/test_kernel_layer.py` compares `nm --defined-only` of the linked
objects with the literal list in `tests/kernel/symbols.txt` (the names of this
table, the `pf_*` set and the `amae_c_*` aliases, written out in full),
limits the layer to 1,500 lines of at most 100 characters, counting every
header its objects include, and to 48 KiB as the sum of `sh_size` of the
executable sections of its objects (`readelf -S`), rejects `.incbin` and data
directives in executable sections, checks that `build/kernel/relations.elf`
contains no object from `runtime/bare/`, and fails if the CRC32C polynomial
`0x82F63B78` or a CRC table appears in any C object, `runtime/core`
included.

The image embeds the accepted `.handoff` blob and is checked by
`tools/check-inv2.sh` of the operating system on the final linked ELF in the
pod: no INIT/SIPI, no ICR access, no `wrmsr` other than to `IA32_EFER`, no
VMX/SVM/GETSEC. That checker is syntactic: it sees immediate addresses, not
an address computed at run time, and reads its `wrmsr` window linearly. The
design therefore does not rely on it alone. No region maps the local APIC at
all, so Amae has no path to the ICR; the kernel layer touches the APIC only
through the handoff wrappers, and `test_kernel_layer.py` fails on any
reference to `0xfee00000`–`0xfee00fff` or to MSR numbers outside `.handoff`.
Negative fixtures run the checker on a jump into `wrmsr` after loading
`IA32_APIC_BASE`, a register-indirect ICR store, `xchg`, `or`, `add` and a
16-bit `mov` at offset 0x300 from a register, and machine code in a
non-executable section; they must fail. `test_kernel_layer.py` also
disassembles the layer and `runtime/core` with `objdump` and fails on any
`wrmsr`, `rdmsr` or call through a handoff entry outside the `kl_ho_*`
wrappers and the `IA32_EFER` write in `_start`, and where the checker cannot see a
case, the fixture is recorded as a request to the operating system rather
than a passing test. To catch false positives early (a C structure with a
field at offset 0x300), the checker runs on the bare image of PR 1 in CI from
rollout step 1 on.

### 6.3 `use c function`

```
use c function NAME
use c function NAME T1, T2, ... gives T
```

`T` is `whole`, `decimal` or `bytes`. A `whole` becomes `int64_t`, a `decimal`
`double`, and a `bytes` argument a pair `(uint8_t *, size_t)` valid only for
the duration of the call; the C side may not keep the pointer, and `bytes`
cannot be a result. The compiler emits a prototype
`R amae_c_NAME(...)`, where `R` is `void`, `int64_t` or `double`, and a wrapper that checks the arity and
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
`"heap"`, `"storage"` where milestone 1A grants a memory-mapped controller,
and `"boot record"`. Port ranges get descriptors the same way. There is no
region for the local APIC.

The virtio-blk disk reads and writes memory by itself, and there is no IOMMU
to stop it. Its descriptors therefore get physical addresses only from
`dma address of b`, which accepts a bytes buffer in the heap region and
fails for anything else, and the driver writes descriptors only through that
expression; a test points a descriptor at a page outside the partition and
expects the error before the device is notified. A driver that bypassed this
would be a generation written to subvert its neighbours, which section 10
leaves outside the threat model.

The page tables are built in Amae (`lib/kernel/paging.amae`): it reads the
partition table, computes the entries for exactly these regions with exactly
these rights and sets no-execute on every region except the image's text. It
writes them into `region "page tables"`, a range of the partition that
belongs to no other region and is writable only before the first load.
`kl_load_cr3` then checks every entry before loading: each leaf frame must
lie in a granted region with at most that region's rights, the APIC page and
every page outside the partition's grants must be absent, and the table pages
themselves must be mapped read-only. A table that fails the check is refused,
reported on COM3, and the processor stops. After the load `region "page
tables"` is read-only to Amae, so a later write faults. A write the language
would refuse therefore also faults in hardware, at page granularity.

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

**Liveness.** `soul heart is heart` names the duty explicitly; any soul name
may use `is heart` (optionally followed by `on cpu N`). The names `heart`
and legacy `heartbeat` also imply the duty. It survives ritual calls.
Only processor 0's timer interrupt advances the beat word, every
tenth tick, as in the time kernel, and only if the `heart` soul has sent a
heartbeat letter within the last ten ticks: when `heart`'s send step runs and
the letter either leaves or is retained because the ring is full, the
runtime stamps the tick into a word only the send path writes, and the
interrupt handler reads it. A full ring therefore does not make a live
kernel silent, which is the rule the operating system adopted for its own
kernels. A mailbox drain does not count. So a wedged
world, a blocked `heart` or a `courier` that no longer delivers stops both
paths within one second, and the neighbours relieve the kernel. `heart` also
expects a private heartbeat letter from processor 1 every second; when one is
missing for two seconds, `heart` stops sending, so a wedged processor 1 is
relieved the same way. When processor 0 stops, its timer stops with it and
processor 1 does not touch the beat word. A `WEDGE` line on COM3 records the
first missed second.

**Budgets.** A pass is the work between two drains. Every pass is bounded by
fuel: the interpreter charges one unit per instruction and the size of
`memory.copy`, `memory.fill` and `memory.grow` per page; the runtime charges
`copy` and `fill` by size and splits them into pieces between drains. The
fuel per pass is measured by `bench-wasm` so that a pass takes at most 100 ms
on the slowest target and is recorded in `tests/limits.json`. A module's
`amae_step` may last longer than a pass (up to the 1.25 s of section 8); it
is resumed across passes, and heartbeat letters and ring service run between
them, so the 1.1 s letter interval holds.

**Relief without silence.** `START_PARTITION` may block for 10 s. Relief runs
on processor 1: processor 0 asks it by a private letter, keeps serving the
rings and the heartbeat, and receives the result as a letter. While processor
1 is inside the handoff call its world is paused, which is allowed because it
owns no external ring.

**Interrupt acknowledgement.** The interrupt handler sends EOI for every
vector through the handoff code before returning, so an unhandled letter
vector never blocks the timer; Amae never sends EOI.

The kernel's own duty souls (`heart`, `courier`, `watcher`, `keeper`,
`mediator`) are outside the matching of 6.10 and always run in every pass; a
starved duty is impossible by construction.

### 6.6 State that does not fade

`durable x = e` declares a variable that fading never touches. Bytes values,
regions and the interpreter's stacks never fade regardless of the variable
that holds them. Relationships, trust and ordinary variables fade as before;
the kernel's decisions read durable state and signed lineage, and may consult
fading impressions only as advice. Fading counts a soul's own steps, so the
test keeps souls stepping: the golden pair `durable-vs-let` has one soul take
10,000 steps, assigning a `let` and a `durable` variable at steps 1, 5,000
and 9,999 with values without trailing zeros, and read both at the end; the
`let` copy must have faded and the `durable` copy must equal the last
assignment. On the kernel, `durable-state` runs 10,000 passes with the duty
souls stepping, compares durable whole numbers with independent counts
(`sent` in `heart` with the timer vector counter divided by ten, the release
word with the processor 1 start record) and ring counters with the counts the
peer kernels report, and compares the partition-table copy, lineage and the
memory of a module that did not run byte for byte.

### 6.7 Entry and one world per processor

`on entry` marks the soul that runs first; it sees `region "boot record"`, a
read-only view of the boot record, and `cpu`. The global state of the runtime
(the heap, the scratch arena, the doomed list, temporaries, the console lock,
time) moves into a per-processor context reached from the world, so each
processor runs its own world with its own heap from the `"heap"` region split
in two. Worlds share nothing mutable; a build check runs `nm` on the
objects of `runtime/core` and fails on any writable data or bss symbol,
function-scope statics included. Out of memory in a kernel world is a fault:
it is reported and the processor stops, which the neighbours see as silence. Letters between the two worlds of the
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
- code is predecoded once into fixed 16-byte records with decoded immediates
  and resolved branch targets. The loader fuses adjacent local/constant,
  addition and load operations; a following `local.set` can write the result
  directly to its local without a temporary operand-stack slot. Fusion never
  crosses a segment or branch boundary. Validation, maximum stack height,
  opcode counts and fuel still describe the original wasm instructions.
  Single-byte LEB128 values are read in place; other decoder calls copy at
  most five or ten bytes, rather than the entire owned module buffer;
- the value stack, call frames and linear memory are bytes buffers with fixed
  limits (1,024 frames, 256 KiB of operands, memory limit from the start
  event); exhaustion is a trap;
- f64 `add`, `sub`, `mul`, `div` and `sqrt` use Amae decimals, which are IEEE
  doubles, so the relations kernel does not compute them with the same
  compiler as the time kernel; only the operations of 6.2 named `kl_fp_*`
  come from C, and `test_kernel_layer.py` checks that exact list; integer
  instructions use machine words;
- the host side implements spec sections 6 and 7: events, imports, snapshots
  in the kernel's context slots, transfer to and from wasm3 and WAMR;
- execution is metered by fuel as described in 6.5; when fuel runs out the
  interpreter returns to the round loop with its Wasm stack in bytes buffers
  and resumes in the next pass. Snapshots are taken only between `amae_step`
  calls, as the spec requires;
- conformance is not only the fixed set of `shared/wasm`, whose answers are
  public: `wasm-differential` (`tests/kernel/wasm-gen/`, a gate file)
  generates modules at CI time from a random seed drawn by the workflow and
  printed in the log (MVP plus bulk memory, with traps), runs them in
  `lib/wasm.amae`, wasm3 and WAMR, and requires identical results. Each run
  must execute every MVP opcode at least ten times, and at most a fifth of
  the modules may trap. A batch of the same generated modules runs in the
  kernel under QEMU as well and is compared with wasm3. A copy of each
  `shared/wasm` module with one constant changed must give a different
  answer, so a table of known answers fails.

### 6.9 Building the kernel

```
bin/tc kernel/relations.amae --platform=kernel -o relations.o
make kernel PROG=kernel/relations.amae      # build/kernel/relations.elf, ELF64 at 0x30100000
make test-kernel                             # QEMU with the operating system's other two kernels
```

`--platform=kernel` is bare with the kernel layer instead of the Multiboot
test kernel. `make test-kernel` checks out the operating system at the commit
pinned in `tests/limits.json`, builds the time and graph kernels there, and
boots all three. The pin judges the kernel, so CI refuses a pin that is not
reachable from the operating system's `master` or is not a descendant of the
previous pin (a downgrade needs the owner's `pin-downgrade` label), and when a pull request
changes the pin, CI posts the diff of `shared/wasm/`, `tools/` and `tests/`
between the old and the new commit on the pull request, so the owner sees a
weaker judge before approving the gate change. `make test-kernel` also fails
at once if the pinned partition table has no context region for the
relations kernel's partition.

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

**What the kernel says.** Every decision leaves a COM3 line in the format of
the other kernels: `HB kernel=relations beat= hears=`, `MATCH turn= module=
cpu= slice=`, `WOUND module= by= trust=`, `TRAP module= code=`, `MEDIATE
parties= outcome=`, `PART leaving= moved= released=`, `MAILBOX lost=`,
`WEDGE cpu= since=`. A golden COM3 log test checks that each scenario below
produces its lines, so "why was this module starved" has an answer without a
debugger.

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

The standalone `tests/kernel/wasm_speed.py` benchmark measures module loading
and individual protocol events on hosted and on the OS's actual QEMU TCG
machine. `wasm_speed_prepare.py` builds an isolated OS input tree with the
current Amae compiler/runtime. See `logs/k5-speed/PROFILE.md` for measured
rates and workload differences. These tools are deliberately outside the
regression targets. Runtime optimizations retain one scheduled Amae statement
per round: small worlds keep their runnable-soul snapshot on the stack,
so bringing a new soul still affects only the following round.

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

1. **Liveness under load and its end.** With a module looping on maximal
   fuel, a 64 MiB `copy` and a relief of the graph kernel during the run, the
   beat word advances every second and a heartbeat letter leaves within 1.1 s
   of the previous one, over 600 s on QEMU TCG. When the world is wedged or
   processor 0 faults, both paths stop and a neighbour relieves the kernel
   within 5 s plus one second. Tests: `heartbeat-under-load`, `world-wedge`,
   `cpu0-fault`, `letter-storm`.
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
4. **Bounded native code.** Kernel layer ≤ 1,500 lines, ≤ 48 KiB of text and
   exactly the symbols of `tests/kernel/symbols.txt`. Test:
   `test_kernel_layer.py`.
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
partition table does not grant it (regions plus page tables with no-execute),
cannot reach the APIC or start processors (no APIC region, every APIC
operation through the handoff code, `check-inv2.sh` with negative fixtures),
and cannot call C beyond the kernel layer (the `amae_c_` alias list and a
link-time check). These protect against
mistakes, which are the real risk.

## 11. Operational readiness

The kernel logs to COM3 in the format of the other kernels' logs. Signals: the
heartbeat counter, the mailbox overflow count, ring reset and loss counters in
the status page, interpreter traps and fuel exhaustion counts. On a fault the
IDT handler writes the vector, `rip`, the faulting address and the current
soul and line to COM3 and stops the processor; the neighbours see silence and
relieve it, which is the operating system's own recovery path. Faults before
the IDT is loaded, stack overflow and double faults end in the early handler
or the IST stack, never in a triple fault that would reset the machine with
the other two kernels on it (tests `early-fault` and `stack-overflow` check
that the time kernel keeps logging). A kernel that faults again after every
relief is handled by the operating system's probation and rollback
(`docs/design.ru.md` 6.8 of the operating system): the generation is rolled
back to the previous one in the boot slots. Rollback to graph-b is the same
mechanism: graph-b's generation stays in the lineage and boot slots, and
`rollback-to-graph-b` in `make test-kernel` exercises it.

Before processor 0 builds anything, `kernel_main` checks the boot record and
the partition table, and a refusal names every value it compared beside the
value it expected, so the kernel that started this one can tell a table at
another address from a changed magic or version without reading memory over
a debugger:

```
STOP kernel=relations cpu=-1 boot record without its magic: record=30020000 magic=1122334455667788 want=544f4f4253464c45
STOP kernel=relations cpu=-1 partition table of another version: record=30020000 table=50000000 want=50000000 magic=cc42545053464c45 want=4c42545053464c45 version=1 want=1
```

`record` is the address of the boot record in `rdi`, `table` the table address
the record names, `magic` and `version` the words read from the table, each
followed by the value the kernel expects. When the record names a table at
another address, the kernel does not read through it and prints `magic=0`
and `version=0`. The prefix of each line stays as before, so parsers that
match it keep working. A second start in the same partition, the way the
leader restarts the kernel with its image loaded again, passes the same check
when the leader has left the table intact; `tests/kernel/test_restart.py`
runs the layer's check in a hosted process for a first and a second start,
for a table whose words were copied through 63-bit fixnums (bit 62 copied into
bit 63, which turns the magic `4c42...` into `cc42...`), for a moved table, for
another spec version and for a record without its magic.

## 12. Test plan

| Behaviour | Level | Test | Pass |
|---|---|---|---|
| bytes, machine words (story 3) | hosted | golden programs `bytes`, `machine-words`, `crc32c` (vectors from RFC 3720), `fnv1a` | identical on hosted, bare, wasm |
| bounds and rights (story 4) | hosted | regions from `AMAE_REGIONS`; out-of-bounds read, write to a read-only region, ICR offset | error with line, region and offset, exit 1 |
| `use c function` | hosted + bare | a linked object with each signature; arity and kind mismatch; undefined symbol | calls work; mismatch is a compile or link error |
| seed and DDC | build | `make bootstrap`, `make ddc` | green |
| entry and tables (goal 1, 2) | kernel | `test-kernel join`: three kernels in QEMU, QMP snapshot of the relations kernel's page tables | physical frames and rights equal the partition table; BOOT received by both neighbours |
| invariant 2 | kernel | `tools/check-inv2.sh` on the final ELF | passes; a fixture with `wrmsr` to `IA32_APIC_BASE` fails |
| no APIC path from Amae | kernel | an Amae program asks for `region "apic"` and computes an address in the APIC page through every other region | an error with line and region; QEMU's APIC trace shows no write; `test_kernel_layer.py` finds no APIC address outside `.handoff` |
| invariant-2 gaps | build | the three negative fixtures of 6.2 | each fails the checker or is recorded as a request to the operating system |
| region binding | hosted | `let r = region "x"`, store through a second name | the backing file changed |
| liveness end (goal 4) | kernel | `world-wedge`, `heart-wedge`, `cpu1-wedge`, `cpu0-fault`, `letter-storm` | both paths stop on a wedged world, a blocked `heart`, a wedged processor 1 or a dead processor 0, and the kernel is relieved within 5 s plus one second; in a letter storm the peer sees heartbeat letters at most 1.1 s apart |
| page tables | kernel | `paging.amae` maps the APIC page into the heap; a store into `region "page tables"` after the load; the join snapshot repeated after 10,000 passes | the load is refused; the store faults; frames and rights equal the partition table both times |
| DMA addresses | kernel | a virtio descriptor pointing outside the partition | error before the device is notified |
| faults | kernel | `early-fault`, `stack-overflow` | no machine reset; the time kernel keeps logging `HB` |
| rollback | kernel | `rollback-to-graph-b`, a generation that faults at boot | probation rolls it back; graph-b runs again |
| interpreter, held-out | hosted | `wasm-differential` with a CI-chosen seed | Amae, wasm3 and WAMR agree |
| durable | hosted | `durable-vs-let` | `let` faded, `durable` exact |
| layout constants | build | grep `lib/kernel/` for numeric region offsets | none outside the generated `layout.amae` |
| shared-state check | build | `nm` on `runtime/core` objects | no writable data or bss symbol |
| COM3 log | kernel | golden log per scenario | the lines of 6.10 appear |
| reproducible image (goal 11) | build | build `relations.elf` twice in two directories with different paths | byte-identical SHA-256 |
| roles of milestone 1 (goal 6) | kernel | the operating system's round tests with the relations kernel as target, author, witness, relief and leader; lineage and slot imports served for real | same results as for time and graph |
| paradigm (goal 12) | kernel | the tests of 6.10 | as listed there |
| rings (goal 3) | kernel | the operating system's ring tests with the relations kernel as sender and receiver, corruption injected in both directions, reset and full ring | nonzero sent and received counts, a per-letter payload hash checked by the peer, reset and loss counters as the spec requires; the same run with `kl_*` CRC absent from the image |
| heartbeat and relief (goal 4) | kernel | `heartbeat-under-load`; stop the graph kernel; stop the relations kernel | letters every second; relief after 5 s with third confirmation; neighbours relieve the relations kernel |
| interpreter (goal 5) | hosted + kernel | all 35 `shared/wasm` modules in hosted Amae and in the kernel; every golden Amae module through the event interface; snapshot moves Amae↔wasm3 and Amae↔WAMR | expected results; rejections at load |
| fading (goal 7) | kernel | `durable-state` with duty souls stepping | byte-identical |
| two worlds (goal 8) | kernel | letters between the two processors, 10⁶ round trips | no lost letter, no duplicate |
| kernel layer (goal 9) | build | `test_kernel_layer.py` | ≤ 1,500 lines, ≤ 48 KiB text, exact symbols, no data blobs, no bare objects |
| unchanged programs (goal 10) | all | golden jobs | byte-identical |
| reserved words | build | the reserved-word blocks of `reference.md` and `reference.ru.md` against the compiler's list | equal |
| throughput | kernel | `bench-wasm` on TCG and KVM, including `gs_match` per pass for 64 modules | numbers of section 8; fuel per pass recorded |

## 13. Risks

1. **The interpreter is too slow on TCG.** Mitigation: predecoding, fuel
   batches, measured budget; the round budget is chosen from the measurement,
   and KVM in the pod is the reference for hardware.
2. **Per-processor context misses a global.** Mitigation: the `nm` check on
   `runtime/core` for writable data and bss, function statics included, and
   the 10⁶ round-trip test between the two worlds.
3. **The seed grows too much.** Mitigation: the seed learns the constructs as
   runtime calls; generated code stays a single runtime call per case, as now.
4. **Spec changes during implementation.** Mitigation: `make test-kernel`
   pins the operating system's commit; the two sessions agree on changes in
   `shared/spec.md` before code.
5. **IEEE edge cases in the interpreter.** Mitigation: the kernel layer's
   `kl_fp_*` follow the spec bit for bit; `f64-bits` and `nan` modules plus
   the official float tests run on hosted.

## 14. Rollout plan

Entry conditions: PR 2 of `freestanding.md` is merged before step 1; the
operating system's milestone 1A (snapshot slots for every partition, lineage
storage) is merged into its `master` and pinned before steps 3 to 5. Every
step updates `docs/reference.md` and `docs/reference.ru.md` and, where a
construct is new to readers, the tutorial in both languages.

1. `feat/kernel-words`: first, `tests/gate-files` and CODEOWNERS gain
   `runtime/kernel/`, `lib/kernel/`, `lib/wasm.amae`, `tests/kernel/` and
   `tests/regions/`, and CI runs `check-inv2.sh` on the bare image; then
   bytes, machine words, `durable` (seed first), hosted tests, golden
   programs; bare and wasm support them.
2. `feat/kernel-c`: `use c function`, regions and ports on hosted from
   `AMAE_REGIONS`.
3. `feat/kernel-wasm-interp`: `lib/wasm.amae` on hosted, all `shared/wasm`
   modules, `wasm-differential`, snapshot moves with wasm3 and WAMR,
   `bench-wasm` on hosted.
4. `feat/kernel-platform`: the kernel layer, `--platform=kernel`, entry, two
   worlds, interrupts as events, `make test-kernel` join.
5. `feat/relations-kernel` in `tym83/self-modifying-os`. Entry condition: the
   operating system's repository has its own gate (a `tests/gate-files` list
   read from the base commit, CODEOWNERS and a gate workflow with the owner's
   label) covering `tools/check_inv2.py`, `tools/check-inv2.sh`,
   `shared/handoff/ACCEPTED`, `shared/wasm/` and its tests, so this PR cannot
   weaken its own judge; a test fails if they are missing on its `master`. The
   main content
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

None blocking the design. Two dependencies gate rollout steps, not the
design, and are owned by the operating system's session with its milestone
1A: the normative spec text for the three contract decisions of section 17
(its `feat/m1a` still said "whole page" for the table CRC at the time of
review), and the storage device and format for lineage. Steps 3 to 5 start
only after both are on its `master` and pinned.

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
- 2026-12-07, role review (maintainer, SRE, red team), grouped by root cause:
  1. *A wedged world stayed alive on the beat word* (red team blocker, SRE):
     the beat word now advances only on processor 0 and only after a drain in
     the last second; tests `world-wedge`, `cpu0-fault` (6.5).
  2. *The pull request chose its own judge* (red team blocker): the OS pin
     must be reachable from its `master`, and a pin change posts the diff of
     the judging files (6.9).
  3. *Direct APIC access* (maintainer, SRE, red team): no APIC region; every
     APIC operation, the letter wake-up IPI included, through typed handoff
     wrappers; EOI for every vector in the handler; no-execute on data;
     negative fixtures for the syntactic checker (6.2, 6.4, 6.5).
  4. *Contradictory time budgets and the 10 s handoff* (maintainer, SRE):
     fuel per pass with bulk operations charged by size, measured and
     recorded; relief runs on processor 1 (6.5, 8).
  5. *Weak checks* (red team, maintainer): exact symbol file with text size
     and blob checks, no C CRC, `nm` for writable data, `durable-vs-let`,
     `wasm-differential`, ring payload hashes, gate files first (6.2, 6.6,
     6.8, 12, 14).
  6. *Missing pieces* (maintainer, SRE): region binding semantics, the
     example corrected and generated layout constants, `pf_*` in the counted
     layer, page-table policy in Amae, early fault handling and IST stacks,
     rollback through probation, COM3 log lines, storage for lineage, PR 2
     and milestone 1A as entry conditions, docs in every step (6.1–6.10, 11,
     14, 16).
- 2026-12-07, red-team control pass: two new blockers and seven majors,
  resolved: page tables written by Amae are checked frame by frame in
  `kl_load_cr3` and become read-only after the load (6.4); step 5 needs the
  operating system's own gate on its judging files (14); the beat word is
  gated on `heart`'s last successful send and on processor 1's private
  heartbeat, not on a drain (6.5); the heartbeat counts the exact vector
  counter (`interrupts "timer"`); more checker fixtures and an `objdump` check
  of MSR and handoff use; virtio DMA addresses only from heap buffers; layer
  size by section sizes with headers counted and a CRC search in every C
  object; a gated generator with a coverage floor, a kernel batch and mutated
  modules; durable tests with assignments and independent counts; no pin
  downgrade without the owner's label.
