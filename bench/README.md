# Benchmarks

The programs of the [Computer Language Benchmarks Game] written in Amae, a
runner that measures them together with the Benchmarks Game's own programs in
C, Go, Python 3 and Lua, and the measurements of what Amae's own features
cost. The numbers are in [RESULTS.md](RESULTS.md), the raw measurements in
[results/](results/).

[Computer Language Benchmarks Game]: https://benchmarksgame-team.pages.debian.net/benchmarksgame/

## The programs

| Benchmark | Amae program | What it exercises |
|---|---|---|
| n-body | [nbody.amae](programs/nbody.amae) | decimals; five planets are five souls that tell the sky where they are |
| spectral-norm | [spectralnorm.amae](programs/spectralnorm.amae) | decimals and lists; four worker souls share the rows |
| fannkuch-redux | [fannkuchredux.amae](programs/fannkuchredux.amae) | small lists of whole numbers; four workers share the permutations |
| binary-trees | [binarytrees.amae](programs/binarytrees.amae) | allocation: trees of nested lists, a grower soul for every depth |
| mandelbrot | [mandelbrot.amae](programs/mandelbrot.amae) | decimals and bytes; four painter souls draw bands of rows |
| fasta | [fasta.amae](programs/fasta.amae) | strings; three souls hand the seed of the generator on |
| thread-ring | [threadring.amae](programs/threadring.amae) | 503 souls pass a token round a ring |
| chameneos-redux | [chameneosredux.amae](programs/chameneosredux.amae) | creatures meet in pairs at a meeting place, which is a soul |

Two small libraries are learned by the programs:
[measure.amae](programs/measure.amae) has a correctly rounded square root and
fixed-point formatting, which Amae does not have, and
[closeness.amae](programs/closeness.amae) has the courting with which a
leader and its workers become close before they work. Every program begins
with a comment that says how it maps the benchmark onto souls.

Each program follows the rules of its benchmark and computes in the same
order of operations as the reference programs, so the numbers agree to the
last bit. Three things differ from the other languages, and each is a
property of Amae:

- **Courting.** Words between two souls take as many rounds to arrive as
  the souls are apart, and they drift apart for every 50 steps without
  contact. A worker that computes for a long time between two words would
  make every word slower than the last. Words between souls whose love has
  reached 6 arrive at once, so every leader courts its workers before the
  work starts. Thread-ring without courting slows down lap after lap; see
  [showcase/strangers.amae](showcase/strangers.amae).
- **Durable state.** An ordinary variable loses a digit or a character for
  every 50 steps nobody touches it, and waiting counts. State that must
  survive a wait is declared `durable`. Without it the planets of n-body
  forget their masses; see
  [showcase/forgetful-planets.amae](showcase/forgetful-planets.amae).
- **Binary output.** A string cannot hold the byte 0, and `say` writes bytes
  as hexadecimal, so mandelbrot writes its bitmap as hex lines after the P4
  header. The runner decodes them and compares the binary file byte for byte.

## The reference programs

[reference.json](reference.json) pins every program and every expected output
by commit and SHA-256. The current benchmarks come from the source archive of
the Benchmarks Game repository at commit `40296663`; thread-ring and
chameneos-redux, which the Benchmarks Game has retired, come from the
[mirror of the old CVS tree] at commit `0077cab`. There is no Lua program for
those two. Where the Benchmarks Game has several programs for a language, the
one chosen is single-threaded where one exists, because the Amae runtime runs
every soul on one processor:

| Benchmark | C | Go | Python 3 | Lua |
|---|---|---|---|---|
| n-body | gcc #1 | go #1 | python3 #1 | lua #1 |
| spectral-norm | gcc #8 | go #1 | python3 #8 | lua #1 |
| fannkuch-redux | gcc #1 | go #8 | python3 #6 | lua #1 |
| binary-trees | gcc #1 | go #1 | python3 #2 | lua #2 |
| mandelbrot | gcc #8 | go #8 | python3 #8 | lua #1 |
| fasta | gcc #1 | go #1 | python3 #1 | lua #2 |
| thread-ring | gcc #1 (threads) | go #5 (goroutines) | python3 #2 (threads) | none |
| chameneos-redux | gcc #2 (threads) | go #1 (goroutines) | python3 #2 (threads) | none |

The program `gcc #8` of spectral-norm is the page
`spectralnorm-gcc-8.html` of the Benchmarks Game, and so on.

[mirror of the old CVS tree]: https://github.com/Byron/benchmarksgame-cvs-mirror

## Running

The benchmarks run in a Linux machine with gcc, Go, Python 3, Lua 5.4 and
GNU time; the platform comparison also needs musl-gcc, clang, wasm-ld and
QEMU (`make wasm-hosts` builds the WebAssembly engines). From the root of the
repository:

```sh
make                              # the compiler
python3 bench/run.py fetch        # the reference programs and outputs
python3 bench/run.py check        # every program at the Benchmarks Game's test size
python3 bench/run.py bench        # five runs of every program, into bench/results/
python3 bench/run.py costs        # Amae's own costs, into bench/results/costs.json
python3 bench/run.py tables       # the tables of RESULTS.md
```

`costs` takes `--only` with any of `micro`, `platforms`, `compile_times`
and `compiler` to rerun those sections and keep the rest of `costs.json`.
The `compiler` section runs `make -B`, so nothing else should build in the
same tree while it runs.

`check` compares every program, in every language, with the expected output
the Benchmarks Game publishes for its test size. `bench` runs every program
five times at the larger size listed in `reference.json`, takes the median
wall time, CPU time (user and system) and peak resident memory from
`/usr/bin/time -v`, and compares every language's output with the C
program's. Source size is measured as the Benchmarks Game measures it:
comments removed, runs of whitespace made one, then gzip at its lowest level;
an Amae program counts together with the files it learns.

Every Amae run starts with an empty run history, so every run is the
program's first life and the order of souls is the same each time.
chameneos-redux is the one benchmark whose output depends on scheduling: in
every language, which creature meets which depends on who comes first. The
runner checks everything else exactly: the complement table, the colour
lines, that no creature meets itself, the spelled totals, and that each
group's counts add up to twice the number of meetings.

The showcases are compiled with the benchmarks' libraries on the path:

```sh
AMAE_LIB=bench/programs bin/tc bench/showcase/strangers.amae -o strangers
./strangers; ./strangers lovers
AMAE_LIB=bench/programs bin/tc bench/showcase/forgetful-planets.amae -o planets
./planets 1000
```
