# Questions: where request 8 and reality disagree (task heap)

Each entry names the question, the option taken (closest to the request) and
where it lives. Marked **[chosen]**.

1. **A way to read without copying: keyword or runtime.** The request asks
   for "a way to read a note or a map entry without copying it"; the brief
   prefers keeping the language meaning. Sharing can be made safe, so no
   keyword is needed. **[chosen]** Kept lists and maps are shared with a
   reference count and copied on the first change through a variable
   (`keep`, `unshare`, `place_in` in `runtime/core/runtime.c`,
   `docs/design/no-copy.md`). The compiler and the seed do not change.

2. **Strings and bytes.** They have no header to hold a count, and many point
   into the scratch arena or the program's constants. **[chosen]** They are
   still copied when kept; the map that holds them is shared, which is what
   the reproducer reads.

3. **`put x into x` on the copying runtime.** The old `t_list_push` grew the
   list and incremented its length before it copied the value, so the copy
   held one item more than the list had, read from the grown array (a `0` on
   the base runtime, undefined in C). **[chosen]** The value is kept before
   the list is changed, so the new item is the list as it was. The only
   behaviour change. No recording changes: the injection test compares
   every golden program with the copying setjmp runtime, which keeps the
   bug, so the case is checked by `tests/test_shared_values.py` instead of a
   golden program.

4. **How to measure.** The operating system measured the protocol with
   wasmtime fuel; the brief allows wasm3 or the Amae interpreter's fuel.
   **[chosen]** The fuel of `amae-wasm` (lib/wasm.amae), one unit per wasm
   instruction, on the reproducer `tests/heap/note-map.amae`. The numbers are
   for the reproducer, not the protocol's 130 million, which came from a
   lineage of nine records copied whole.

5. **Where the bench runs.** The base-branch CI refuses Makefile changes.
   **[chosen]** `python3 tests/heap/bench.py` is a standalone bench, like
   `tests/kernel/bench_wasm.py`, with its thresholds in the script;
   `tests/test_alloc_cost.py` runs in the Python suite. A `make bench-heap`
   target can be added when the Makefile may change.
