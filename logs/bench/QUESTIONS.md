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
