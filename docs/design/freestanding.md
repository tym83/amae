---
title: Run Amae without an operating system, on bare hardware and as a WebAssembly module
status: accepted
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

# Run Amae without an operating system, on bare hardware and as a WebAssembly module

## 1. Summary

Amae programs today run only as ordinary processes on Linux or macOS. This
design lets the same programs run where there is no operating system and no C
library underneath: on bare x86-64 hardware booted by a minimal kernel, and as
a WebAssembly module that any kernel able to run WebAssembly can host. It also
lets souls that live in different kernels of one machine write each other
letters, wound and thank each other, and agree on things together. The first
user is a research operating system in which three kernels, written from
scratch in Lisp, Amae and C and built in entirely different ways, share one x86
machine and rewrite each other in turn. The three kernels have no user space,
no C library and no language in common, so the protocol that decides whether a
kernel lives runs in each of them as the same WebAssembly module, compiled from
Amae. The relationships between the kernels (consent, trust, scars,
forgiveness, the lineage of generations) are what Amae already expresses; the
operating system project defines the renewal policy itself, and this design
gives it a language that runs inside its kernels.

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
- **Wasm platform**: the runtime and a compiled program built for `wasm32` as
  a WebAssembly 1.0 module that a kernel's engine runs; it talks to the kernel
  only through the imports and events of 6.3a.
- **Event**: one thing the host hands to a wasm module in a call of
  `amae_step`: a letter, a fired timer, an answer, a change of a neighbour's
  presence, or the start.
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
- **Instance**: one running copy of an Amae program in one kernel or slot. Each
  start of an instance has an **epoch**.
- **IPI** (inter-processor interrupt): an interrupt one CPU sends to another
  through the local APIC. In the bare test kernel it wakes a neighbour that has
  mail, and the INIT IPI stops a CPU.
- **Ring**: a single-producer single-consumer circular buffer in shared memory,
  one per direction of every pair of instances.
- **Elsewhere soul**: a soul declared as living in another instance
  (`soul vera is elsewhere`).
- **Absence**: the state of an instance that has made no progress for the
  absence period; its souls are treated as gone. The word is chosen so as not to
  collide with `wait for silence`, which already means "nobody can move".
- **Generation**: one kernel image with its lineage: the generation it was
  written from, its author, and the hash of its bytes. The operating system
  keeps the lineage; Amae reads and writes its records through `ask machine`.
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

1. The same runtime source builds for three platforms: hosted, bare and wasm.
   On hosted, every golden program gives byte-identical output, errors and exit
   codes, with glibc and with musl (the container image), and `make bootstrap`
   and `make ddc` stay green.
2. On bare, every golden program that does not need an operating system
   compiles, runs in QEMU from a Multiboot image, and its output, error output
   and exit code are byte-identical to the same recordings, on both recorded
   runs.
3. On wasm, the same eligible golden programs compile to a `wasm32` module
   that imports only the functions of the `amae` interface (6.3a), run in a
   reference host, and give byte-identical output, error output and exit code,
   on both recorded runs.
4. A program that uses a construct needing an operating system fails to
   compile for bare or wasm with a message naming the line, the construct and
   what to do instead.
5. Souls in different instances exchange letters through the platform's letter
   calls; consent, togetherness and the feelings that touch the partner
   (`wound`, `thank`, `apologize`, `leave`) work between them with the same
   meaning as in one program, and an instance that stops or hangs is treated
   as absent after a bounded time. This is proven with three bare instances on
   different CPUs of one QEMU machine, linked by shared-memory rings and IPIs,
   and with three wasm instances in the reference host.
6. `ask machine` gives an Amae program the host's commands for the lineage and
   the slots (read and write a lineage record, stop and start a slot), so that
   the operating system's renewal protocol can be written in Amae. A test
   program drives a circle of three slots in the reference host and in the
   bare QEMU machine, with a bad generation that is rolled back.

Non-goals:

- Running the compiler itself on bare or wasm. The compiler stays hosted and
  cross-compiles programs.
- `hear world`, `ask world`, `listen to world` and files on bare and wasm. A
  kernel has no shell and no file system at this level; the kernel offers its
  own commands through `ask machine` (section 6.5).
- The renewal policy: who writes, who verifies, when a generation is kept,
  trust and repair. It belongs to the operating system's design (its section
  6.18), which writes it in Amae on top of this design.
- The letter format inside the operating system's rings and the machine
  hand-over code. The operating system defines them; Amae binds to them
  through the platform calls of 6.4.
- Protection against a malicious generation. Kernels that share physical
  memory in ring 0 can overwrite each other; section 10 states this limit
  once.
- Device drivers, a file system or a network stack written in Amae.
- Other architectures than x86-64 for bare, other boot protocols than
  Multiboot 1, `wasm64`, and more than three instances in the tests.

## 5. User stories

1. As the author of the self-modifying OS, I write the kernels' protocol in
   Amae, compile it to one WebAssembly module and run it unchanged in three
   kernels with three different engines, so that the decision whether a kernel
   lives is a readable program.
2. As a language maintainer, I change the runtime and run `make test` and
   `make test-bare` and `make test-wasm`; they prove that hosted, bare and wasm
   say the same, byte for byte.
3. As a kernel developer, I write a program in which `vera` lives in another
   kernel; `send vera "ready"`, `wound vera` and `together with vera … apart …
   end` behave as in one program, and a kernel that stops or hangs makes my soul
   go `apart` instead of waiting forever.
4. As a kernel developer, I embed the module in my engine, provide seven
   imports and feed events, and can snapshot or move the module between any
   two calls, because it keeps no stack between them.
5. As a newcomer, I read `README.md` or `README.ru.md` and `docs/reference.md`
   or `docs/reference.ru.md`, build and boot `hello` on bare, run it as a
   module in the reference host, and learn which statements are not available
   there and why.

## 6. Proposal

### 6.0 How it fits together

```
 one x86 machine, three kernels written from scratch
 ┌──── graph kernel (Lisp) ────┐ ┌─ relations kernel (Amae) ┐ ┌─── time kernel (C) ───┐
 │ WAMR                        │ │ interpreter in Amae      │ │ wasm3                 │
 │  └ protocol.wasm (Amae)     │ │  └ protocol.wasm (Amae)  │ │  └ protocol.wasm      │
 │     imports: letter_send,   │ │                          │ │                       │
 │     timer_set, console,     │ │                          │ │                       │
 │     lineage_*, slot_*,      │ │                          │ │                       │
 └──────────────┬──────────────┘ └────────────┬─────────────┘ └───────────┬───────────┘
                └──────── letters in the operating system's rings ─────────┘

 for Amae's own tests: three bare instances in one QEMU machine (rings + IPIs),
 or three wasm instances in the reference hosts
```

### 6.1 What the user sees

Prerequisites for bare, in addition to a C compiler and make: an x86-64 Linux
host (or the `x86_64-linux-gnu` cross toolchain), `objcopy` from binutils, and
`qemu-system-x86_64`. On Ubuntu they come from the packages
`build-essential`, `binutils`, `qemu-system-x86` and `python3`. CI and the
workshop-cluster pod install these packages directly instead of pulling a
separate build image, because the distribution packages are pinned by the
runner image and a second image would be one more artefact to publish and
keep in step; the README lists the packages.

```
$ bin/tc examples/hello.amae --platform=bare -o hello.o
$ make bare PROG=examples/hello.amae          # build/bare/hello.mb, a Multiboot image
$ bin/run-bare examples/hello.amae            # boots it in QEMU
hello, world
$ echo $?
0
```

`make run-bare` connects COM1 to the terminal's standard output and COM2 to
its standard error, passes `ARGS=` to the program's command line, and prints
the program's exit code; GNU make cannot pass any code but 0 and 2 through, so
`bin/run-bare PROG [ARGS...]` does the same and exits with the program's own
code, 0 to 255. Golden programs whose recording is a compile error are checked
on bare by compiling them for bare and comparing the error and its exit code
with the recording. By hand the same steps are:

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

For wasm the prerequisites are `clang` and `wasm-ld` with the WebAssembly
target (LLVM 17 or later), wabt for the module checks, and CMake for the WAMR
host; `make` builds both reference hosts from pinned sources, and the
build image carries all of it:

```
$ bin/tc examples/hello.amae --platform=wasm -o hello.wasm
$ make run-wasm PROG=examples/hello.amae          # runs it in the wasm3 host
hello, world
$ make run-wasm PROG=examples/hello.amae HOST=wamr
hello, world
```

The same constructs are rejected for wasm, with `the wasm platform` in the
message, and the same next step.

New words, available on both platforms and contextual rather than reserved:

```
soul vera is elsewhere           a soul that lives in another instance
ask machine c into x             a command to the kernel that runs it (6.5)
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

The runtime is split into the language core, shared libraries and three platform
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
  correct rounding; `floor`; `fmod`), and, in PR 1 only, `jmp.S` (setjmp and
  longjmp for x86-64 and arm64), which PR 2 removes together with every
  `longjmp` (ADR-5).
- `runtime/hosted.c`: the platform layer over libc and POSIX, with everything
  that needs an operating system (`ask world`, `listen to world`, files, SIGTERM,
  the history file, the machine file of 6.4).
- `runtime/bare/`: the platform layer for a kernel and the minimal Multiboot
  test kernel.
- `runtime/wasm/`: the platform layer over the imports of 6.3a and the exports
  `amae_init`, `amae_alloc` and `amae_step` (PR 2).
- `runtime/amae.c` stays as a unity file that includes the core, the libraries
  and `hosted.c`. Every current consumer keeps working unchanged: `bin/tc`,
  the Makefile, `tests/golden.sh`, `tests/test_amae.py`, `tools/make_golden.py`,
  the Dockerfile, and `tools/ddc.amae`, whose build command is part of what DDC
  compares. The core objects are the same source in both builds.

The platform interface (`runtime/platform.h`); PR 1 adds the first block, PR 2
reshapes it for events, PR 3 adds letters and PR 4 the machine:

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
/* stage 1, the world's life on the platform */
void     pf_start(World *w, int argc, char **argv);  /* arguments, history, runs */
void     pf_end_world(World *w);                     /* records the run at the end */
void     pf_await_world(World *w, double seconds);   /* hosted: wait for a world line */
int      pf_world_line(World *w, Value *line);       /* hosted: read one world line */
uint64_t pf_entropy(void);                           /* seed for chance */
/* PR 2: events. The loop itself lives in runtime/core.h (amae_world_start,
   amae_world_event), which platforms call; these are what they provide. */
int      pf_timer_set(uint64_t deadline_ns);         /* replaces pf_wait */
void     pf_finish(int code);                        /* replaces pf_exit; returns */
_Noreturn void pf_out_of_memory(void);               /* exit 1, halt, or trap */
/* PR 3 */
int      pf_letter_send(int instance, const void *msg, size_t n);  /* 0 when full */
/* PR 4 */
int      pf_machine(uint32_t request_id, const char *json, size_t n);  /* answer comes as an event */
```

In PR 1 `endure` keeps its meaning by unwinding with `amae_longjmp` to the
frame of the soul's attempt. From PR 2 on, errors poison the world on every
platform (6.3a, ADR-5), with the same meaning. PR 1 was already under way when
the wasm platform was added, so its `jmp.S` and `pf_wait`/`pf_exit` live for
one pull request; reordering would have discarded more finished work than it
saves.

### 6.3 The bare platform and its test kernel

`runtime/bare/` contains:

- `boot.S`: the Multiboot 1 header and a 32-bit entry that builds page tables
  identity-mapping the first 4 GiB, with 4 KiB pages around the stack so that
  the page below each instance's 256 KiB stack is unmapped as a guard; enables
  long mode, SSE and the FPU; and calls `bare_main` with the Multiboot
  information.
- `serial.c`: COM1 carries what souls say, COM2 what they complain about (the
  same bytes as stderr on hosted), COM3 the log of the machine, COM4 the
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
  and then 1, and a loader passes the number of times the generation has run,
  which it reads from the lineage. Nothing is printed when it is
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


### 6.3a The wasm platform

The operating system's three kernels run WebAssembly with three different
engines: WAMR's classic interpreter in the graph kernel, which is written in
Lisp, an interpreter written in Amae in the relations kernel, and wasm3 in the
time kernel, which is written in C. A module therefore uses only WebAssembly 1.0 (MVP)
plus bulk memory and mutable globals, and nothing else: no sign-extension or
saturating conversion operators, no reference types, no threads, no exception
handling, no SIMD and no multi-value results. These limits also keep execution
deterministic, so that the kernel that replays its journal gets the same
result.

**Build.** `bin/tc --platform=wasm prog.amae -o prog.wasm` compiles the program
to C as for bare, then compiles it with the core, `runtime/lib` and
`runtime/wasm/` using `clang --target=wasm32-unknown-unknown -mcpu=mvp
-mbulk-memory -mmutable-globals -ffreestanding -nostdlib`. `-mcpu=mvp` matters:
without it clang's default CPU turns on sign-extension, saturating conversions
and reference types, which a strict MVP interpreter rejects at load time. The
link uses `wasm-ld --no-entry --stack-first -z stack-size=262144` and exports
exactly the symbols below; `--stack-first` puts the C stack at the bottom of
memory, so an overflow traps below address 0 instead of running into data.
Helpers that clang would take from compiler-rt (128-bit multiplication behind
the runtime's overflow checks, for example) come from `runtime/lib/builtins.c`,
so the module imports nothing from `env`.

Conversions whose result C leaves undefined are made explicit in the core: a
decimal too large for a whole number converts the way x86-64 hosted does
today (to the smallest 64-bit integer), on every platform, so `1e20` truncated
to whole periods prints the same everywhere.

**Checks of the module.** `tests/test_wasm_interface.py` builds every eligible
golden program and checks each module three ways. `wasm-validate` from wabt runs
with every post-MVP feature disabled except bulk memory and mutable globals, so
it judges the instructions themselves, not the `target_features` section, which
the build writes about itself and a strip can remove. A scan of the code section
fails on the opcodes of sign extension (`0xC0`–`0xC4`) and of saturating
conversions (`0xFC 0x00`–`0x07`). The import and export sections must hold
exactly the lists below, with exactly these signatures, and the module must
have exactly one mutable global, the stack pointer. Mutation fixtures (a module
with one `i32.extend8_s`, one with `target_features` stripped, one with an extra
import from `env`) must fail the test.

**Event model.** A module may move from one kernel to another while it runs,
and a call stack cannot be carried between different engines. Between two calls
the module therefore has no live stack: everything it knows lies in its linear
memory. The stack pointer is back at its initial value after every call, so a
snapshot is the memory's bytes and its size in pages, nothing more. Hosts
cannot read the stack pointer, which is not exported, so the module checks it
itself. Each export is a frameless wrapper written in WebAssembly assembly
(`runtime/wasm/entry.s`): it reads `__stack_pointer`, which must equal the
linker's `__stack_high`, calls the C function, reads it again, and returns
error code 3 (stack drift) when either reading differs. Because the wrapper
has no frame, the readings measure the pointer itself and not a function's own
frame. Fixtures built at
`-O0` and `-O2` show that a normal run never reports drift and that a variant
leaking stack in one call always does. What the host itself still owes the module (timers it has armed, machine
requests it has not answered, letters it has not delivered) is written next to
the snapshot and restored with it. The module exports:

| export | meaning |
|---|---|
| `memory` | the linear memory |
| `amae_init() -> i32` | prepares the module's memory; 0 or an error code |
| `amae_alloc(len: i32) -> i32` | returns a buffer in linear memory where the kernel places the next event |
| `amae_step(ptr: i32, len: i32) -> i32` | handles one event and runs rounds; returns 0 when every soul waits for an event, 1 when the round budget ran out and there is more to do, 256 + exit code when the program has ended, or an error code (2 to 255) |

The round budget comes with the start event (default 10,000 rounds per call;
each kernel chooses it so that one call on its engine lasts at most a quarter
of the absence period, because a module that stays inside one call longer is
reported absent),
so a soul that loops without waiting still returns control to the kernel, which
can snapshot or move the module and then call `amae_step` with a `continue`
event.

Every event carries its time, which is the only clock the module has: the
kernel's monotonic time, or on the deterministic kernel the logical time of its
journal. The kinds:

| event | carries |
|---|---|
| `start` | interface version, arguments, run count, round budget, memory limit in pages, absence period (the operating system passes its own, 5 s; the reference hosts default to 2 s), a 64-bit seed for everything the language draws by chance, the wall-clock time at start, and `name=value` pairs (`AMAE_CLOCK`, `AMAE_FATE`, `AMAE_DETERMINISTIC`, and the values `world "NAME"` reads) |
| `letter` | the sending instance and the payload |
| `space` | an instance whose ring has room again after `letter_send` returned 0 |
| `timer` | the deadline that fired |
| `answer` | the request id and the answer of a machine request |
| `presence` | an instance and whether it is now absent or back |
| `continue` | nothing; resumes after a call that returned 1 |

`now` is the wall-clock time at start plus the time elapsed since the start
event, or `AMAE_CLOCK` when it is given, as on hosted. Nothing else is random
and nothing reads a clock, so a journal of events determines the run.

The module imports only these functions from the module `amae`, and every one
returns at once:

| import | meaning |
|---|---|
| `letter_send(to: i32, kind: i32, ptr: i32, len: i32) -> i32` | sends a letter of `kind` 1 (Amae) to instance `to`, at most 4 KiB of opaque bytes; 1 when sent, 0 when the ring is full (a `space` event follows), negative on error |
| `timer_set(deadline_ns: i64) -> i32` | asks for a `timer` event at the deadline |
| `lineage_read(req: i32, gen: i32) -> i32` | requests the lineage record of generation `gen`; it arrives in an `answer` event |
| `lineage_write(req: i32, ptr: i32, len: i32) -> i32` | requests that a lineage record be appended |
| `slot_stop(req: i32, slot: i32) -> i32` | requests that a slot be stopped through the machine hand-over code |
| `slot_start(req: i32, slot: i32, gen: i32) -> i32` | requests that a generation be started in a slot |
| `console(stream: i32, ptr: i32, len: i32)` | stream 1 is what souls say, 2 what they complain about, 3 the log |

Memory grows with `memory.grow` up to the limit carried in the start event;
the module refuses to grow past it even where the engine would allow more, so
a module moved to another kernel, or a journal replayed there, runs out of
memory at the same point. When growth is
refused, the runtime writes `amae: out of memory` to stream 2 and executes
`unreachable`; a host that sees this trap right after that line reports exit
code 1, as hosted does, and treats any other trap as a fault of the module.

**The runtime under events.** The runtime already keeps every soul's state on
the heap: the compiled code of a unit is a `step` function that performs one
instruction of one soul, and the round loop calls it. Under events the loop
becomes reentrant. The core exposes it in `runtime/core.h` (what platforms
call: `amae_world_start`, `amae_world_event`), separate from
`runtime/platform.h` (what platforms provide). Hosted feeds it the same events
plus three of its own, a line from the world, the end of the world's input and
SIGTERM, so `hear world` and `listen to world` no longer poll inside a step.

Souls now wait in two ways. A soul waits *inward* when only another soul of the
same instance can end its wait, and *outward* when an event can (a letter from
an elsewhere soul, a presence change, a timer, a machine answer, a line from
the world). Silence and deadlock keep their meaning and count only inward
waits: when no soul can move and none waits outward, souls at `wait for
silence` advance, and if there are none, the program laments and exits with 2,
exactly as today. When no soul can move but some wait outward, the call returns
0 and the instance waits for the next event. A program without elsewhere souls
or world input behaves exactly as before.

**Errors without `setjmp`.** WebAssembly 1.0 cannot unwind a stack, so
`t_fail` cannot `longjmp`. From PR 2 on, errors poison the world on every
platform (ADR-5): `t_fail` keeps the first error and returns; every runtime
entry point returns a neutral value and does nothing once the world is
poisoned; the soul's attempt checks the poison after the `step` function
returns and handles `endure` and unendured errors as it did after a `longjmp`.
Inside the runtime, code after a failure must not run on, because today it
relies on `t_fail` never returning. Four rules make that hold. Every `t_fail`
site is followed at once by a `return` of a neutral value in the same block.
Helpers that return a pointer or an index (`resolve`, `item`, `known`, the
JSON reader) return a failure their callers check before using the result, so
nothing dereferences a NULL or reads past a buffer, and the JSON depth guard
still stops the recursion. No state of the world changes after a failure:
every function the runtime offers, those in `runtime/core.h` that platforms
call and those in `runtime/amae.h` that generated code calls (`t_let`, `t_set`,
`t_say` and every other), begins with a poison check, so a step such as
`return t_let(w, s, slot, e(w, s));` stores nothing when `e` failed;
and every call into generated code from the runtime (`ins->a`, `ins->target`,
the sender's expression evaluated during a transfer, and the others) and every
call to a function that can reach `t_fail` is followed by a poison check before
anything is written, so a failed expression never becomes a letter, a heard
value, a relationship change or another soul's step, and the attempt reports
the line where the error happened while `endure` matches the right handler.
Finally, the poison has a clear owner: the attempt clears it once `endure` has
handled the error or the error has been reported, and the two places that
discard errors today, the lament's target lookup and the anxious soul's quiet
probe, save the poison, clear it, run, and restore what they saved, so a
discarded error never reaches the next soul. Event handlers outside any soul's
attempt (decoding a letter, a machine answer or a line from the world) do the
same: a failure there drops the event, counts it as a dropped message and
leaves the world as it was. Functions that take no world (`t_int`, `t_str`,
`t_cstr`, `t_dec`, `t_truthy`, `t_not`, `t_and`, `t_or`, `t_pc`) are pure and
cannot fail; they are the only exemption from the poison check, listed by name
in the source check. `_Noreturn` is removed from
`t_fail` and `not_json`.
Generated code does not change, so the seed in `boot/tc.c`, `make bootstrap`
and `make ddc` keep working unchanged in PR 2. The three `setjmp` calls of the
runtime (the attempt, the lament's target lookup and the anxious soul's quiet
probe) and the trap that `live()` installs at the program entry without a
`setjmp` (a failure outside any attempt jumps to an uninitialised buffer
today) become checks of the poison, and `jmp.S` is
removed. Out of memory stays the one error that stops the program at once:
hosted exits with 1 as today, bare halts after its exit record, wasm traps as
described above.

**Reference hosts.** For tests, `tests/wasm/host-wasm3/` (C, wasm3 pinned by
commit) and `tests/wasm/host-wamr/` (C, WAMR's classic interpreter pinned by
commit; CMake joins the prerequisites and the build image) load a module, provide
the imports, feed it events, write streams 1 and 2 to stdout and stderr and
exit with the program's code. They run with the smallest call-stack depth and
limits every kernel engine must provide by the operating system's contract (a
call depth of at least 1,024 and a value stack of at least 64 KiB, and the
memory limit from the start event), set exactly there rather than at the
engines' own maxima and kept in `tests/limits.json` (a gate file), so a deep
value that would trap in a kernel traps in the test. The third kernel's engine, an
interpreter written in Amae for the relations kernel, joins as a third host as
soon as it exists; until then the bulk memory, memory growth and call tests of the official
WebAssembly test suite (`bulk.wast`, `memory_copy.wast`, `memory_fill.wast`,
`memory_grow.wast`, `call.wast`), and later the operating system's own set in
its `shared/wasm/`, run in every host. They also have a mode in which
`letter_send` returns 0 for the first N calls to each peer. `make test-wasm`:

- runs every eligible golden program in both hosts, twice with run counts 0
  and 1, and compares with the same recordings as `make test`;
- runs each of them once more with a snapshot after every call: the host writes
  the memory and its page count to a file and exits, and a process of the other
  host restores it into a fresh instance and handles the next event, so the
  engines alternate on every step;
- records the event journal of a run whose clock is jittered real time, and
  replays it in both hosts with time taken only from the journal and with
  different engine memory limits; the output must be identical, and a journal
  with one changed byte in a letter or in the seed must give a different
  output.

### 6.4 Elsewhere souls: messages between instances

**Transport.** The runtime hands every message to the platform and gets
messages back from it; it never touches rings itself. The platform layer has
`pf_letter_send(instance, bytes, len)` and delivers incoming messages and
changes of a neighbour's presence as events to the round loop of 6.3a. Each
platform provides the transport its host has:

- On wasm, `pf_letter_send` is the import `letter_send` with kind 1, and
  messages and presence changes arrive as events of `amae_step`. The host
  decides when a neighbour is absent (in the operating system, from its pulse)
  and tells the module with a presence event.
- On bare, the test kernel keeps a shared region whose address every instance
  learns from its boot information: a header with the layout version, a
  directory per instance (names of its souls, at most 64 of 32 bytes), a
  progress counter per instance, and for each ordered pair (i, j) a ring of 64
  KiB written only by i and read only by j. Writing copies the message into the
  ring, publishes the new head with a release store and sends IPI vector
  `0xF1` to the receiver's CPU; the interrupt handler only sets a flag, and the
  platform drains the rings with acquire loads before each round.
- On hosted, the same region is a file mapped with `mmap` (`AMAE_MACHINE=/path`,
  created with `O_CREAT|O_EXCL|O_NOFOLLOW`, mode 0600, refused if another user
  owns it), and the wake-up is a futex on Linux and a pipe on macOS.
  `bin/amae-machine 3 prog.amae` starts three hosted instances over one file,
  so the letter scenarios run quickly in CI.

The operating system frames Amae's messages in its own rings with its own
header (`shared/spec.md` of that project); the payload is the message below,
at most 4 KiB.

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

**Validation.** The reader drops and counts a message whose length, kind,
version or sequence is wrong, whose sender soul is not registered by the
instance it came from, or whose receiver is not one of its own souls. A name
already registered by another slot cannot be registered again; the later slot
gets an error at its start. Letter values are decoded with a depth limit of 64.
Dropped messages are reported on the log stream (COM3 on bare, stream 3 on
wasm) at most once per second per peer, with
the number suppressed since the last report.

**Epochs.** Every instance gets a new epoch when it is started. On bare and
hosted the starter resets the instance's outgoing rings, and every other
writer resets its own ring to that instance when it sees the new epoch, so each
ring keeps one writer. A reader that sees a new epoch from a sender resets the expected sequence, and forgets the elsewhere souls of the old epoch: they are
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
alone as a decision that matters to a third party; a decision that matters
beyond the pair is recorded in one place that both read, such as the lineage
through `ask machine` (6.5).

**Progress and absence.** On bare and hosted the platform counts progress:
it increments the instance's counter at the start of every round, each time a
call of the loop returns, and each time its idle wait wakes up while no call is
running. A soul that computes for a long time without waiting runs many rounds,
so a busy instance counts; only a runtime stuck inside one round stops
counting. While idle, the
platform arms a heartbeat timer at a quarter of the absence period in addition
to any deadline the program asked for (the APIC timer on bare, a timeout on the
futex or pipe on hosted), so an instance whose souls wait for a letter that
never comes still wakes and counts. An instance whose
souls all wait for a letter therefore keeps counting while it sleeps, and an
instance whose core is stuck inside one call stops counting, even if
interrupts still arrive. An instance whose counter has not changed for the
absence period (default 2 s, boot option `amae.absence=MS`, environment
`AMAE_ABSENCE` on hosted) is absent; on wasm the host reports absence with a
`presence` event. On bare the counter is incremented in the idle loop after
`hlt` returns, never in the timer's interrupt handler, so a core spinning with
interrupts enabled does not count. The reference hosts apply the same rule to
modules: a module that returned and waits for an event is present, and a module
that has stayed inside one call of `amae_step` for longer than the absence
period is absent, which the host reports to the other instances. To make that
observable, the reference hosts run each instance in its own process, joined
by a small broker over Unix sockets that carries letters, `space` and
`presence` events between them; a watchdog thread in each host process
measures how long the current call has lasted and tells the broker, which
sends the `presence` event while the stuck call is still running. The souls of an absent instance are gone for the purposes of
togetherness, letters and waiting: a statement waiting for one of them fails
with `vera is absent`, which `endure` can catch. When `letter_send` reports a
full ring, the soul waits outward for the `space` event, and fails with `vera
does not read` after the absence period, so a reader that is alive but no
longer drains cannot hold the writer. The reader keeps at most 1,024 unread
letters and 1 MiB of letter values per elsewhere soul; beyond that it stops
taking from that sender, so the pressure reaches the writer instead of
exhausting the reader's memory.

### 6.5 The machine: lineage and slots

`ask machine c into x` gives an Amae program the commands of the kernel it runs
in. A command is JSON with a parser that rejects unknown or extra fields; the
answer arrives as an event, so the asking soul waits like a soul at `receive`,
with a deadline after which the statement fails with a catchable error.

| command | platform call | answer |
|---|---|---|
| `{"do":"lineage","gen":g}` | `lineage_read` | the lineage record of generation `g` as JSON |
| `{"do":"record", ...}` | `lineage_write` | the number of the record written |
| `{"do":"stop","slot":s}` | `slot_stop` | `stopped`, or the error |
| `{"do":"start","slot":s,"gen":g}` | `slot_start` | `started`, or the error |

What these calls do, who may make them and how the operating system decides
whether a generation lives is defined by the operating system (its design,
sections 6.4 and 6.18). On bare, the test kernel implements the same calls over
an archive of generations in its shared region and over INIT and SIPI
interrupts, so that a test program can drive a circle of three slots in QEMU;
the reference hosts of 6.3a implement them by swapping the module that an
instance runs; on hosted, `bin/amae-machine` plays the kernel over the machine
file and answers on the instance's wake-up pipe.

The test program `tests/machine/circle.amae` shows the shape: three instances
rebuild each other in turn by recorded generations, the verifier soul keeps or
rejects through `consent` and `together … apart`, and a bad generation is
stopped and the previous one started again. The renewal policy of the operating
system replaces it in that project.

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
   and musl) and every eligible one on bare and on wasm in both reference
   hosts. Test: `make test`, `make test-bare`, `make test-wasm`, the musl job.
2. **Decimal correctness.** `num.c` agrees with glibc's `%.*g` loop and
   `strtod` on 10,000,000 random doubles and every boundary case (subnormals,
   powers of two and ten, halfway cases). Test: `build/numcheck`, whose
   reference side calls libc in a separate file.
3. **Letter latency.** Between two instances in QEMU (TCG) the 99th percentile
   over 10,000 letters stays under 200 ms on a CI runner. Test: scenario
   `letters`.
4. **Bounded wait on a stopped or hung neighbour.** `together` goes `apart`
   within the absence period plus 500 ms. Tests: scenarios `loss` and `wedge`.
5. **Replay.** A wasm run fed the same journal of events gives the same output
   byte for byte, in either reference host. Test: the replay step of `make
   test-wasm`.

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
compiler learns `elsewhere` (PR 3) and `ask machine` (PR 4) through the
seed first, in words the previous generation understands, followed by `make
seed`; each stage's PR shows `make bootstrap` and `make ddc` green.

The message format between instances is versioned from the start. An
instance drops a message with a version it does not speak and reports it on
the log stream; raising the version is a two-step change, first speaking both,
then using the new one, as the operating system's design requires of all its
letters. The wasm interface (exports, imports, event layout) carries a version
in the start event, and a host refuses a module whose version it does not know.

## 10. Security

Trust boundary: between instances, and on wasm between the module and its
host. Each instance is assumed faulty, never malicious (non-goal). The
defences address faults:

- Readers validate every message: length, kind, version and sequence; the
  sender must be registered by the instance it came from, a name cannot be
  registered twice, and letter values are decoded with a depth limit of 64 on a
  stack with a guard page (bare) or within the module's memory limit (wasm).
- Per-peer quotas bound the memory a neighbour can make an instance keep.
- On bare and hosted each ring has one writer, and a corrupted header makes the
  reader treat the writer as absent instead of crashing.
- A wasm module imports seven functions and nothing else; CI checks the import
  and export sections, so the module cannot reach anything the kernel did not
  hand it. It reads no clock but the time of its events and draws chance only from the seed
  of the start event.
- `ask machine` commands are parsed strictly; what a kernel allows each
  command to do is the operating system's decision.
- On hosted, the machine file is private to its user.

The limit, stated once: instances that share physical memory in ring 0 can
overwrite each other, and a kernel's engine can do anything to its module. A
generation written to subvert its neighbours is outside what this design
defends.

## 11. Operational readiness

Signals are on the log stream (COM3 on bare, stream 3 on wasm, stderr lines
prefixed with the instance on hosted).

| failure | behaviour |
|---|---|
| neighbour stops or hangs | after the absence period its souls are gone; waiting statements fail with `vera is absent`, catchable by `endure` |
| ring full | writer fails with `vera does not read` after the absence period |
| malformed or spoofed message | dropped, counted, reported at most once per second per peer |
| machine command does not answer | catchable error at its deadline |
| memory of an instance exhausted, or `memory.grow` refused | "out of memory" on the error stream, exit code 1 |
| wasm host does not know the interface version | refuses the module at start |

Enabling: nothing changes for existing users; the new platforms are used only
when `--platform=bare` or `--platform=wasm` is given.

## 12. Test plan

| behaviour | level | test | passes when |
|---|---|---|---|
| hosted unchanged (story 2) | unit | `make test`, `make bootstrap`, `make ddc`, Python tests, and `make test` inside the alpine build stage | byte-identical; on pull requests CI fetches the full history and runs `git diff --no-renames --diff-filter=MDT --exit-code origin/main...HEAD -- tests/golden`, so recordings may be added but never changed, moved, replaced by links or removed; a CI self-test renames a golden directory and a recording in a scratch commit and expects the check to fail |
| SIGTERM on hosted | unit | `tests/test_amae.py`: program listening to the world gets SIGTERM | exit 0, no child left |
| decimals | unit | `build/numcheck` | 10M random + boundary values agree with libc; a planted one-ulp change in `num.c` makes it fail |
| formatter | unit | `tests/test_fmt.py`, cases generated from every format string in `runtime/` | agrees with libc |
| bare golden (stories 1, 2) | QEMU | `make test-bare`: each eligible golden program booted twice (`amae.runs=0`, `amae.runs=1`), reading the same `tests/golden` files as `make test` | COM1, COM2 and COM4 exit code equal the recording for both runs |
| exclusions (goal 4) | compiler | `tests/test_reject.py` over the one list `tests/excluded`, for bare and for wasm | each excluded program contains one of the six constructs of 6.3 and is rejected with the full message naming its platform; the eligible sets of bare and wasm are equal, and their size is at least the number in `tests/limits.json` |
| elsewhere errors | compiler + hosted | `meet`, `tell`, `hear`, `confide`, `give heart`, `note … of` with an elsewhere soul, named directly and through a variable | the compile error and the catchable run-time error of 6.1 |
| undefined conversions | all three | golden case printing `1e20` truncated to whole periods | identical on hosted, bare and wasm |
| exit codes | QEMU | programs ending with `goodbye with` 0, 1, 127, 128, 255 | decoded exactly |
| CLI (story 5) | unit | `tests/test_tc_cli.py` | options before and after the source, `--help`, unknown option exits 64 with an Amae usage line |
| allocator | unit | hosted build of `alloc.c` against a model | no overlap, coalescing, exhaustion returns NULL |
| letters (story 3) | hosted + QEMU | scenario `letters` | 10,000 letters in order, none lost, p99 within limit |
| feelings across instances | hosted + QEMU | scenario `wound`: wound, apologize, thank, leave between instances | trust and scars on both sides equal the same program run in one process |
| consent and together | hosted + QEMU | scenarios `accept`, `refuse` | both sides print the same decision |
| hung neighbour | hosted + QEMU | scenario `wedge`: the harness writes `sti; jmp .` over one instance's loop through the gdbstub (hosted: `SIGSTOP` of the loop thread only) so interrupts keep arriving | its partner goes `apart` within the absence period plus 500 ms |
| stopped neighbour | QEMU | scenario `loss`: the gdbstub writes `cli; hlt` over one instance | its partner goes `apart` within the same limit |
| hung module | wasm | scenario `wedge` for wasm: a module loops inside one call with the round budget switched off | its partner receives an absent `presence` event and goes `apart` |
| busy neighbour | hosted + QEMU + wasm, including the slowest reference engine | scenario `busy-peer`: vera computes without waiting for three absence periods while ana waits at `receive from vera` | no `vera is absent` |
| idle neighbour | hosted + QEMU + wasm | scenario `idle-peer`: vera waits at `receive from` an elsewhere soul that never writes, with no timer armed, while ana waits three absence periods at `receive from vera` | no `vera is absent` |
| split ending | hosted | scenario `split`: the harness delays the last `DONE` past the absence period | each side reports what it saw; the program records the decision in the lineage, and both read the same record |
| full ring | hosted + wasm | scenario `flood` with the hosts' mode in which `letter_send` returns 0 for the first N calls | the writer waits for `space`, nothing is lost; with a reader that never drains, `vera does not read` after the absence period |
| silence and deadlock with elsewhere souls | hosted + wasm | scenarios `silence-with-elsewhere` and `deadlock-with-elsewhere` | outward waits are neither silence nor deadlock; a purely local deadlock still laments and exits 2 |
| epochs | QEMU + wasm | scenario `restart-same-slot`: one instance restarted twice | first letters of the new epoch accepted, nothing stale applied |
| versions | hosted + wasm | a message with an unknown version; a start event with an unknown interface version | the message is dropped and logged; the host refuses the module |
| garbage, spoofing, flood | hosted + wasm | scenarios `garbage` (including a letter with truncated JSON), `spoof`, `flood`, `deep-json` | messages dropped and counted; the next soul's step and stdout unchanged; receiver memory bounded; no crash |
| wasm golden (stories 1, 2) | wasm | `make test-wasm`: each eligible golden program in the wasm3 and the WAMR host, twice with run counts 0 and 1, at the kernels' smallest stack depth and memory limit | stdout, stderr and exit code equal the recordings |
| module checks | wasm | `tests/test_wasm_interface.py`: `wasm-validate` with post-MVP features disabled, an opcode scan, the import and export sections and signatures, the count of mutable globals | as in 6.3a; the three mutation fixtures fail |
| no stack between events (story 4) | wasm | every eligible golden program once more with a snapshot to a file after every call and the next call in a new process of the other host; a program that grows memory past its initial size | output identical to an uninterrupted run; the snapshot grows; one flipped byte in a snapshot changes the output |
| replay | wasm | a journal recorded with jittered real time, replayed with time only from the journal in both hosts | identical output; one changed byte in a letter or the seed changes it |
| chance and clock | hosted + wasm | golden cases printing fate values for a fixed seed, and `now` under `AMAE_CLOCK` | identical on both platforms |
| round budget | wasm | a program that loops without waiting, with the default budget and with a budget of 7 | `amae_step` returns 1 within each budget, and `continue` resumes it |
| timers | wasm + QEMU | a program that waits a number of seconds and is woken by a timer event | the order of output equals hosted |
| out of memory | wasm | a list-growing program with a memory limit of two pages | stream 2 ends with `amae: out of memory`, the host reports exit code 1 |
| deep values | wasm | scenario `deep-json` and the deepest golden values at the smallest engine stack | identical output in both hosts, no trap |
| poisoned errors | hosted | `tests/test_poison_sites.py` and the injection test of ADR-5 under AddressSanitizer and UndefinedBehaviorSanitizer, with its mutation fixture | every `t_fail` site returns at once with no further output; the digest of the whole world (every soul's memory, letters, relationships, `pc`, unit and frames) after the failure equals the digest the current `setjmp` runtime leaves at the same site; `let x be 1/0` then `say x` inside `endure` leaves the error in the handler's slot, `pc` at the handler and stdout empty; deep JSON stops at the guard; a failure forced in an anxious soul's quiet probe changes neither the next soul's step nor the output |
| no `longjmp` | build | `nm -u` on hosted, bare and wasm objects | none of the `setjmp`/`longjmp` symbols of ADR-5 |
| world input on events | hosted | golden programs with input, the SIGTERM test, and `listen to world` interleaved with a timer | unchanged output; SIGTERM exits 0 with no child left |
| letters between wasm instances | wasm | three instances in the reference host run `letters`, `wound`, `accept`, `refuse` with presence events | as for bare |
| `ask machine` | hosted + QEMU + wasm | `tests/machine/circle.amae`: three slots rebuilt in turn by recorded generations, one bad generation stopped and the previous one started | lineage records and the log equal the expected ones on every platform |
| machine deadline | hosted + wasm | scenario `machine-slow-answer`: the answer arrives after the deadline | the asking statement fails with a catchable error; the late answer is dropped |
| test plan coverage | build | `tests/test_design_names.py` extracts every scenario and test named in sections 4 to 11 and the ADRs | each appears in this table |
| docs (story 5) | review | newcomer role follows README and reference in the build image with the network off | builds and boots `hello` on bare and runs it in both wasm hosts |

CI runs on `ubuntu-24.04` with QEMU from the distribution under TCG, in
separate jobs for hosted, numbers, bare, wasm and the letter scenarios, and the
hosted letter scenarios also run on `macos-14` for the pipe wake-up. `make
test-bare`, `make test-wasm` and `make test-machine` join `make test` as required checks and in
`verify.command` of `.agent-proof.yaml`, whose `enforcement` becomes `blocking`. `tests/golden/`, `tests/limits.json`,
`tests/excluded`, and the harnesses that compare (`tests/*.sh`,
`tests/test_*.py`, `tests/bare/`, `tests/wasm/` with both hosts and their pins,
`tests/machine/`, `bin/amae-machine`), the export list of `runtime/wasm/`, the
`Makefile` and `.github/` become gate
files, listed in CODEOWNERS and in `tests/gate-files`. Two mechanical checks
protect them, both required by branch protection with `enforce_admins` on, so
that the owner's own merges wait for them too:

- The job `gate-files` runs in a separate workflow triggered by
  `pull_request_target`, so GitHub takes its definition from the base branch,
  not from the pull request; it checks out no code of the pull request and
  reads only the list of changed files and the labels through the API. It
  compares the files changed by the pull request with
  `tests/gate-files` read from the base branch. If any gate file changed, it
  passes only while the pull request carries the label `gate-approved`, which
  only accounts with write access (the owner) can set; the workflow removes the
  label on every new push, so an approval covers exactly the commits it saw.
  Since `.github/` is a gate file, a pull request that edits a workflow needs
  the same approval, and the edited workflow cannot replace `gate-files`,
  whose definition comes from the base branch. A fixture pull request that
  turns the test workflow green unconditionally is opened once at rollout and
  must stay blocked by `gate-files`.
- The test jobs run the harnesses of the base branch, checked out into a
  separate directory, on the build outputs of the pull request, and call the
  scripts directly instead of through the pull request's `Makefile` targets;
  the modules, kernels and binaries under test are compiled in a separate
  checkout of the pull request from which `tests/golden/` has been removed, so
  a compiler cannot read the recordings and embed them; the reference hosts
  are built from the base branch too, once they exist
  there (the pull request that introduces them is covered by the label alone).
  A self-test in CI applies fixtures that turn `test-bare` into `@true`, make
  `tests/golden.sh` exit 0, make the wasm3 host print the recording without
  loading the module, and make `bin/tc` embed a recording in what it compiles,
  and expects each job to fail.

A design-conformance pass by the owner's agent reviews gate changes before the
label is set; the label, not the review, is what the check enforces.

## 13. Risks

Pre-mortem: it is March 2027 and the work failed. Why?

1. **The formatter differs from glibc on a rare value.** It is used on hosted
   too, so `make test` shows it first; `numcheck` covers ten million values.
2. **TCG timing makes the limits flaky.** Limits are pinned in one gate file at
   values measured on CI runners with a margin; a flaky test is fixed in code,
   never retried.
3. **An engine behaves differently from the others** (WAMR, wasm3 and the
   relations kernel's interpreter in Amae). The module uses only MVP with bulk memory
   and mutable globals, both reference hosts run every golden program, and the
   snapshot test moves a running module between engines.
4. **The seed cannot learn `elsewhere` and `ask machine`** because the compiler
   fades in long loops as its tables grow. Teach the seed in words it knows,
   `recall` names in loops, add the words before `compiler.amae` uses them.
5. **The split breaks the operator branches** (`feat/full-*`). The split keeps
   `runtime/amae.c` as a unity file and moves code without changing behaviour;
   operator branches rebase on it and run CI before merge.
6. **Errors by flag miss a check somewhere**, so a failed call continues with a
   sentinel value. Every golden program with an error path runs on all three
   platforms, and a test injects a failure into every runtime function that can
   fail and asserts that the step returns at once.
7. **Pull requests exceed the project's 400-line limit.** The owner asked for one
   pull request per stage; the limit is advisory, and each PR's description
   lists its parts in review order.

## 14. Rollout plan

Four pull requests, each merged after green CI:

1. `feat/freestanding-1`: the runtime split with the unity file, `runtime/lib`,
   the platform layer, the bare platform and test kernel, `--platform=bare` and
   the CLI changes, `make bare`, `make run-bare`, `make test-bare`, the musl
   job, docs for the bare platform in README and reference (EN and RU).
2. `feat/freestanding-wasm`: errors by flag on every platform (ADR-5), the
   event-driven round loop (ADR-6), `--platform=wasm`, the reference hosts on
   wasm3 and WAMR, `make test-wasm` with journal replay, the import and export
   check, docs. The operating system's milestone 1 waits for this one, so it
   comes right after the first.
3. `feat/freestanding-2`: elsewhere souls (taught to the seed first), the
   letter protocol over `letter_send` and letter events, the bare rings with
   IPIs and SMP start of three instances in one QEMU, three instances in the
   reference hosts, the letter scenarios, docs on letters between kernels.
4. `feat/freestanding-3`: `ask machine` (taught to the seed first) over the
   lineage and slot calls, the bare test kernel's archive and slot control,
   `tests/machine/circle.amae` with a bad generation, docs.

The CI of section 12 runs the harnesses of the base branch, but the base of
PR 1 has none, because PR 1 introduces them. For PR 1 alone the jobs fall back
to the harnesses of the pull request itself when the base branch has no
`tests/ci/run.py`, and the change needs the `gate-approved` label like any
other change to gate files; the pod logs of the full run go into the pull
request. From PR 2 on the base branch carries the harnesses, and the fallback
never applies again, which a CI self-test checks by running the job on a base
that has them and a pull request that deletes them.

Rollback: each PR is reverted as a whole; hosted output stays byte-identical
throughout, so a revert loses only the new platform or feature.

## 15. Decisions

### ADR-1: Own formatter and number conversion on both platforms

Decision: the core never calls libc for formatting or number conversion, on
either platform. Consequence: numeric code to own; in return the platforms
cannot drift. Confirmation: `tests/test_no_libc_core.py` checks undefined
symbols of the core and lib objects and the absence of platform `#if`; the
bare link uses `-nostdlib`; `numcheck` compares with libc.

### ADR-2: Superseded — the operating system writes its own kernels

The first version of this design chose the multikernel patches for Linux over
Jailhouse. On 2026-12-06 the operating system dropped Linux and writes three
kernels from scratch, so the choice no longer arises; the protocol reaches
those kernels as a WebAssembly module (ADR-6).

### ADR-3: Messages with local rounds

Decision: instances exchange messages and keep their own rounds, with no global
scheduler; a decision that matters beyond a pair is recorded in one place both
read (the lineage). Confirmation: scenarios `wedge` and `split`.

### ADR-4: `world "NAME"` reads the boot command line on bare

Context: the brief lists "world" among the constructs that need an operating
system. `hear world`, `ask world` and `listen to world` do, and are rejected.
`world "NAME"` only reads a named value, and a kernel has one source of named
values: its command line. Decision: keep it, reading the command line, so that
a kernel's protocol can be configured without recompiling. Confirmation:
`tests/test_bare_reject.py` asserts that `world "NAME"` compiles for bare, and a
bare golden case reads a value from `-append`. On wasm the same values come as
`name=value` pairs of the start event, so the 13 golden programs that use
`world "NAME"` stay eligible there too.

### ADR-5: Errors poison the world instead of `longjmp`, on every platform

Context: the operating system runs the protocol on WebAssembly 1.0 engines,
which cannot unwind a stack, and a module must be able to move between engines
between two events. Options: Binaryen's Asyncify to emulate `longjmp` (larger
and slower code, a build tool more, and a hidden stack in memory); an error
path for wasm only (two behaviours to keep identical); a check after every call
in generated code (about 57,000 call sites across the golden programs, a change
to code generation and therefore to the seed and DDC); or poison: once an
error is recorded, every runtime entry point returns a neutral value without
effect, and the attempt checks after the step. Decision: poison on every
platform, so one error path is tested by every golden program on hosted, bare
and wasm, and generated code, the seed and DDC stay as they are (generated
code never calls `t_fail`; each generated case is a single call into the
runtime). The cost lies in the runtime: the 68 `t_fail` sites, the helpers
that return pointers and every function of `runtime/amae.h` change by the four
rules of 6.3a, because a read that
runs on after a failure does not trap on wasm. Confirmation:
`tests/test_poison_sites.py` checks that every `t_fail` call in `runtime/core`
is followed by a `return` in the same block, that every function declared in
`runtime/core.h` and `runtime/amae.h` begins with a poison check, that every call into generated
code and every call to a function that can fail is followed by a poison check,
and that `_Noreturn` marks neither `t_fail` nor `not_json`; an injection test runs a test-only build in which
`t_fail` sites are numbered and the site chosen by `AMAE_FAIL_AT=n` fails,
under AddressSanitizer and UndefinedBehaviorSanitizer, forces every site in
turn and asserts that the step returns with no further output and with the
digest of the whole world after the failure equal to the one a reference build
of the current `setjmp` runtime leaves at the same site, includes JSON nested
past depth
1,000, and has a mutation fixture that deletes one `return` and must fail; `nm -u` on the hosted objects shows no
`setjmp`, `_setjmp`, `sigsetjmp`, `__sigsetjmp`, `longjmp`, `_longjmp`,
`siglongjmp` or `__longjmp_chk`; the golden tests on all three platforms.

### ADR-6: Events, not a blocking loop, as the module's interface

Context: the kernels snapshot and move the module between steps, and their
engines differ. A blocking `amae_run` would hold a stack across waits.
Decision: `amae_step` handles one event and returns when every soul waits or
its round budget is spent; time and chance arrive only in events. Confirmation:
the journal replay and alternating-engine snapshot runs of `make test-wasm`,
and the module checks.

## 16. Open questions

None blocking. Deferred:

- The ring header and the letter framing of the operating system
  (`shared/spec.md` of that project), expected after its milestone 0. Until
  then a letter's payload is the JSON of 6.4 and the framing belongs to the
  host. Owner: the operating system project; Amae binds to it in PR 3.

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

Second control pass, 2026-12-06, red team: rejected with two blockers. Resolved
in this revision:

26. **Trust as the skip rule never fired or always fired** (red team blocker).
    Runtime trust starts afresh with an epoch, and `wound` lowers the
    receiver's trust, not the sender's. The skip rule now reads standing from
    the ledger: an author rejected in its last authored round loses exactly its
    next turn. Feelings stay in the log and the runtime, without deciding.
    Section 6.5; scenario `untrusted-author` without injected values.
27. **Two writers on one decision; restore on `undecided`** (red team blocker,
    major on the candidate's slot entry). The decision is a compare-and-swap
    on the round's decision cell; the author never touches the candidate and
    only swaps an open cell to `expired` after the deadline; the verifier is
    the only writer of the candidate and checks the cell before every block.
    The residual window of one 64 KiB block is covered by measuring before
    start. Sections 6.4, 6.5, 6.6, 11; scenarios `late-verifier-window`,
    `absent-then-back`, `verifier-stalls-then-resumes`,
    `author-stalls-then-resumes`, `rogue-author`.
28. **Two definitions of the current round** (red team). The current round is
    the smallest round whose cell is not final. Section 6.5; round function
    unit test.
29. **Repair rounds broke the role function; ledgers could not agree** (red
    team). Repair is a round whose candidate is broken, under the same roles;
    rounds with a broken author or verifier end in one absence period; history
    comes from the cells and neighbours' ledgers and no decision reads beyond
    16 rounds. Section 6.5; scenarios `repair-roles`, `ledger-history`.
30. **The challenge on the command line contradicted check 5; novelty was
    free** (red team). The challenge comes as a letter and the self-tests are
    rituals compiled into the image; novelty decides nothing. Section 6.5;
    scenario `trivial-novelty`.
31. **The golden diff let renames and links through** (red team).
    `--no-renames --diff-filter=MDT` with a CI self-test. Section 12.
32. **Code-owner review by the only maintainer** (red team). Required checks
    with `enforce_admins`, `enforcement: blocking`, the remaining gap stated
    once. Section 12.
33. **The loss scenario did not test the deadline path** (red team). Its pass
    criterion now does. Section 12.

Third control pass, 2026-12-06, red team: rejected with one blocker; previous
blockers recorded as resolved. Resolved in this revision:

34. **Nobody could start a round whose verifier was gone** (red team blocker).
    The author may move an unopened cell straight to `abandoned` when the
    verifier is absent, broken or quarantined. Sections 6.5, 6.6, 11; scenario
    `next-verifier-dead`.
35. **Every rebuilt candidate counted as broken** (red team). Absence of a
    candidate during its own round is judged by the verifier's checks and
    counts again once the round is final. Section 6.5; `make test-renewal`
    asserts a clean circle.
36. **The restore after rejection ran outside the open cell** (red team). The
    state `restoring` keeps the round from ending until the restore is done;
    the author's expiry stops the candidate. Sections 6.5, 6.6; scenario
    `reject-then-stall`.
37. **A cell reused after 16 rounds could revive a stale command** (red team).
    Commands and swaps are bound to the round number and candidate. Sections
    6.5, 6.6; scenario `stale-load-wrap`.
38. **Gate files ran from the pull request** (red team). Required job
    `gate-files` with an owner label reset on every push; harnesses from the
    base branch; replay kernels pinned by source and reproducible builds.
    Sections 6.6, 12.
39. **Standing undefined for most outcomes** (red team). `bad` only for a
    rejected own proposal; table-driven unit test. Section 6.5.
40. **`prepare` ran against the round limit** (red team). Preparing happens
    before the round, the verifier waits for the proposal, the round limit for
    Linux is 30 minutes. Sections 6.5, 6.6.

Fourth control pass, 2026-12-06, red team: rejected with one blocker; items
36, 37, 39 and 40 recorded as resolved. Resolved in this revision:

41. **Renewal stalled when two slots could not act** (red team blocker). A
    repair restores an already kept generation and needs one healthy slot; any
    healthy slot abandons a round that cannot take place; an expiry before
    `load` leaves the candidate unbroken; a broken slot refuses to act and its
    transitions are undone. Section 6.5; scenario `verifier-dies-after-load`
    and an exhaustive round-function test.
42. **The author stopped the candidate before its swap** (red team). Swap
    first, stop only if it won. Section 6.5; scenario `expire-vs-keep-race`.
43. **A late start ran an unkept generation** (red team). The candidate checks
    the cell of the round that started it before acting and treats itself as
    broken afterwards. Section 6.5; scenario `late-start-window`.
44. **Preparing ahead on a stale parent cost the author its turn** (red team).
    Preparing starts once the previous round on that candidate is final; a
    stale parent counts as no proposal. Section 6.5; scenario
    `prepare-ahead-stale-parent`.
45. **`gate-files` ran from the pull request's workflow** (red team). It runs
    under `pull_request_target` from the base branch without PR code. Section
    12.

Rescoping, 2026-12-06 evening. The operating system dropped Linux; its three
kernels are written from scratch and run the protocol as a WebAssembly module.
The renewal protocol that items 16–45 reviewed (decision cells, standing,
repair rounds, deadlines) moved to the operating system's design (its section
6.18), together with its open findings, and sections 6.5–6.8, 10, 11 and 12 of
this design were cut back to what Amae provides: the platforms, letters
between instances and `ask machine` over the lineage and slot calls. The wasm
platform (6.3a), ADR-5 and ADR-6 were added from the interface agreed with that
project.

Review of the wasm revision, 2026-12-06: maintainer accepted with changes (one
blocker), red team rejected (four blockers). Resolved here:

46. **The build was not MVP and the check read the build's own claim** (red
    team blockers, maintainer). `-mcpu=mvp`, `wasm-validate` with features
    disabled, an opcode scan, mutation fixtures, builtins without `env`
    imports, explicit conversions with a golden case. Section 6.3a.
47. **Reference hosts were not gated** (red team blocker). `tests/wasm/` and the
    export list are gate files, hosts come from the base branch, a cheating
    host fixture. Section 12.
48. **Time outside the journal** (red team blocker, maintainer). `now_ns` is
    gone; every event carries its time, the start event the wall-clock base,
    the seed and the `AMAE_*` and `world "NAME"` values. Sections 6.3a, ADR-4,
    ADR-6.
49. **Idle instances counted as absent** (maintainer blocker). The platform
    counts progress on every return and every idle wake-up. Section 6.4;
    scenario `idle-peer`.
50. **The error-flag refactor** (maintainer, red team). Poison instead of
    checks in generated code, so the seed and DDC stay; injection test with
    sanitizers and a mutation; symbol check; out of memory as the one stop.
    Section 6.3a, ADR-5.
51. **Snapshots, budget, full rings, silence** (red team, maintainer). Memory
    only, one mutable global, cross-process alternation; a round budget with
    `continue`; a `space` event; inward and outward waits. Sections 6.3a, 6.4.
52. **Machine calls both synchronous and event-based** (maintainer). Imports
    take a request id and return at once; answers are events. Sections 6.3a,
    6.5.
53. **Test plan gaps, eligibility, stack limits, prerequisites** (both). One
    exclusion list for bare and wasm, smallest engine limits in the hosts,
    CMake and wabt as prerequisites, missing rows added, a check that every
    named scenario is in the table. Sections 6.1, 12.
54. **PR order** (maintainer). PR 1 was already far along, so it stays; its
    `jmp.S` lives for one pull request. Section 6.2.

Control pass of the wasm revision, 2026-12-06: red team accepted with changes,
all four earlier blockers resolved; maintainer rejected with two blockers.
Resolved here:

55. **Code after `t_fail` ran on** (maintainer blocker). Return at every site,
    failures from pointer helpers, no change of `pc`, `unit` or frames,
    `_Noreturn` removed; a source check and a site-numbered injection build.
    Section 6.3a, ADR-5.
56. **An idle instance never woke** (maintainer blocker). A heartbeat timer at
    a quarter of the absence period while idle. Section 6.4.
57. **The third engine was never run; the memory limit escaped the journal; a
    compiler could embed recordings; the stack pointer could not be asserted**
    (red team). Engine limits per engine in a gate file and a conformance set
    until the third engine exists; the memory limit in the start event; builds
    without `tests/golden/`; the module checks its own stack pointer and the
    host saves its pending state with the snapshot. Sections 6.3a, 12.

58. **State changed after a failure inside a generated expression; the poison
    had no owner; wasm absence was undefined; the stack check compared frames
    of different functions** (maintainer, second control pass). No world state
    changes after a failure, with checks after every call into generated code;
    the attempt, the lament and the quiet probe own the poison; the reference
    hosts' absence rule and a wasm wedge scenario; the stack pointer read
    directly. Sections 6.3a, 6.4, 12, ADR-5.

59. **Generated steps still wrote after a failed expression; the digest asked
    for more than the old runtime gives; the stack check still compared frames;
    reference hosts could not see a stuck call** (maintainer, third control
    pass). Poison checks at the start of every function in `runtime/amae.h`;
    the digest compared with the `setjmp` runtime at the same site; frameless
    assembly wrappers compared with `__stack_high`; one process per instance
    with a broker and a watchdog. Sections 6.3a, 6.4, 12, ADR-5.

60. **Engines changed** (operating system project, 2026-12-06): Rust and Zig
    are out; the graph kernel is written in Lisp and runs WAMR, and the third
    kernel is written in Amae. The reference hosts are wasm3 and WAMR.

61. **Poison during event handling; busy instances looked absent; the pure
    functions; the program entry** (maintainer, fourth control pass, accepted
    with changes). Event handlers own the poison and drop the event; progress
    counts every round and the wasm budget is sized by time; the pure
    functions are named as the only exemption; the entry trap is listed.
    Sections 6.3a, 6.4, 12.

The design is accepted on 2026-12-06: the last control passes of both roles
that raised blockers (red team, maintainer) ended with accept-with-changes, and
those changes are made above.

Decisions confirmed by the owner on 2026-12-06: `world "NAME"` stays, reading
the kernel command line on bare and the start event on wasm (ADR-4); the hosted
platform takes the new formatter and the poisoned error path, proven identical
by the golden runs (section 9); a generation written to subvert its neighbours
stays outside the threat model, because the operating system is an
experiment (section 10).
