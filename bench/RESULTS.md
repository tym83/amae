# Results

All the numbers below were measured on 30 December 2026 between 03:50 and
04:40 UTC by `bench/run.py` and `bench/costs.py`. The raw samples are in
[results/](results/): one file per benchmark, `startup.json` and `costs.json`.
Every figure is the median of five runs.

## The machine

The runs took place in a container on a shared server of the workshop
cluster:

| | |
|---|---|
| Processor | AMD EPYC 9454, 96 logical CPUs on the host |
| Limits of the container | 8 CPUs (cgroup `cpu.max` 800000/100000), 10 GiB of memory |
| Kernel | Linux 6.18.18 (Talos) |
| Load average of the host during the runs | between 11 and 49 |
| C | gcc 13.3.0, `-O2` |
| Go | go1.22.2 |
| Python | CPython 3.12.3 |
| Lua | Lua 5.4.6 |
| Amae | commit `bccb3e6` for the benchmarks, `c003047` for the costs |

Other tenants used the server at the same time, so differences of a few per
cent between runs mean nothing. Every Amae soul runs on one processor, and so
do the single-threaded reference programs. The programs for thread-ring and
chameneos-redux use threads or goroutines, and Go's binary-trees uses
goroutines, so for them the processor time and the wall time differ.

## Starting an empty program

The fast programs finish in a few milliseconds, and part of that is starting
the process. An empty program costs:

| Amae | C | Go | Python 3 | Lua |
|---:|---:|---:|---:|---:|
| 2.1 ms | 2.1 ms | 3.1 ms | 11.4 ms | 1.8 ms |

At the sizes used here the C and Go programs for n-body finish in 4 to 5 ms,
so most of their time is this start-up, and the multiples for n-body are
larger than the work alone would give.

## The benchmarks

The first column of sizes gives `n` of each benchmark: the steps of
n-body, the size of the matrix in spectral-norm and of the permutations in
fannkuch-redux, the depth of the trees, the width of the picture, the length
of the generated sequence, the passes of the token round the ring and the
meetings of the chameneos. Every output was compared with the C program's
output of the same size and matched it; for chameneos-redux, whose meetings
depend on scheduling in every language, the structure and the totals were
compared. The source size counts an Amae program together with the files it
learns (`measure.amae`, `closeness.amae`).

| Benchmark | n | Language | Program | Wall, s | CPU, s | Peak RSS, MiB | Source, gz bytes | Amae / it, wall | Amae / it, CPU |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| nbody | 20000 | amae | nbody.amae | 9.908 | 9.905 | 1.6 | 2270 |  |  |
| nbody | 20000 | c | gcc #1 | 0.004 | 0.003 | 1.6 | 1166 | 2752x | 2913x |
| nbody | 20000 | go | go #1 | 0.005 | 0.004 | 1.5 | 1305 | 2154x | 2416x |
| nbody | 20000 | python3 | python3 #1 | 0.092 | 0.091 | 8.4 | 1176 | 107x | 109x |
| nbody | 20000 | lua | lua #1 | 0.036 | 0.035 | 2.4 | 1198 | 278x | 279x |
| spectralnorm | 1000 | amae | spectralnorm.amae | 15.205 | 15.203 | 1.6 | 1546 |  |  |
| spectralnorm | 1000 | c | gcc #8 | 0.055 | 0.054 | 1.6 | 378 | 277x | 280x |
| spectralnorm | 1000 | go | go #1 | 0.130 | 0.130 | 2.3 | 407 | 117x | 117x |
| spectralnorm | 1000 | python3 | python3 #8 | 6.484 | 6.484 | 9.2 | 318 | 2.3x | 2.3x |
| spectralnorm | 1000 | lua | lua #1 | 1.658 | 1.658 | 2.3 | 325 | 9.2x | 9.2x |
| fannkuchredux | 9 | amae | fannkuchredux.amae | 4.015 | 4.014 | 1.6 | 1065 |  |  |
| fannkuchredux | 9 | c | gcc #1 | 0.020 | 0.020 | 1.6 | 504 | 201x | 203x |
| fannkuchredux | 9 | go | go #8 | 0.019 | 0.020 | 1.5 | 486 | 207x | 205x |
| fannkuchredux | 9 | python3 | python3 #6 | 0.291 | 0.291 | 8.5 | 380 | 14x | 14x |
| fannkuchredux | 9 | lua | lua #1 | 0.133 | 0.133 | 2.3 | 455 | 30x | 30x |
| binarytrees | 16 | amae | binarytrees.amae | 11.727 | 11.726 | 65.3 | 857 |  |  |
| binarytrees | 16 | c | gcc #1 | 0.212 | 0.211 | 9.0 | 650 | 55x | 55x |
| binarytrees | 16 | go | go #1 | 1.801 | 13.385 | 9.8 | 474 | 6.5x | 0.9x |
| binarytrees | 16 | python3 | python3 #2 | 1.281 | 1.281 | 16.8 | 333 | 9.2x | 9.2x |
| binarytrees | 16 | lua | lua #2 | 1.502 | 1.502 | 38.3 | 409 | 7.8x | 7.8x |
| mandelbrot | 600 | amae | mandelbrot.amae | 8.915 | 8.914 | 1.5 | 863 |  |  |
| mandelbrot | 600 | c | gcc #8 | 0.025 | 0.025 | 1.6 | 398 | 354x | 359x |
| mandelbrot | 600 | go | go #8 | 0.027 | 0.027 | 1.5 | 486 | 327x | 325x |
| mandelbrot | 600 | python3 | python3 #8 | 1.300 | 1.300 | 8.5 | 361 | 6.9x | 6.9x |
| mandelbrot | 600 | lua | lua #1 | 0.235 | 0.235 | 2.3 | 355 | 38x | 38x |
| fasta | 500000 | amae | fasta.amae | 8.193 | 8.192 | 1.6 | 838 |  |  |
| fasta | 500000 | c | gcc #1 | 0.071 | 0.071 | 1.6 | 1183 | 115x | 116x |
| fasta | 500000 | go | go #1 | 0.069 | 0.069 | 1.5 | 1031 | 118x | 119x |
| fasta | 500000 | python3 | python3 #1 | 0.617 | 0.616 | 9.3 | 787 | 13x | 13x |
| fasta | 500000 | lua | lua #2 | 0.269 | 0.269 | 2.3 | 1048 | 30x | 30x |
| threadring | 100000 | amae | threadring.amae | 9.934 | 9.926 | 3.8 | 730 |  |  |
| threadring | 100000 | c | gcc #1 | 0.750 | 0.820 | 6.8 | 478 | 13x | 12x |
| threadring | 100000 | go | go #5 | 0.106 | 0.547 | 3.0 | 397 | 93x | 18x |
| threadring | 100000 | python3 | python3 #2 | 1.125 | 1.276 | 13.0 | 285 | 8.8x | 7.8x |
| chameneosredux | 600000 | amae | chameneosredux.amae | 8.217 | 8.215 | 1.5 | 1260 |  |  |
| chameneosredux | 600000 | c | gcc #2 | 1.671 | 8.542 | 1.5 | 1650 | 4.9x | 1.0x |
| chameneosredux | 600000 | go | go #1 | 1.506 | 9.627 | 1.5 | 1158 | 5.5x | 0.9x |
| chameneosredux | 600000 | python3 | python3 #2 | 19.035 | 34.755 | 8.5 | 946 | 0.4x | 0.2x |

In processor time, Amae runs spectral-norm, fannkuch-redux, mandelbrot and
fasta 116 to 359 times slower than C and Go, 2.3 to 14 times slower than
CPython and 9 to 38 times slower than Lua. n-body is slower still, for a
reason the next section explains. binary-trees takes 55 times C's processor
time, about as much as Go's, whose collector works on several cores, and 8
to 9 times Lua's and CPython's. On the
benchmarks about meetings, the gap closes: thread-ring takes 12 times C's
processor time and 18 times Go's, and chameneos-redux takes about as much
processor time as C and Go and a quarter of CPython's. In those two
benchmarks the other languages pay for threads and locks, while Amae's souls
are what the runtime is made of. Every Amae program peaks at about 1.6 MiB
of memory, except thread-ring with its 503 souls (3.8 MiB) and binary-trees.

## Where Amae's time goes

**Square roots.** Amae has no square root, so `measure.amae` computes a
correctly rounded one digit by digit, 54 turns of a loop on the bits of the
number. One root costs 26.3 µs; a division in the same loop costs 0.31 µs
(`costs.json`, `root-root` and `root-divide`, a million of each). n-body takes
twenty roots a step. With the root replaced by its argument (which gives a
wrong answer), 5,000 steps took 0.16 s compared with 2.38 s, three runs of
each by hand in the same container, so roots are about 94 per cent of
n-body's time. spectral-norm, mandelbrot and fannkuch-redux need no roots.

**Lists.** binary-trees builds its trees out of nested lists, `[]` for a leaf
and `[left, right]` for a node, and peaks at 65 MiB of memory, compared with
C's 9 MiB and Lua's 38 MiB.

**Courting.** Before the work starts, every leader courts its workers until
their love reaches 6, because only then do words arrive at once
(`closeness.amae`). For thread-ring that means 503 pairs, and the program
with no passes of the token takes 0.25 s of the 9.9 s; for n-body with no
steps, courting five planets takes 5 ms.

## Platforms

The same Amae program can be compiled for Linux with glibc or with musl, for
WebAssembly, or for a bare machine with no operating system (`--platform`).
The table gives wall time for three programs at small sizes, because WAMR
here is WAMR's classic interpreter (`tests/wasm/build.sh` builds it with
`WAMR_BUILD_FAST_INTERP=0`). The bare image runs in QEMU without KVM, so QEMU
emulates the processor. On every platform each program printed the same
bytes.

| Program | n | glibc | musl | wasm3 | WAMR | bare, QEMU |
|---|---:|---:|---:|---:|---:|---:|
| empty | | 0.005 s | 0.002 s | 0.005 s | 0.012 s | 0.254 s |
| n-body | 20 | 0.015 s | 0.017 s | 0.273 s | 13.14 s | 0.577 s |
| fannkuch-redux | 6 | 0.008 s | 0.007 s | 0.117 s | 4.44 s | 0.392 s |
| spectral-norm | 30 | 0.022 s | 0.021 s | 0.367 s | 12.46 s | 0.503 s |

With the empty program's time subtracted on each platform, wasm3 runs these
programs 22 to 36 times slower than native code, WAMR's classic interpreter
750 to 1,430 times slower, and the bare kernel under QEMU's emulation 15 to
45 times slower.

The files for n-body are 387,720 bytes for glibc, 384,584 for musl (both
linked dynamically), 328,672 for the WebAssembly module and 317,020 for the
bare image, which carries Amae's own kernel. Peak memory was 1.5 MiB for
glibc, 3.8 MiB for wasm3, 10.6 MiB for WAMR and 56 MiB for QEMU. GNU time
reports 0 for the musl program, so that figure is missing.

## The compiler

The Amae compiler is written in Amae: `compiler.amae` is 3,592 lines, and
the C it compiles itself into is 32,039 lines (1.1 MB). The runtime it links
against is 6,564 lines of C. Building the compiler from the C seed in the
repository took 24.7 s. `make -B bootstrap`, in which the compiler compiles
itself into two more generations and checks that the two recognize each
other on every recorded program and on the compiler itself, took 64.7 s,
with 316 MiB of peak memory.

Compiling a benchmark with `bin/tc` takes 2.7 to 4.1 s, most of it gcc
compiling the generated C; gcc compiles the C reference programs in 0.05 to
0.11 s. The generated C is 1,128 lines for fasta, 3,739 lines for n-body.

## What the language's features cost

Each program in [costs/](costs/) measures one feature in a loop. The
figures are processor time per turn of the loop.

| Feature | Program | n | Per turn |
|---|---|---:|---:|
| A loop over three ordinary variables, which can fade | `fade-let` | 10,000,000 | 201 ns |
| The same loop over durable variables, which cannot | `fade-durable` | 10,000,000 | 202 ns |
| The ordinary loop with `recall` of all three every turn | `fade-recall` | 10,000,000 | 249 ns |
| A word told and its answer heard | `answered` | 1,000,000 | 694 ns |
| A word told tenderly to a soul that only listens | `tender` | 1,000,000 | 417 ns |
| A word told plainly to a soul that only listens | `pressing` | 1,000,000 | 679 ns |
| A confidence to the soul one gave one's heart to, and its answer | `confided` | 1,000,000 | 654 ns |
| A square root, digit by digit | `root` | 1,000,000 | 26.3 µs |
| A division, in the same loop | `root` | 1,000,000 | 0.31 µs |

Fading costs nothing that this measurement can see: ordinary and durable
variables run at the same speed, and keeping a variable alive with `recall`
costs about 16 ns a variable. Words told plainly and never answered frighten
the listener: every third one in a row makes it stop hearing for a while,
and such a word costs 1.6 times a tender one. Giving one's heart and
confiding adds nothing measurable to an answered conversation.

Letters cost more the more of them a soul has read, because a soul keeps
every letter it has read and looks through all of them for the next one:

| Letters sent and read | Time | Peak RSS |
|---:|---:|---:|
| 10,000 | 0.041 s | 2.3 MiB |
| 20,000 | 0.165 s | 3.0 MiB |
| 40,000 | 0.656 s | 4.6 MiB |

Doubling the letters multiplies the time by four. No benchmark uses letters.
