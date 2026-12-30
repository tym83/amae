# Questions: Amae benchmarks

1. A string cannot hold the byte 0, and `write` and `say` write bytes as
   hexadecimal, so no Amae program can write the binary P4 bitmap that
   mandelbrot asks for. Options: (a) add a raw binary write to the language;
   (b) have the program write the bitmap as hexadecimal and let the runner
   decode it before the byte-for-byte comparison. [chosen] (b): the brief asks
   for benchmarks, not language changes, and (a) would change what `write`
   does with bytes today.

2. The Benchmarks Game retired thread-ring and chameneos-redux; their
   programs are no longer in the current source archive. The sources used
   come from the mirror of the old CVS tree,
   https://github.com/Byron/benchmarksgame-cvs-mirror (bench/threadring,
   bench/chameneosredux). There is no Lua program for either. [chosen] C, Go
   and Python 3 only for those two.

3. Distance between two souls starts counting from the older soul's birth,
   not from their first meeting: the first `meet` adds one unit of distance
   for every 50 steps the soul had lived before it (runtime/core/runtime.c,
   `settle` with `contact` still 0). A soul that worked for a long time and
   then meets a new soul is therefore far from it at once, and words between
   them are slow. The reference says distance grows "for every 50 of its own
   steps without a word, a letter or a meeting"; before the first meeting
   there was no relationship. Fixing it changes recorded behaviour, so it is
   left as found. [chosen] The benchmarks court their workers while the
   leader is young (binarytrees brings its growers before it builds a tree).

4. Love overflowed. Every stretch two close souls spend together adds
   1 + love / 5, so love multiplies and passes 2^63 after about seven
   thousand answered words; it then turned negative, words started waiting
   for the distance again and the program slowed down without end. n-body
   above about 1,200 steps and chameneos-redux above 4,000 meetings never
   finished. Options: (a) leave the runtime as it is and run those two
   benchmarks below the overflow, at sizes that take well under a second;
   (b) stop love at a ceiling. [chosen] (b), as a separate commit
   (fix(runtime)): love stops at 10^15. This changes behaviour on purpose,
   but only for programs that reached the overflow, whose results were
   undefined; every existing golden recording is unchanged and one is
   added (tests/golden/love-ceiling). docs/reference.md says so.

5. On hosted, bare and wasm a soul keeps every letter it has read: `receive`
   marks a letter read and leaves it in the soul's list, which is compacted
   only when the kernel's letters to other instances are on
   (runtime/core/runtime.c, `t_receive`, `away_compact`). Each `receive`
   looks through all of them, so reading n letters takes time proportional
   to n squared and memory proportional to n: 10,000 letters 0.04 s,
   20,000 0.17 s, 40,000 0.63 s. [chosen] Left as found; the costs measure
   letters at those three sizes, and no benchmark uses letters.
