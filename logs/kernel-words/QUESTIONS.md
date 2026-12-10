# Step 1 of the kernel design: where the design and the tree disagreed

The contract is `docs/design/kernel.md` (accepted, PR #64). Each question below
records what the design says, what the tree showed, the options, and the one
taken, marked [chosen]. None of them blocked the step.

## Q1 — `bytes` was already a name in the library and in a test

Design 6.1 and 9: `bytes`, `durable` and `interrupt` join the reserved list,
and "none of the golden programs, examples, `compiler.amae` or the Amaenetes
operators" use them. That holds for those files, but `lib/bonds.amae` declared
`ritual trust_from_bytes bytes` and `tests/test_bonds.py` stored a result
`into bytes`. Reserving the word refuses both.

- Make `bytes` contextual like the other new words.
- [chosen] Keep the design's reserved list and rename the two names: the
  parameter becomes `text` (`trust_from_bytes text`, in the code and in the
  library tables of both references) and the test variable `packed`. Callers
  pass the argument by position, so no program changes behaviour; the result
  key `"bytes"` in the test is a string and stays. `tests/test_kernel_words.py`
  now scans every `.amae` file of the tree for the three words used as names.

## Q2 — Bytes "passed to rituals by reference like lists"

Design 6.1: "Bytes values … are copied when assigned like lists, and are passed
to rituals by reference like lists." In the runtime a ritual's parameters are
stored with `keep`, a deep copy, and the reference says so ("giving it to a
ritual … makes a copy all the way down"). Lists are not passed by reference.

- Pass bytes by reference, unlike lists.
- [chosen] Behave like lists, which is what the sentence asks for: a ritual
  gets its own copy. The golden program `bytes` shows it (`stamp`). A region
  (step 2) is a view and binds the same memory wherever it goes, as 6.1 says.

## Q3 — `durable-vs-let` as written cannot show a faded `let`

Design 6.6: one soul takes 10,000 steps, assigns a `let` and a `durable`
variable at steps 1, 5,000 and 9,999, and reads both at the end; the `let`
must have faded. A value fades only after 50 of the soul's steps untouched, so
a value assigned at step 9,999 and read at step 10,000 cannot have faded.

- [chosen] Count the soul's own steps, as fading does: the soul assigns both
  variables at its steps 1, 5,000 and 9,999 (loops of a known number of
  three-step turns in between), reads the durable one after 5,000 untouched
  steps, and reads both 150 steps after the last assignment: the `let` copy
  reads `192837000`, the durable one `192837465`. A loop of 10,000 turns
  (70,000 steps) was tried first; it is too long for the wasm harness, which
  snapshots and switches engines after every call of seven rounds and gives a
  program 120 seconds.

## Q4 — The invariant-2 checker on the bare image cannot pass

Design 6.2 and 14 step 1: CI runs `check-inv2.sh` on the bare image "to catch
false positives early". The bare image is the Multiboot test kernel, which
programs the local APIC itself (writes to `0xfee00300`, the TSC-deadline MSR,
CR3 in `_start`) and has no `.handoff` section, so the checker rejects it with
about 130 problems, all in `runtime/bare`.

- [chosen] Run the checker unchanged on three bare images (hello, crc32c,
  machine-words) and attribute every reported address to the object it was
  linked from, through the linker map (`tests/kernel/inv2_bare.py`). CI fails
  on any problem in `runtime/core`, `runtime/lib` or the program, on any
  image-level problem other than the missing `.handoff`, and when the checker
  finds nothing in the test kernel (it must have looked). The check found the
  false positive the design predicted: `Big` in `runtime/lib/num.c` kept its
  count after 768 bytes of limbs, at offset 0x300, the ICR offset; the count
  now comes first.

## Q5 — Where the checker is pinned, and what of 6.9 applies now

Design 6.9 pins the operating system for `make test-kernel` in
`tests/limits.json`, requires the pin to be reachable from its `master`, to
descend from the previous pin unless the owner sets `pin-downgrade`, and has
CI post the diff of the judging files when a pull request moves the pin.

- [chosen] `os_commit` in `tests/limits.json` pins the checker now, and
  `tests/kernel/inv2-bare.sh` enforces reachability and the no-downgrade rule
  (the label reaches it as `AMAE_PIN_DOWNGRADE`). Posting the diff needs a
  job with `pull-requests: write` and belongs with `make test-kernel` in step
  4, which is when the pin starts judging a kernel.

## Q6 — Precedence, display and kinds the table leaves open

The table of 6.1 names the constructs but not their precedence, how bytes are
shown, or what a machine operation does with a decimal.

- [chosen] `+% -%` bind like `+ -`; `*%`, the bit operations, shifts,
  rotations, `udiv` and `urem` like `* / %`; `ult` and `ule` like `<`; `bnot`
  like unary minus; all left to right.
- [chosen] `say`, `+` with a string and `json of` show bytes as lowercase hex,
  two digits a byte from offset 0; `hash of b` hashes the bytes themselves;
  `==` compares length and content; `<` and arithmetic are errors; empty bytes
  are false.
- [chosen] Machine operations, `low`, `signed` and the stores take whole
  numbers only; `bits of` takes a decimal only. A decimal or a string is an
  error naming the operation.
- [chosen] Letters to an elsewhere soul carry bytes as
  `{"amae:bytes": "<hex>"}`, the way they already carry decimals by their
  bits, so bytes arrive as bytes.

## Q7 — Charging `copy` and `fill` against the pass budget

Design 6.1 and 6.5: bulk moves are "counted against the pass budget by size".
The pass, its fuel and the mailbox drain exist only on the kernel platform
(step 4).

- [chosen] On hosted, bare and wasm a `copy` or `fill` is one step, as every
  statement is; the charge by size arrives with the round loop of step 4.

## Q8 — `acquire` and `release` before regions exist

Design 6.1 lists `acquire u32 i of r` and `release u32 x at i in r` for shared
memory, which arrives as regions in step 2.

- [chosen] Implement both now on bytes, with the alignment rule, as ordered
  loads and stores (`__atomic_*` with acquire and release order), so step 2
  only adds the region as another place to read and write.

## Q9 — `interrupt` is reserved before `when interrupt` exists

- [chosen] Reserve it in step 1 with the other two, as 6.1 lists it, so the
  reserved-word block of the references is final and no program can start
  using it as a name before step 4.

## Q10 — The poison test's reference runtime

`make test-poison` compares every failure site of `runtime/core/runtime.c`
with a copy of the setjmp runtime (`tests/poison/setjmp`) site by site, and
compiles every golden program against both. The new golden programs call the
new runtime functions.

- [chosen] The reference copy learns the same block of code (bytes, machine
  words, durable slots), with the same failure sites in the same order, and
  `tests/poison/inject.c` digests bytes values. Every new failure site is
  reached by the golden program `bytes-errors`.

## Q11 — From text to bytes

The design gives no way to turn a string into its bytes (or back), which
every program that hashes text needs; the golden `fnv1a` looks each ASCII
character up in a table. Not added here, because the design does not name it;
a candidate for step 2 or 3 (`bytes of s`, `text of b`), to be decided.
