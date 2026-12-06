---
title: Run Amae without an operating system and let kernels of one machine rewrite each other
status: in-review
tier: 2
authors: [tym83]
reviewers:
  buyer: agent-proof:buyer
  maintainer: agent-proof:maintainer
  sre: agent-proof:sre
  security: agent-proof:security
  ux: agent-proof:ux
  newcomer: agent-proof:newcomer
  red-team: agent-proof:red-team
review-closes: 2026-12-08
---

# Run Amae without an operating system and let kernels of one machine rewrite each other

## 1. Summary

Amae programs today run only as ordinary processes on Linux or macOS. This
design lets the same programs run inside an operating system kernel, with no C
library underneath, and lets souls that live in different kernels of one
machine write each other letters, wound and thank each other, and agree on
things together. The first user is a research operating system in which three
kernels share one x86 machine and rewrite each other in turn: one kernel writes
a new version of a neighbour, the other checks it, and the new kernel is kept
only if both agree. The relationships between the kernels (consent, trust,
scars, forgiveness, the lineage of generations) are what Amae already
expresses, so the protocol that decides whether a kernel lives is written in
Amae, while drivers and the kernels themselves stay in C.

## 2. Glossary

- **Golden programs**: the 137 recorded programs in `tests/golden/`. Each has
  its source, its input, and what it said, complained and returned on two runs
  (`out0`, `err0`, `code0`, `out1`, `err1`, `code1`). `make test` compiles and
  runs each one twice and compares every byte.
- **Seed**: `boot/tc.c`, an old generation of the compiler kept as C. `make`
  builds it and lets it compile `compiler.amae`. A new language feature must be
  taught to the seed first in words the seed already understands (`make seed`),
  because the compiler is written in Amae.
- **`make ddc`**: Wheeler's diverse double-compiling check: the seed and the
  living compiler each build the compiler, and their children must agree.
- **Hosted platform**: the runtime as it is today, linked with libc and run as
  a process of an operating system.
- **Bare platform**: the runtime built with `-ffreestanding -nostdlib`, linked
  into a kernel image and run directly on the hardware.
- **Platform layer**: the narrow C interface through which the language core
  asks for memory, time, output, wake-ups and messages. Each platform implements
  it once.
- **Multiboot**: a boot protocol that QEMU's `-kernel` option loads directly
  (version 1). The image must be an ELF32 file, so a 64-bit kernel is linked as
  ELF64 and converted with `objcopy -O elf32-i386`.
- **TCG**: QEMU's software CPU emulation, used when the host offers no hardware
  virtualization, as in CI runners and in pods on the workshop cluster.
- **Slot**: a part of the machine given to one kernel: a set of CPUs and a
  physical memory range.
- **Instance**: one kernel running in one slot. Each boot of an instance has an
  **epoch**: the pair (generation, boot counter).
- **IPI** (inter-processor interrupt): an interrupt one CPU sends to another
  through the local APIC. Here it wakes a neighbour that has mail, and the INIT
  IPI stops a CPU for real.
- **Ring**: a single-producer single-consumer circular buffer in memory shared
  by two instances, one per direction of every pair.
- **Elsewhere soul**: a soul declared as living in another instance
  (`soul vera is elsewhere`).
- **Absence**: the state of an instance that has made no progress for the
  absence period; its souls are treated as gone. The word is chosen so as not to
  collide with `wait for silence`, which already means "nobody can move".
- **Generation**: one kernel image with its lineage: the generation it was
  written from, its author, and the SHA-256 of its bytes.
- **Ledger**: the record, kept by every instance in its own slot entry, of
  every round of renewal it has seen decided: round number, slot, generation,
  verdict.
- **Round of renewal**: one cycle in which one instance (the **candidate**) is
  replaced, one neighbour (the **author**) provides the new image and the other
  (the **verifier**) checks it.
- **Multikernel patches**: the RFC series "kernel: Introduce multikernel
  architecture support" by Cong Wang: v1 with 7 patches on 2025-09-18
  ([kexec list](https://lists.infradead.org/pipermail/kexec/2025-September/033829.html)),
  v2 with 16 patches on 2025-10-19
  ([LKML](https://lkml.indiana.edu/2510.2/04050.html),
  [LWN](https://lwn.net/Articles/1042586)). It loads several Linux kernels with
  `kexec_file_load`, gives each its CPUs and memory, brings CPUs up with an x86
  INIT trampoline and adds an IPI messaging framework.
- **Jailhouse**: a partitioning hypervisor by Siemens that splits a machine
  into cells; a Linux root cell owns the hypervisor and creates the others.
- **Workshop cluster, stand**: the Kubernetes cluster where heavy builds and
  QEMU runs happen (never on a developer's laptop), and the Amae test cluster in
  it.

## 3. Context and problem

The Amae runtime, `runtime/amae.c` (2,490 lines), calls libc for everything
around the language: `malloc`, `realloc` and `free` (75 call sites), the
`printf` family for messages and for decimal numbers, `strtod`, `floor` and
`fmod`, `setjmp` and `longjmp` for `endure`, `signal` for SIGTERM, `poll`,
`fork`, `execl`, `pipe` and `waitpid` for `ask world` and `listen to world`,
`gettimeofday` for `now` and `wait N seconds`, and `fopen` for the run history
behind `first time` and the order of souls. None of these exist inside a kernel.
The compiler emits C that includes `int main` and links against this runtime,
so no Amae program can run below an operating system.

The self-modifying operating system project needs exactly that. Its kernels
must decide, without any eternal arbiter, whether a newly written kernel may
take a neighbour's place. Such a protocol is a two-phase agreement with trust
that grows with good work and scars that stay after bad work. Amae already has
these as language constructs. Rewriting them in C for the kernel would lose
what makes the project worth doing: the protocol is the program, and the
program reads as a story about relationships.

Letters, consent and feelings in Amae today work only between souls of one
process. The runtime walks every soul in every round and changes the partner's
state directly: `together` reads the partner's current instruction, `wound`
writes the partner's trust and scars, `apologize` reads the partner's scars.
Souls in different kernels share no address space and no scheduler, so these
statements need a message protocol.

## 4. Goals and non-goals

Goals, each checked by a test named in section 12:

1. The same runtime source builds for two platforms. On hosted, every golden
   program gives byte-identical output, errors and exit codes, with glibc and
   with musl (the container image), and `make bootstrap` and `make ddc` stay
   green.
2. On bare, every golden program that does not need an operating system
   compiles, runs in QEMU from a Multiboot image, and its output, error output
   and exit code are byte-identical to the same recordings, on both recorded
   runs.
3. A program that uses a construct needing an operating system fails to
   compile for bare with a message naming the line, the construct and what to
   do instead.
4. Souls in different instances on different CPUs of one QEMU machine exchange
   letters through shared-memory rings and IPIs; consent, togetherness and the
   feelings that touch the partner (`wound`, `thank`, `apologize`, `leave`) work
   between them with the same meaning as in one program; an instance that stops
   or hangs is treated as absent after a bounded time.
5. An Amae program loads a kernel image into a neighbour's slot, starts it,
   hands it its role, and rolls it back to the previous generation unless the
   verifier keeps it. A full circle in which each of three instances is rebuilt
   once, plus bad generations that the quorum rejects, passes in QEMU with bare
   kernels and then with Linux kernels.

Non-goals:

- Running the compiler itself on bare. The compiler stays hosted and
  cross-compiles programs for bare.
- `hear world`, `ask world`, `listen to world` and files on bare. A kernel has
  no shell and no file system at this level; the C side of the kernel offers
  its own commands through `ask machine` (section 6.6).
- Protection against a malicious generation. The kernels share physical
  memory in ring 0 with no hypervisor and no IOMMU (ADR-2 explains why), so an
  image written to subvert the protocol can overwrite its neighbours. The
  protocol protects against faulty generations: images that do not boot, hang,
  fail their tests, or lie by mistake. Section 10 states this limit once.
- Device drivers, a file system or a network stack written in Amae.
- Other architectures than x86-64 for bare, other boot protocols than
  Multiboot 1, and more than three slots in the tests (the layout allows up to
  eight).
- Upstreaming the multikernel patches or our changes to them.

## 5. User stories

1. As the author of the self-modifying OS, I write the renewal protocol in Amae,
   compile it for bare, link it into my kernel and boot it in QEMU, so that the
   decision whether a kernel lives is a readable program.
2. As a language maintainer, I change the runtime and run `make test` and
   `make test-bare`; both prove that hosted and bare say the same, byte for byte.
3. As a kernel developer, I write a program in which `vera` lives in another
   kernel; `send vera "ready"`, `wound vera` and `together with vera … apart …
   end` behave as in one program, and a kernel that stops or hangs makes my soul
   go `apart` instead of waiting forever.
4. As an operator of the research machine, I read on the log console which
   generation each slot runs, who wrote it, who verified it, and every rejection
   with its reason and the scar it left.
5. As a newcomer, I read `README.md` or `README.ru.md` and `docs/reference.md`
   or `docs/reference.ru.md`, build and boot `hello` on bare, and learn which
   statements are not available on bare and why.

## 6. Proposal

### 6.0 How it fits together

```
 one x86 machine, three slots
 ┌───────────── slot 0 ─────────────┐ ┌──── slot 1 ────┐ ┌──── slot 2 ────┐
 │ CPUs 0-1, memory A               │ │ CPUs 2-3, B    │ │ CPUs 4-5, C    │
 │ C: drivers, boot, ask machine    │ │ ...            │ │ ...            │
 │ Amae: renewal.amae (soul k0)     │ │ (soul k1)      │ │ (soul k2)      │
 │ runtime core + bare platform     │ │                │ │                │
 └──────────────┬───────────────────┘ └───────┬────────┘ └───────┬────────┘
                └── shared region: header, slot table, ledgers, archive, rings ──┘
                    wake-ups by IPI
```

### 6.1 What the user sees

Prerequisites for bare, in addition to a C compiler and make: an x86-64 Linux
host (or the `x86_64-linux-gnu` cross toolchain), `objcopy` from binutils, and
`qemu-system-x86_64`. The Amae repository provides a container image,
`ghcr.io/tym83/amae-build`, with all of them; CI and the workshop-cluster pod
use it, and the README shows how to run it.

```
$ bin/tc examples/hello.amae --platform=bare -o hello.o
$ make bare PROG=examples/hello.amae          # build/bare/hello.mb, a Multiboot image
$ make run-bare PROG=examples/hello.amae      # boots it in QEMU
hello, world
$ echo $?
0
```

`make run-bare` connects COM1 to the terminal's standard output and COM2 to
its standard error, passes `ARGS=` to the program's command line, and exits
with the program's own exit code. By hand the same steps are:

```
bin/tc prog.amae --platform=bare -o prog.o
cc -ffreestanding -nostdlib -mno-red-zone -fno-pic -static \
   runtime/bare/kernel.o prog.o build/bare/libamae.a \
   -T runtime/bare/kernel.ld -o prog.elf
objcopy -O elf32-i386 prog.elf prog.mb
qemu-system-x86_64 -kernel prog.mb -append "--feelings" -nographic -no-reboot \
   -serial stdio -serial file:/dev/stderr -serial null -serial file:exit.txt \
   -device isa-debug-exit,iobase=0xf4,iosize=0x04
```

`bin/tc` accepts options before or after the source file, and `bin/tc --help`
lists them. With `--platform=bare` (or `AMAE_PLATFORM=bare`) the output is an
object file with an `amae_program` entry and no `main`.

Compiling a program that uses an unavailable construct:

```
$ bin/tc examples/classics/cat.amae --platform=bare -o cat.o
amae: line 5: hear world needs an operating system, and the bare platform has none;
build it without --platform=bare, or pass values on the kernel command line and read them with world "NAME"
```

The compiler reports every such construct in the program, not only the first,
and exits with the usual compile-error code.

New words, available on both platforms and contextual rather than reserved:

```
soul vera is elsewhere           a soul that lives in another instance
ask machine c into x             a command to the C side of the kernel (6.6)
```

With an elsewhere soul a program may use `send`, `receive from`, `receive
anyone … from`, `letters from`, `consent to`, `withdraw consent from`,
`consent from`, `together with … apart … end`, `warm to`, `cool to`, `promise`,
`thank`, `hope for`, `wound`, `forgive`, `apologize to … for scar n`, `leave`,
and the relationship expressions (`trust in`, `scars of`, `distance from`).
`meet`, `tell`, `hear`, `confide`, `give heart` and `note … of` need both souls in
one round of one world. With an elsewhere soul they are a compile error when
the soul is named directly, and a run-time error that `endure` can catch
otherwise: `line 12, ana: vera lives elsewhere; letters and consent reach her,
words told face to face do not`.

### 6.2 Splitting the runtime

The runtime is split into the language core, shared libraries and two platform
files:

- `runtime/core/*.c`: souls, rounds, relationships, values, JSON, messages to
  elsewhere souls, the program entry. It includes only `<stdint.h>`,
  `<stddef.h>`, `<stdarg.h>`, `runtime/platform.h` and `runtime/lib/*.h`, and
  contains no platform `#if`.
- `runtime/lib/`: freestanding replacements used on both platforms, so hosted
  and bare cannot diverge: `mem.c` (memcpy, memmove, memset, memcmp, strlen),
  `fmt.c` (a formatter for every conversion the runtime uses, generated as a
  test list from the source: `%s %.*s %d %lld %zu %x %04x %08x` and decimals),
  `num.c` (decimal to text exactly as glibc's `%.*g` loop of `decimal_text`
  prints it, including exponent layout such as `1e+21`; text to decimal with
  correct rounding; `floor`; `fmod`), and `jmp.S` (setjmp and longjmp for
  x86-64 and arm64).
- `runtime/hosted.c`: the platform layer over libc and POSIX, with everything
  that needs an operating system (`ask world`, `listen to world`, files, SIGTERM,
  the history file, the machine file of 6.4).
- `runtime/bare/`: the platform layer for a kernel and the minimal Multiboot
  test kernel.
- `runtime/amae.c` stays as a unity file that includes the core, the libraries
  and `hosted.c`. Every current consumer keeps working unchanged: `bin/tc`,
  the Makefile, `tests/golden.sh`, `tests/test_amae.py`, `tools/make_golden.py`,
  the Dockerfile, and `tools/ddc.amae`, whose build command is part of what DDC
  compares. The core objects are the same source in both builds.

The platform interface (`runtime/platform.h`); stage 1 adds the first block,
stage 2 the second, stage 3 the third:

```c
/* stage 1 */
void    *pf_alloc(size_t n);                 /* NULL when the region is exhausted */
void    *pf_realloc(void *p, size_t n);
void     pf_free(void *p);
uint64_t pf_monotonic_ns(void);
double   pf_wall_seconds(void);              /* for now; AMAE_CLOCK overrides */
void     pf_write(int stream, const char *s, size_t n);  /* 1 says, 2 complains, 3 logs */
_Noreturn void pf_exit(int code);
int      pf_wait(uint64_t deadline_ns);      /* sleep until an event or the deadline */
const char *pf_env(const char *name);        /* environment, or the boot command line */
int64_t  pf_runs(const char key[65]);        /* runs of this program so far, then +1 */
int      pf_args(char ***argv);
/* stage 2 */
int      pf_ring_put(int peer, const void *msg, size_t n);   /* 0 when full */
int      pf_ring_take(int *peer, void *msg, size_t cap);
void     pf_progress(void);                  /* called by the round loop */
uint64_t pf_peer_progress(int peer);
/* stage 3 */
int      pf_machine(const char *json, size_t n, char **out, size_t *outn, uint64_t deadline_ns);
```

`endure` keeps its meaning: errors unwind with `amae_longjmp` to the frame of
the soul's attempt on both platforms.

### 6.3 The bare platform and its test kernel

`runtime/bare/` contains:

- `boot.S`: the Multiboot 1 header and a 32-bit entry that builds page tables
  identity-mapping the first 4 GiB, with 4 KiB pages around the stack so that
  the page below each instance's 256 KiB stack is unmapped as a guard; enables
  long mode, SSE and the FPU; and calls `bare_main` with the Multiboot
  information.
- `serial.c`: COM1 carries what souls say, COM2 what they complain about (the
  same bytes as stderr on hosted), COM3 the log of the machine (6.7), COM4 the
  exit record. Writes take a machine-wide spinlock so lines from instances do
  not interleave.
- `alloc.c`: a first-fit allocator with boundary tags and coalescing over the
  slot's memory region. `pf_alloc` returns NULL when the region is exhausted,
  and the core turns that into the existing "out of memory" error and exit
  code 1.
- `time.c`: the TSC calibrated against the PIT at boot for
  `pf_monotonic_ns`, the CMOS clock read once at boot for `pf_wall_seconds`, and
  the local APIC timer for `pf_wait` deadlines; `pf_wait` executes `hlt` until
  the timer or an IPI fires.
- `cmdline.c`: the Multiboot command line becomes `argv` (`--feelings`,
  `--patience=N`, `--deterministic`, `--lineage`) and `name=value` pairs that
  `pf_env` and `world "NAME"` return. `AMAE_CLOCK`, `AMAE_DETERMINISTIC` and
  `AMAE_FATE` work as on hosted.
- Run history: `pf_runs` returns the number given by the boot option
  `amae.runs=N`. Whoever starts the kernel knows it: the test harness passes 0
  and then 1, and the loader of 6.6 passes the number of times the generation
  has run, which it reads from the ledgers. Nothing is printed when it is
  missing; the count is then 0, as with a fresh history file on hosted.
- `exit.c`: `pf_exit(code)` writes `exit <code>\n` to COM4 and then writes 0 to
  the `isa-debug-exit` port. The harness takes the exit code from COM4 (0 to
  255, unambiguous), runs QEMU with `-no-reboot` under a timeout, and treats a
  missing exit record as a failure of the run.

The compiler, with `--platform=bare`, rejects `hear world`, `ask world …`,
`listen to world …`, `read file …`, `write … to file …` and `append … to file …`,
and emits `amae_program` without `main`. `learn` works at compile time.
`world "NAME"` reads the boot command line (ADR-4). The seed needs nothing
new for this: the compiler reads `AMAE_PLATFORM` with `world`, which the seed
already understands, and `bin/tc` translates `--platform=bare` into it.

### 6.4 Elsewhere souls: messages between instances

**Shared region.** One shared region, at a physical address every instance
learns from its boot information, holds:

- a header with the layout version, the number of slots and the offsets below;
- the slot table: for each slot its APIC IDs, memory range, state (`empty`,
  `loading`, `measured`, `booting`, `alive`, `stopped`, `quarantined`), epoch,
  image hash, a progress counter, the directory (names of its souls, at most 64
  of 32 bytes) and its ledger: a 64-bit round counter and the last 256 entries,
  each with its round number and a checksum;
- one archive area per slot, holding the generation that slot proposes as
  author and its copies of the last two kept generations of the other slots
  (6.6);
- for each ordered pair of slots (i, j) a ring of 64 KiB written only by i and
  read only by j.

For three slots the region takes 384 KiB of rings, 64 KiB of slot table and the
archive areas. Each field has exactly one writer: a slot writes only its own
slot entry, its own archive area and its outgoing rings. A new layout may only
append fields at the end of a structure, which older readers ignore; the header
carries the layout version, and an incompatible layout is never introduced by
renewal, only by booting the whole machine anew.

A slot's ledger survives its rebuild in the following way: an instance that
boots copies the ledger entries from the two other ledgers, which must agree
entry by entry on every round both hold, and refuses to act while they do not.
The round counter is the highest round number recorded in any of the three
ledgers plus one.

**Messages.** Every message has a header with the protocol version, the
sender's epoch, a sequence number, the sending and receiving soul names and a
kind:

| kind | meaning |
|---|---|
| `LETTER v` | a letter; `v` is the value encoded as JSON with a tag for decimals |
| `CONSENT` / `WITHDRAW` | the sender's consent to the receiver changed |
| `FEEL op [n]` | the sender did `warm`, `cool`, `promise`, `thank`, `hope`, `wound`, `forgive`, `apologize … for scar n` or `leave` toward the receiver |
| `ARRIVE b` | the sender stands at `together` block `b` (blocks counted per pair) |
| `DONE b` | the sender reached the `end` of block `b` |
| `GONE` | the sender's soul ended |

Writing a message copies it into the ring, publishes the new head with a
release store and sends IPI vector `0xF1` to the receiver's CPU. The receiver's
interrupt handler only sets a flag; the runtime drains its rings at the start
of every round with acquire loads.

**Validation.** The reader drops and counts a message whose length, kind,
version or sequence is wrong, whose sender soul is not in the directory of the
slot that owns the ring, or whose receiver is not one of its own souls. A name
already registered by another slot cannot be registered again; the later slot
gets an error at its start. Letter values are decoded with a depth limit of 64.
Dropped messages are reported on COM3 at most once per second per peer, with
the number suppressed since the last report.

**Epochs.** When a slot is started, its loader gives it a new epoch and resets
the slot's own outgoing rings, which the new instance will write. Every other
writer resets its ring to that slot itself when it sees the new epoch in the
slot table, so each ring keeps one writer. A reader that sees a new epoch in a
ring resets the expected sequence, and forgets the elsewhere souls of the old epoch: they are
gone, their unread letters turn into scars, and a soul of the new epoch with
the same name is met as a new acquaintance whose relationship starts afresh,
except that scars stay where they were written.

**Meaning.** Each message makes the receiver do on its side exactly what the
statement does on the other side of the pair in one program. A `LETTER` arrives
`distance` rounds after it is taken from the ring. A `FEEL wound` changes the
receiver's trust, intimacy, resentment and scars toward the sender as `wound`
does today, with the receiver's own style; a `FEEL apologize n` is checked
against the receiver's scars, and an apology for a scar that is not a wound
from the sender is reported back as an error letter. `together with vera`
sends `ARRIVE b` once and enters when both consents hold and vera's `ARRIVE b`
has arrived; at `end` it sends `DONE b` and goes on when vera's `DONE b` has
arrived.

Because absence is decided by each side alone, two instances may disagree
whether a block ended together: one may take the other's `DONE` just before the
other gives up. Programs therefore never use the end of a `together` block
alone as a decision that matters to a third party. The renewal protocol records
its decision in one place, the verifier's ledger (6.5), and both sides read the
decision from there.

**Progress and absence.** The runtime calls `pf_progress` at the start of every
round, which increments the slot's progress counter. The counter does not move
when the runtime hangs or loops, even if interrupts still arrive. An instance
whose counter has not changed for the absence period (default 2 s, boot option
`amae.absence=MS`, environment `AMAE_ABSENCE` on hosted) is absent: its souls
are gone for the purposes of togetherness, letters and waiting. A soul waiting
for `ask machine` does not stop the round loop: the command runs on the C side
while rounds go on, so a long `prepare` does not make its instance absent. A
statement
waiting for one of them fails with `vera is absent`, which `endure` can catch.
A `send` to a full ring waits, and fails with `vera does not read` after the
absence period, so a reader that is alive but no longer drains cannot hold the
writer. The reader keeps at most 1,024 unread letters and 1 MiB of letter
values per elsewhere soul; beyond that it stops draining that ring, so the
pressure reaches the writer instead of exhausting the reader's memory.

**Hosted too.** On hosted the shared region is a file mapped with `mmap`
(`AMAE_MACHINE=/path`, created with `O_CREAT|O_EXCL|O_NOFOLLOW`, mode 0600, and
refused if another user owns it), the wake-up is a futex on Linux and a pipe on
macOS, and progress comes from the same round loop. `bin/amae-machine 3
renewal.amae` starts three hosted instances over one machine file and plays
the role of the loader. This runs the protocol tests quickly in CI and lets
Linux kernels in stage 3 run the protocol as an ordinary process over the
multikernel shared memory.

### 6.5 Renewal: a quorum of two out of three

A round of renewal involves the candidate slot `c`, which is rebuilt, the
author `a`, which provides the image, and the verifier `v`, which checks it. In
round `r` (6.4), `c = r mod 3`, `a = (r + 1) mod 3`, `v = (r + 2) mod 3`. Roles
are a pure function of `r`, so every instance and the machine guard of 6.6 agree
on them.

Trust never changes who verifies. It changes how a round goes: when the
verifier's calculated trust in the author is 0 or below at the start of the
round, the verifier records `round r: author k<a> untrusted, skipped` and the
round passes without a new generation; the author has to earn trust back by
verifying well in the rounds where it is verifier (the candidate of a skipped
round warms to nobody and is scarred by nobody). A distrusted kernel thus loses
its next turn as author and never gains a vote.

The candidate does not vote. The new generation is kept only if the verifier
writes `kept` for it into its own ledger, and the loader acts only on that
record. This is the quorum of two: the author proposes by loading, the verifier
disposes by keeping.

**Deadlines.** The verifier opens the round by writing `round r opened, deadline
T` into its ledger, where `T` is the time of the shared clock (the invariant TSC,
which all CPUs of the machine share, calibrated once at boot of the machine and
published in the header) plus the round limit (default 10 minutes in QEMU). The
verifier writes `kept` only while the shared clock is before `T`, checking the
clock immediately before the write; after `T` it writes `expired`. The author
restores only when the ledger says `rejected` or `expired`, or when the shared
clock passes `T` plus one absence period and the verifier's ledger still says
nothing. A verifier that is slow but alive therefore cannot keep a generation
the author has already restored.

**Repair.** A slot whose instance has been absent for three absence periods,
or whose ledger checksum fails, becomes the candidate of a repair round as soon
as the current round is decided: the author of the repair round restores the
slot's last kept generation instead of proposing a new one, and the verifier
checks it as usual. A slot that fails three repairs in a row becomes
`quarantined`; a quarantined slot gets one repair attempt per circle, so it
returns as soon as a repair succeeds. With one slot quarantined the remaining
two cannot form a round of renewal (a candidate needs both an author and a
verifier), so renewal pauses and only repair attempts continue; this is
logged on COM3.

**Self-checks.** Every instance computes the checksums of its own ledger and of
its code once per round. A mismatch means something wrote where it must not:
the instance stops writing anything, reports `corrupted` on COM3 and halts, so
its neighbours see it absent and repair it. A faulty candidate that writes into
a neighbour therefore costs the round and a repair, but the corrupted
neighbour's ledger is never trusted again.

The protocol in Amae (`kernels/renewal.amae`, abridged; each instance runs the
same program with its own soul `k0`, `k1` or `k2`):

```
soul k1 is elsewhere
soul k2 is elsewhere
...
# as author, before the round: prepare the image (replay, or llm on Linux), outside any together
ask machine "{\"do\":\"prepare\",\"slot\":" + c + "}" into proposal
together with verifier
    ask machine "{\"do\":\"load\",\"slot\":" + c + ",\"generation\":" + g + "}" into loaded
    receive from verifier into measured     # the verifier hashed the loaded image
    ask machine "{\"do\":\"start\",\"slot\":" + c + "}" into started
    receive from verifier into verdict      # what the verifier's ledger says
apart
    ask machine "{\"do\":\"verdict\",\"round\":" + r + "}" into verdict
end
if verdict = "kept"
    thank verifier
else
    ask machine "{\"do\":\"restore\",\"slot\":" + c + "}" into restored
end
```

The verifier does not take the candidate's word for anything. It keeps the
generation only if all of these hold:

1. After `load` and before `start`, the verifier computes the SHA-256 of the
   loaded image by reading the candidate slot's memory itself, records
   `round r: measured <hash>` in its ledger, and checks that the generation's
   parent (from the author's archive area) is the generation the slot ran
   before. `start` is refused until that record exists and the slot is
   `measured`, so the hash covers exactly the bytes that will run.
2. The candidate's soul `k<c>` registers in the directory and sends its first
   letter within the absence period.
3. The self-test is bound to a fresh random challenge. The verifier sends the
   challenge; the candidate runs the self-test programs of
   `kernels/selftest/`, which read the challenge with `world "AMAE_CHALLENGE"`
   and compute from it (numbers, decimals, lists, maps, JSON, rituals,
   `endure`, letters between its souls), plus golden programs chosen from the
   challenge. Their output reaches the verifier as letters. The verifier runs
   the same self-test programs with the same challenge in its own runtime and
   compares outputs byte for byte, and compares the golden outputs with the
   recordings compiled into its own image. Recorded output cannot pass, because
   the expected output depends on the challenge. With trust in the author below
   3 the verifier asks for every eligible golden program, otherwise for 32
   chosen from the challenge.
4. The candidate keeps making progress for three absence periods after the
   test.
5. Its boot options equal those of the accepted generation it replaces, except
   `amae.runs`, which the loader sets, and the values a generation may change
   (`amae.absence` within 1 to 10 seconds and the `amae.config.*` values read
   with `world "NAME"`); `amae.renewal` and every other option can change only
   by booting the whole machine anew. A change of an allowed value is listed in
   the generation's archive entry and in the verdict line.

On keep the verifier writes `round r: slot c generation g: kept` into its
ledger, copies the image into its own archive area, warms to the author once,
and once more when the generation brings a new self-test program that passes
(novelty: the self-test set grows only through kept generations), and sends the
author the verdict. On rejection it writes `rejected` with the reason, wounds
the author (`FEEL wound`, so the author holds the scar) and sends the verdict;
the author restores the previous generation. If the author is absent, the
verifier restores the candidate itself from its own archive area.

### 6.6 The machine

`ask machine c into x` sends a JSON command to the C side of the kernel and
waits for the answer, at most the deadline of the command; a command that does
not answer in time fails with a catchable error. On hosted the commands go to
`bin/amae-machine`. The commands, all with JSON arguments and a parser that
rejects unknown or extra fields:

| command | deadline | answer |
|---|---|---|
| `slots` | 1 s | every slot with state, epoch, hash, CPUs, memory, progress |
| `archive` | 1 s | every generation with parent, author, hash, boot options |
| `prepare` | 30 min | the author makes the next generation (below) and puts it into its own archive area as proposed |
| `load` | 30 s | copies a proposed or kept generation into the candidate slot and checks its hash; the slot becomes `loading`, then `measured` once the verifier has recorded its hash |
| `start` | 10 s | refused before `measured`; gives the slot a new epoch, resets its outgoing rings, starts its CPUs at the image entry with the boot information |
| `stop` | 2 s | sends INIT IPIs to the slot's CPUs; they stop at once |
| `restore` | 60 s | `stop`, `load`, measurement and `start` of the slot's last kept generation, three attempts with 1 s, 4 s and 16 s pauses; then the repair rules of 6.5 apply |
| `verdict` | 1 s | what the verifier's ledger says about round `r`, or `undecided` |

`load`, `start`, `stop` and `restore` are refused unless the target is the
candidate of the current round computed from the ledgers, the caller is that
round's author or verifier, and the caller is not the target. On bare this check
is made by the caller's own C code against memory every kernel can write, so it
protects against bugs, not against a malicious kernel (section 10).

The archive areas live in the shared region (64 MiB per slot for bare kernels,
256 MiB per slot for Linux kernels with their initramfs). Each slot's area holds
the generation it proposes and its own copies of the last two kept generations
of the other slots, so either neighbour can restore a candidate when the other
is absent. `prepare` has two modes. In `replay` mode, used by
CI, it takes the next prepared image, whose SHA-256 is pinned in
`kernels/replay.sha256`. In `llm` mode, the author runs a configured coding
agent (as an argv array, without a shell) with a prompt that names the parent's
source and the change to make; the agent's build runs as the agent's user too,
and only the resulting image file is handed to the protocol, which proposes it.
This happens before the round's `together` block. `llm` mode exists only with
Linux kernels; bare kernels have no processes to run an agent and use `replay`.

### 6.7 What the operator sees

COM3 carries one line per event, with the slot and epoch first, in fixed
formats documented in the reference:

```
[slot 2 gen 6.1] round 4: slot 1 generation 7 by k0, verified by k2: kept
[slot 2 gen 6.1] round 5: slot 2 generation 8 by k1, verified by k0: rejected (self-test digest differs); k1 scarred
[slot 0 gen 5.2] k2 is absent (no progress for 2000 ms)
[slot 0 gen 5.2] k2 is back (epoch 8.1)
[slot 1 gen 7.1] dropped 14 messages from slot 2 (sender not in directory)
[slot 1 gen 7.1] round 9: author k2 untrusted, skipped
[slot 0 gen 5.2] round 10: slot 1 repair to generation 7, verified by k2: kept
[slot 2 gen 6.1] corrupted: ledger checksum differs; halting
[slot 1 gen 7.1] slot 2 quarantined after 3 failed repairs; renewal paused
```

The `slots` and `archive` commands give the whole state as JSON at any time.

### 6.8 Linux kernels

Stage 3 repeats the circle with three Linux kernels. The protocol runs as a
hosted Amae process in each Linux instance, the shared region is memory
reserved for it on the kernel command line, and `ask machine` is served by a
small kernel module, `amae-mk`. The module exposes the shared region through
`/dev/amae-mk` (mode 0600, owned by the protocol's user), requires
`CAP_SYS_BOOT` for `load`, `start`, `stop` and `restore`, maps other slots'
entries read-only, delivers the doorbell IPI through the multikernel IPI
framework, and performs `load` and `start` with `kexec_file_load` into the
candidate's reserved memory. The coding agent of `llm` mode runs as a separate
user without access to `/dev/amae-mk`, with only its API key in its environment
and no cluster credentials; its log is scanned for secrets before any part of
it reaches the console. The choice of the multikernel patches over Jailhouse is
ADR-2.

## 7. Alternatives considered

1. **Port a small libc (newlib or picolibc).** It would give `printf`,
   `strtod` and `malloc` at once. Rejected: picolibc still needs system calls
   behind its allocator and stdio, its decimal formatting differs from glibc's
   on corner cases unless configured exactly, and the bare platform would carry
   a second C library. A formatter shared by both platforms makes byte identity a
   property of the code.
2. **Write the kernel protocol in C and keep Amae for user space.** Faster to
   build, but the relationships between kernels would be re-implemented and
   drift from the language. Rejected by the project's purpose.
3. **Run each kernel's protocol in a separate virtual machine and talk over a
   virtual network.** Simple, but it needs a hypervisor, which is an eternal
   arbiter, the thing this OS avoids.
4. **One global scheduler across instances** (a distributed round). Rejected:
   it needs a global clock, and one slow instance would stop the others;
   messages with local rounds keep instances independent.
5. **Keep a history page on a PCI `ivshmem` device for `first time` on bare.**
   Rejected: it needs PCI enumeration in the minimal kernel, while whoever
   starts a kernel already knows how often its generation has run.

## 8. Quality attributes

The limits below are pinned in `tests/limits.json`, a gate file, and the tests
assert them.

1. **Byte identity.** All golden programs are byte-identical on hosted (glibc
   and musl) and every eligible one on bare. Test: `make test`, `make
   test-bare`, the musl job.
2. **Decimal correctness.** `num.c` agrees with glibc's `%.*g` loop and
   `strtod` on 10,000,000 random doubles and every boundary case (subnormals,
   powers of two and ten, halfway cases). Test: `build/numcheck`, whose
   reference side calls libc in a separate file.
3. **Letter latency.** Between two instances in QEMU (TCG) the 99th percentile
   over 10,000 letters stays under 200 ms on a CI runner. Test: scenario
   `letters`.
4. **Bounded wait on a stopped or hung neighbour.** `together` goes `apart`
   within the absence period plus 500 ms. Tests: scenarios `loss` and `wedge`.
5. **Rollback.** A rejected generation is replaced by the previous one and the
   slot makes progress again within 30 s in QEMU. Test: scenario
   `bad-selftest` of `make test-renewal`.

## 9. Compatibility and upgrade

Existing programs and the container image keep every flag, environment
variable and exit code. The runtime's implementation changes on hosted too:
decimals and `endure` no longer go through libc. The brief asks that hosted
"works as before"; byte-identical golden runs on glibc and musl are how this
design proves it.

The new words are contextual, which the reference will document in a new list
next to the reserved words: `elsewhere` is read only after `soul NAME is`, and
`machine` only after `ask`, where only `world` may stand today. Fourteen golden
programs and examples declare `soul machine`, and they keep compiling. The
compiler learns `elsewhere` (stage 2) and `ask machine` (stage 3) through the
seed first, in words the previous generation understands, followed by `make
seed`; each stage's PR shows `make bootstrap` and `make ddc` green.

The protocol between instances is versioned from the start. A generation may
raise the protocol version only if it still speaks the previous one; the
verifier rejects a candidate that speaks no version it knows, with the reason
`unknown protocol version`, and leaves the shared region untouched. A version
is dropped only after all three slots run generations that speak its
successor.

## 10. Security

Trust boundary: between instances. Each instance is assumed faulty, never
malicious (non-goal). The defences address faults:

- Every shared field has one writer (6.4); readers validate the header, the
  slot table and every message, and a corrupted header makes the reader treat
  the writer as absent instead of crashing.
- A message is accepted only from a soul registered by the ring's owner, and a
  name cannot be registered twice.
- Letter values are decoded with a depth limit of 64 on a stack with a guard
  page; per-peer quotas bound the memory a neighbour can make us keep.
- The verifier checks what it measures itself (image hash, challenge digest,
  output it receives), never what the candidate or the author reports.
- The renewal decision exists in one record, the verifier's ledger, and the
  loader acts only on it.
- On Linux, `/dev/amae-mk` is mode 0600 with `CAP_SYS_BOOT` required for slot
  control; the coding agent has no access to it and no cluster credentials.
- On hosted, the machine file is private to its user.
- CI builds the bare replay kernels from the pull request's own tree in the
  same job, so they carry the runtime under test. For Linux, only the kernel
  binaries (without Amae) come from a cache; they are built on pushes to main and
  pinned by SHA-256 in a gate file, checked before boot, while the initramfs
  with the protocol is built from the pull request. Actions added for QEMU and
  caching are pinned by commit.
- Every instance checksums its ledger and code once per round and halts on a
  mismatch, so a faulty neighbour's stray write turns into a repair, not into a
  wrong decision.

The limit, stated once: a kernel in ring 0 on shared memory can overwrite its
neighbours, its own boot options and the ledgers. The self-checks detect such
writes after the fact; they do not prevent them. A generation written to
subvert the protocol, including one produced by a prompt-injected agent, is
outside what this design defends; the owner's acceptance of this limit is
recorded in section 17.

## 11. Operational readiness

Signals are on COM3 (6.7); `slots` gives the full state.

| failure | behaviour |
|---|---|
| new kernel never boots | verifier sees absence, records `rejected (absent)`, author restores |
| new kernel boots and fails or skips the self-test | verifier records the reason, author restores |
| new kernel hangs after the test | no progress for three absence periods: rejected |
| author absent during the round | verifier restores the candidate from its archive area and records `rejected (author absent)` |
| verifier slow past the deadline | verifier records `expired`; author restores after the deadline |
| instance absent for three periods, or corrupted | repair round restores its last kept generation |
| three failed repairs | slot `quarantined`, renewal paused, one repair attempt per circle |
| verifier absent during the round | nothing is kept; author restores |
| a decision reached one side late | both read the verifier's ledger (`verdict`); the ledger wins |
| ring full | writer fails with `vera does not read` after the absence period |
| machine command hangs | catchable error at its deadline |
| memory of a slot exhausted | "out of memory" on COM2, instance halts, neighbours see absence |

Enabling: the boot option `amae.renewal=on`. The loader copies boot options
from the accepted generation, never from the author, so one slot cannot turn
renewal off for itself; a machine booted without the option on all slots never
starts a round.

## 12. Test plan

| behaviour | level | test | passes when |
|---|---|---|---|
| hosted unchanged (story 2) | unit | `make test`, `make bootstrap`, `make ddc`, Python tests, and `make test` inside the alpine build stage | byte-identical; on pull requests CI fetches the full history and runs `git diff --diff-filter=MD --exit-code origin/main -- tests/golden`, so recordings may be added but never changed or removed |
| SIGTERM on hosted | unit | `tests/test_amae.py`: program listening to the world gets SIGTERM | exit 0, no child left |
| decimals | unit | `build/numcheck` | 10M random + boundary values agree with libc; a planted one-ulp change in `num.c` makes it fail |
| formatter | unit | `tests/test_fmt.py`, cases generated from every format string in `runtime/` | agrees with libc |
| freestanding core | build | `tests/test_no_libc_core.py`: `nm -u` on core and lib objects, `-Werror=implicit-function-declaration` | only `pf_*` and lib symbols undefined; no platform `#if` in core |
| bare golden (stories 1, 2) | QEMU | `make test-bare`: each eligible golden program booted twice (`amae.runs=0`, `amae.runs=1`), reading the same `tests/golden` files as `make test` | COM1, COM2 and COM4 exit code equal the recording for both runs |
| bare exclusions (goal 3) | compiler | `tests/test_bare_reject.py` | each excluded program contains one of the six constructs of 6.3 and is rejected with the full message; the eligible count is at least the number in `tests/limits.json` |
| exit codes | QEMU | programs ending with `goodbye with` 0, 1, 127, 128, 255 | decoded exactly |
| CLI (story 5) | unit | `tests/test_tc_cli.py` | options before and after the source, `--help`, unknown option exits 64 with an Amae usage line |
| allocator | unit | hosted build of `alloc.c` against a model | no overlap, coalescing, exhaustion returns NULL |
| letters (story 3) | hosted + QEMU | scenario `letters` | 10,000 letters in order, none lost, p99 within limit |
| feelings across instances | hosted + QEMU | scenario `wound`: wound, apologize, thank, leave between instances | trust and scars on both sides equal the same program run in one process |
| consent and together | hosted + QEMU | scenarios `accept`, `refuse` | both sides print the same decision |
| loss | QEMU | scenario `loss`: the harness, through QEMU's gdbstub, writes `cli; hlt` over the verifier's round loop (no hook in the kernel) | author goes `apart` within limit, nothing kept, round expires |
| hung neighbour | hosted + QEMU | scenario `wedge`: the harness writes `sti; jmp .` over the verifier's round loop through the gdbstub (hosted: `SIGSTOP` of the round thread only) so interrupts keep arriving | author goes `apart` within limit |
| late verifier | hosted | scenario `late-verifier`: the verifier's progress stalls past the deadline, then resumes | verifier writes `expired`, never `kept`; ledger and running generation agree |
| replayed output | QEMU | scenario `replay-output`: the candidate streams recorded golden outputs without running them | rejected (self-test differs) |
| stray write | QEMU | scenario `stray-write`: the candidate writes into the verifier's ledger | verifier reports `corrupted` and halts, round expires, both slots repaired |
| permanent loss and quarantine | QEMU | scenarios `verifier-dies-permanently`, `quarantine-then-repair` | the slot is repaired; quarantine pauses renewal and lifts after a successful repair |
| ledger wrap | hosted | scenario `ledger-wrap`: 300 replay rounds | round counter keeps growing, roles stay correct |
| slow prepare | hosted | scenario `slow-prepare`: `prepare` longer than the absence period | author not reported absent |
| split decision | hosted | scenario `split`: the harness delays the last `DONE` past the absence period | both sides report the verdict from the verifier's ledger |
| guard | unit | `stop` and `load` aimed at a slot that is not the candidate | refused |
| garbage, spoofing, flood | hosted | scenarios `garbage`, `spoof`, `flood`, `deep-json` | messages dropped and counted; receiver memory bounded; no crash |
| epochs | QEMU | scenario `restart-same-slot`: restore a slot twice | first letters of the new epoch accepted, nothing stale applied |
| renewal circle, bare (story 4) | QEMU | `make test-renewal`: three rounds | every slot rebuilt once, ledgers equal, COM3 equals the expected log |
| bad generations | QEMU | scenarios `bad-selftest`, `never-boots`, `liar` (skips the test and replays a digest), `hangs-after-test`, `wrong-boot-options`, `unknown-version` | each rejected with its reason, author scarred, previous generation restored |
| roles and trust | QEMU | scenario `untrusted-author` | the distrusted author's next round is recorded as skipped, all three instances agree on the roles, the distrusted kernel never writes `kept` |
| author absent | QEMU | scenario `author-dies-mid-round` and one more round | verifier restores, both survivors log the same next round |
| restore failure | QEMU | scenario `restore-fails` | three failed repairs, slot quarantined, renewal paused and logged |
| renewal circle, Linux | QEMU in the workshop pod and CI | `make test-renewal-linux`, `replay` mode | as for bare |
| `amae-mk` permissions | Linux | open as an unprivileged user; map another slot writable | `EPERM`; `EACCES` |
| LLM authoring | stand | one recorded run in `llm` mode | a generation written by the agent is proposed, verified and kept or rejected, with the log |
| docs (story 5) | review | newcomer role follows README and reference in the build image | builds and boots `hello` on bare |

CI runs on `ubuntu-24.04` with QEMU from the distribution under TCG, in
separate jobs for hosted, numbers, bare and the machine scenarios. `make
test-bare` and `make test-machine` join `make test` as required checks and in
`verify.command` of `.agent-proof.yaml`. `tests/golden/`, `tests/limits.json`,
`tests/bare-excluded`, `kernels/replay.sha256`, `kernels/selftest/`, and the
harnesses that compare (`tests/*.sh`, `tests/test_*.py`, `tests/bare/`,
`tests/machine/`, `bin/amae-machine`) become gate files in CODEOWNERS, and
branch protection on `main` requires code-owner review and the named checks.

## 13. Risks

Pre-mortem: it is March 2027 and the work failed. Why?

1. **The formatter differs from glibc on a rare value.** It is used on hosted
   too, so `make test` shows it first; `numcheck` covers ten million values.
2. **TCG timing makes the limits flaky.** Limits are pinned in one gate file at
   values measured on CI runners with a margin; a flaky test is fixed in code,
   never retried.
3. **The multikernel series does not build, or a non-boot instance cannot load
   a peer.** The stage 3 spike decides this first (ADR-2); we carry our own
   extension in `kernel/multikernel/` if needed, and rebase on the kernel the
   series was posted against if newer kernels reject it.
4. **The seed cannot learn `elsewhere` and `ask machine`** because the compiler
   fades in long loops as its tables grow. Teach the seed in words it knows,
   `recall` names in loops, add the words before `compiler.amae` uses them.
5. **The split breaks the operator branches** (`feat/full-*`). The split keeps
   `runtime/amae.c` as a unity file and moves code without changing behaviour;
   operator branches rebase on it and run CI before merge.
6. **A wedged instance corrupts the shared region.** Single writers and
   validation turn corruption into absence, not into a crash of the readers.
7. **Pull requests exceed the project's 400-line limit.** The owner asked for one
   pull request per stage; the limit is advisory, and each PR's description
   lists its parts in review order.

## 14. Rollout plan

Three pull requests, each merged after green CI:

1. `feat/freestanding-1`: the runtime split with the unity file, `runtime/lib`,
   the platform layer, the bare platform and test kernel, `--platform=bare` and
   the CLI changes, `make bare`, `make run-bare`, `make test-bare`, the musl
   job, the build image, docs for the bare platform in README and reference
   (EN and RU).
2. `feat/freestanding-2`: elsewhere souls (taught to the seed first), the
   message protocol, hosted and bare rings, SMP start of three instances in one
   QEMU, `bin/amae-machine`, the machine scenarios, docs on messages between
   kernels.
3. `feat/freestanding-3`: `ask machine` (taught to the seed first), ledgers and
   archive, `kernels/renewal.amae`, the bare circle with bad generations, the
   ADR-2 spike, the Linux circle with `amae-mk`, the LLM run on the stand.

Rollback: each PR is reverted as a whole; stage 1 keeps hosted byte-identical,
so reverting it loses only the bare platform.

## 15. Decisions

### ADR-1: Own formatter and number conversion on both platforms

Decision: the core never calls libc for formatting or number conversion, on
either platform. Consequence: numeric code to own; in return the platforms
cannot drift. Confirmation: `tests/test_no_libc_core.py` checks undefined
symbols of the core and lib objects and the absence of platform `#if`; the
bare link uses `-nostdlib`; `numcheck` compares with libc.

### ADR-2: Multikernel patches, not Jailhouse, for Linux kernels

Context: three Linux kernels must share one machine with no permanent arbiter
and run in QEMU where we test. Jailhouse needs VT-x or AMD-V, in QEMU only with
nested KVM, which CI runners and workshop pods do not offer, and a Linux root
cell that owns the hypervisor and creates every other cell, so one kernel would
always be the arbiter and could never be rewritten. The multikernel series needs
no virtualization extensions, gives each kernel its CPUs and memory, and brings
kernels up with `kexec_file_load`, an x86 INIT trampoline and IPI messaging, the
mechanisms of 6.4 and 6.6. Decision: the multikernel series v2, in our fork,
with the extensions risk 3 may require. The price is the security limit of
section 10: without a hypervisor nothing confines a kernel. Confirmation: the
stage 3 spike boots three instances under QEMU TCG and loads a new kernel into
a peer's slot from a non-boot instance; the result and the base kernel version
are recorded here before the Linux circle is implemented.

### ADR-3: Messages with local rounds, decisions in one ledger

Decision: instances exchange messages and keep their own rounds; a decision
that matters beyond a pair is recorded by one writer. Confirmation: scenarios
`loss`, `wedge` and `split`.

### ADR-4: `world "NAME"` reads the boot command line on bare

Context: the brief lists "world" among the constructs that need an operating
system. `hear world`, `ask world` and `listen to world` do, and are rejected.
`world "NAME"` only reads a named value, and a kernel has one source of named
values: its command line. Decision: keep it, reading the command line, so that
a kernel's protocol can be configured without recompiling. Confirmation:
`tests/test_bare_reject.py` asserts that `world "NAME"` compiles for bare, and a
bare golden case reads a value from `-append`.

## 16. Open questions

None blocking. Deferred:

- The base kernel version for the multikernel fork. Owner: the Amae
  maintainers; settled by the stage 3 spike and recorded in ADR-2 by
  2026-12-20.

## 17. Review log

Role review of the first draft, 2026-12-06, seven roles: buyer, maintainer,
SRE, security and UX accepted with changes; newcomer accepted with changes;
red team rejected. Findings grouped by root cause:

1. **The verifier trusted what the candidate and the author reported**
   (security, red team: blockers; buyer: blocker on quorum enforcement). The
   verifier now measures the image hash, sends a challenge and digests the
   output itself against recordings in its own image; the decision lives only in
   the verifier's ledger; boot options come from the accepted generation;
   scenario `liar` added. Sections 6.5, 6.6, 10, 11, 12.
2. **The threat model claimed more than the machine can give** (security,
   red team, buyer). Malicious generations became a non-goal, stated once in
   section 10, with ADR-2 naming the price. Sections 4, 10, 15.
3. **Liveness came from the timer interrupt** (all of SRE, security, red team,
   buyer, maintainer). Progress is now counted by the round loop; full rings and
   machine commands have deadlines; scenario `wedge` added; "silence" renamed to
   "absence" (UX). Sections 6.4, 6.6, 12.
4. **No single writer for the round and the candidate; decisions could split**
   (SRE, security, red team). Round derived from ledgers; one writer per field;
   the verifier's ledger decides; scenarios `split`, `author-dies-mid-round`.
   Sections 6.4, 6.5, 11.
5. **No versions or epochs** (buyer, SRE). Protocol version and epoch in every
   message, ring reset on start, version policy in section 9; scenarios
   `restart-same-slot`, `unknown-version`.
6. **Feelings that change the partner had no message** (maintainer). `FEEL`
   messages; scenario `wound`. Section 6.4.
7. **Abuse between instances** (security). Sender binding to the ring owner,
   unique names, depth limit 64 with a guard page, per-peer quotas, structured
   machine commands, `amae-mk` permissions, agent isolation, pinned CI kernels.
   Sections 6.3, 6.4, 6.6, 6.8, 10.
8. **Tests could be satisfied without the property** (red team, maintainer).
   Golden recordings and limits are gate files, `make test-bare` reads the same
   recordings, exclusions are tied to the six constructs and a minimum count,
   the libc check uses symbols, `numcheck` has a mutation test, `loss` uses the
   production `stop`, the gate's verify command includes the new targets.
   Sections 8, 12.
9. **Exit codes, harness and console** (UX, red team, SRE). Exit record on
   COM4, `-no-reboot` and a timeout, a machine log on COM3 with slot prefixes,
   a spinlock and a rate limit. Sections 6.3, 6.7.
10. **CLI and docs** (UX, newcomer, maintainer). Options anywhere and
    `--help`, the full manual transcript with `objcopy` and the debug-exit
    parameters, prerequisites and the build image, the real `cat` path and
    line, the next step in the error, Russian docs in the plan, glossary
    entries, contextual words listed in the reference, `far` renamed to
    `elsewhere` because "far apart" already means distance. Sections 2, 5, 6.1,
    9, 14.
11. **`runtime/amae.c` consumers** (SRE, maintainer). The file stays as a unity
    file, so DDC and every script keep their command. Section 6.2.
12. **History over ivshmem was more than needed** (maintainer). Replaced with
    `amae.runs=N`; alternative 5. Section 6.3.
13. **Scope deviations needing the owner's word** (buyer, maintainer, UX):
    `world "NAME"` on bare (ADR-4) and the new implementation under hosted
    (section 9). Recorded here and reported to the owner.
14. **Trust had no effect** (buyer, maintainer). Low trust moves authorship and
    widens the self-test; novelty is defined as an image differing from its
    parent; scenario `untrusted-author`. Section 6.5.
15. **PR size** (maintainer). Risk 7.

The merge script was not run on these reviews; findings were grouped by hand
from the seven reports, each claim about the code checked against the
repository (the 14 `soul machine` declarations, the `cat` line, the
`runtime/amae.c` consumers, the `wound` code path, the QEMU monitor's lack of a
per-CPU halt).

Control pass, 2026-12-06, the roles that raised blockers (buyer, security, red
team). Buyer and security accepted with changes; red team rejected with two
blockers. Resolved in this revision:

16. **Trust handed the deciding vote to the distrusted kernel; roles depended on
    local state** (red team blocker, security). Roles are now a pure function of
    the round number; low trust skips the author's round, recorded in the
    ledger. Section 6.5; scenario `untrusted-author`.
17. **A slow verifier could keep after the author restored** (red team blocker).
    Round deadlines on the shared clock; `kept` only before the deadline,
    `expired` after; the author restores only after `rejected`, `expired` or the
    deadline plus one absence period. Section 6.5; scenario `late-verifier`.
18. **Recorded golden output could pass the self-test** (security, red team).
    Self-test programs compute from the challenge, the verifier runs them
    itself; golden programs chosen by the challenge. Section 6.5; scenario
    `replay-output`.
19. **Stray writes and lasting loss** (buyer, security). Per-round self-checks,
    repair rounds, quarantine with one repair per circle and renewal paused
    while a slot is quarantined. Section 6.5; scenarios `stray-write`,
    `verifier-dies-permanently`, `quarantine-then-repair`.
20. **When the image is hashed; ring resets with one writer; ledger wrap and
    survival; per-slot archive areas; layout versions** (security, red team,
    buyer). `measured` state before `start`; each writer resets its own ring;
    64-bit round counter; ledgers copied on boot; one archive area per slot;
    append-only layout. Sections 6.4, 6.6, 9.
21. **Boot options frozen forever; `amae.runs` broke the equality check**
    (buyer, red team). Equality except `amae.runs`; `amae.absence` and
    `amae.config.*` may change with a generation, listed in its archive entry.
    Section 6.5.
22. **Harnesses not gated; shallow checkout broke the golden diff** (red team).
    Harnesses join CODEOWNERS, branch protection requires code-owner review and
    the checks, the diff uses full history and `--diff-filter=MD`. Section 12.
23. **The loss test needed a hook or bypassed the guard** (red team). `loss` and
    `wedge` patch the verifier's round loop through QEMU's gdbstub; the guard is
    tested separately. Section 12.
24. **Novelty bought with one byte** (red team). Novelty is a new self-test
    program that passes. Section 6.5.
25. **`prepare` and the absence period; who builds in `llm` mode; CI kernels and
    the PR's runtime** (buyer, security, red team). Machine commands run while
    rounds continue; the agent builds as its own user; bare replay kernels are
    built from the PR in the same job. Sections 6.4, 6.6, 10.

Decisions the owner is asked to confirm (reported 2026-12-06): `world "NAME"`
reads the kernel command line on bare (ADR-4); the hosted platform gets the new
formatter and `endure` unwinding, proven identical by the golden runs (section
9); a generation written to subvert the protocol is outside what renewal
defends, because without a hypervisor nothing confines a kernel (section 4,
ADR-2).
