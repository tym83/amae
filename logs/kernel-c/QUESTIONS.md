# Step 2 of the kernel design: where the design and the tree disagreed

The contract is `docs/design/kernel.md` (accepted, PR #64), step 2 of
section 14: `use c function`, regions and ports on hosted from
`AMAE_REGIONS`. Each question records what the design says, what the tree
showed, the options, and the one taken, marked [chosen]. None of them blocked
the step.

## Q1 — Where the code of regions, ports and the bridge lives

The failure sites of the new constructs (a region out of bounds, a write to a
read-only grant, a port outside every range, a C function given the wrong
kind of value) need grants, and grants need `AMAE_REGIONS`. The tree's checks
constrain where such code may go: `make test-poison` instruments every
`t_fail` of `runtime/core/runtime.c`, compares its sites with the setjmp
reference one by one and requires each site to be reached by a golden
program or a poison fixture, neither of which can set `AMAE_REGIONS`; the
base harness's `test_poison_sites.py` reads exactly `runtime.c`,
`elsewhere.c` and `hosted.c`, and `test_no_libc_core.py` lets only those two
core files use each other.

- A new `runtime/core/regions.c`: the base harness would fail the pull
  request (functions declared in `amae.h` but defined in no source it reads).
- Sites in `runtime.c`, mirrored into the setjmp reference, with an
  `AMAE_REGIONS` fixture mode added to `inject.py`: changes the reference
  runtime and the injection harness for code the reference never had.
- [chosen] The new code joins the machine section at the end of
  `runtime/core/elsewhere.c`, next to `ask machine`, which is the same kind of
  code and already lives there. It follows the four ADR-5 rules, which
  `test_poison_sites.py` checks on that file. `runtime.c` gains no failure
  site: its bytes operations call `region_within` for a region and keep the
  site list of the setjmp reference unchanged. `tests/test_regions.py` and
  `tests/test_c_function.py` reach every new site.

## Q2 — The format of `AMAE_REGIONS`

Design 6.4 lists the fields of a hosted region (name, size, rights, backing
file) but not the syntax, and says nothing of port ranges or of MMIO on
hosted, although port I/O and the MMIO rule are part of step 2.

- [chosen] One grant a line, fields separated by commas, `#` comments; a
  region is `name, size, rights, file`; a port range is `port NAME, first
  port, count, rights, file`; numbers are decimal or `0x` hexadecimal; rights
  are `r` or `rw`, and a region's rights may end in ` mmio`. Backing files are
  named relative to the grant file's directory and mapped shared, so a store
  reaches the file; a port is one byte of its range's file. The file is read
  the first time a program asks for a region or a port, and a problem in it
  is a run-time error naming the file and the line.

## Q3 — Rights

Design 6.4: descriptors carry "rights (read, write)"; the partition table
grants a kernel's own pages writable and its neighbours' read-only.

- [chosen] `r` or `rw`. No write-only grant: nothing in the spec asks for
  one, and every region can then be shown, compared and copied out.

## Q4 — What a port is

The table of 6.1 writes `port "NAME"`, `in u8 of p` and `out u8 x to p`,
with no offset, while a range such as COM3 has eight ports.

- [chosen] `port "NAME"` is the first port of the range, a whole number, so
  `port "com3" + 5` is the sixth port. `in` and `out` take any port number
  and check it against every granted range: all ports an access touches must
  lie in one range, and `out` needs a range granted `rw`. This is the check
  6.2 assigns to the runtime before `kl_port_in*`/`kl_port_out*`.

## Q5 — How a region shows, compares and travels

6.1: a region is a view, and `copy` is the only way to take its bytes into a
buffer. The design does not say what `say`, `==`, `hash of` or a letter to an
elsewhere soul do with one.

- [chosen] `say` shows `region "NAME"`; two regions are equal when they are
  the same region, and a region never equals bytes of its own; `hash of`
  hashes what `say` shows. A letter to an elsewhere soul carries the region
  by name (`{"amae:region": NAME}`) and the receiving instance binds its own
  grant of that name, which is the same memory when the two share it (the two
  worlds of one kernel); a letter naming a region the receiver is not granted
  is dropped like any malformed letter. A region never fades.

## Q6 — Calls of a C function

6.3: "`perform NAME` calls a function without a result; `NAME of a, b` calls
one with a result"; the wrapper "checks the arity and kinds and fails with
the line"; 12: "mismatch is a compile or link error".

- [chosen] `perform NAME with a, b` (or `perform NAME`) for a function that
  gives nothing; `NAME of a, b` for one that gives a value, and `NAME` alone
  when it takes nothing. Each value of `NAME of` binds like the value of
  `length of`. The count of values is a compile error; `perform` of a
  function that gives a value, a function that gives nothing in an
  expression, a bytes result, a bad name or a second declaration are compile
  errors. The kinds are known only when the call happens: the wrapper checks
  them (and the count again) before the C function runs, and a mismatch is an
  error with the line that `endure` can catch. A whole number is not turned
  into a decimal. A function no object defines is a link error on hosted, and
  `bin/tc` refuses the object on bare.
- Declarations are found when their line is read (the compiler scans every
  line it lexes), so a call may come before the declaration in the file, as
  a ritual may be performed before it is declared. A ritual and a C function
  cannot share a name.

## Q7 — Bytes given to C

6.3: a bytes argument is `(uint8_t *, size_t)`, valid during the call.

- [chosen] The pointer is the variable's own buffer, so a C function can fill
  bytes and the program sees the change; a region gives its memory. On hosted
  a read-only region is mapped `PROT_READ`, so a C write into it faults in
  hardware, as the page tables will make it fault in the kernel.

## Q8 — `--link` on bare

On bare `bin/tc` produces an object and the image is linked later, so an
undefined `amae_c_*` would surface only at the final link.

- [chosen] `bin/tc --platform=bare --link f.o` joins the program and the
  objects with a relocatable link and refuses every undefined `amae_c_*`
  symbol at once; `bin/run-bare --link f.o prog.amae` passes it through. The
  Makefile is unchanged.

## Q9 — The kernel layer's list of C functions (ADR-K1)

6.2 gives the exact list the kernel layer may export, the `amae_c_` aliases
(only the `kl_fp_*` functions) and `tests/kernel/symbols.txt`, checked by
`tests/test_kernel_layer.py`. The kernel layer itself, `runtime/kernel/`, is
step 4.

- [chosen] Step 2 provides the bridge those aliases need: the `amae_c_`
  prefix, the name rule `[a-z_][a-z0-9_]*`, the typed wrapper and the
  link-time refusal. The alias list, `symbols.txt` and its test arrive with
  `runtime/kernel/` in step 4.

## Q10 — `dma address of b`

6.4 adds `dma address of b` for the virtio-blk driver: it accepts bytes in
the `"heap"` region only. Buffers live in the heap region only on the kernel
platform, which is step 4; step 2's list in section 14 does not name it.

- [chosen] Not in step 2; it comes with the kernel platform and its heap.

## Q11 — Bare and wasm

Section 9: wasm modules "reject `use c function`, `region` and `when
interrupt`". Ports are not named, and bare is not mentioned.

- [chosen] For wasm the compiler rejects `use c function`, `region`, `port`,
  `in` and `out`, every occurrence reported with its line, in the style of the
  six operating-system constructs; `bin/tc --platform=wasm --link` exits 64.
  Bare compiles all of them: `use c function` links with `--link`, and the
  test kernel grants no region or port, so `region` and `port` fail at run
  time with the same error as hosted without `AMAE_REGIONS`. The kernel
  platform of step 4 grants them from the partition record.

## Q12 — The ICR test on hosted

Section 12 lists "ICR offset" among the hosted bounds and rights tests.
Hosted has no local APIC, and the hosted table is the test's own.

- [chosen] The test stores at offset 768 (0x300, the ICR's offset in the
  APIC page) through a region of 256 bytes and expects the bounds error,
  and asks for `region "apic"`, which is not granted. The design's real
  guarantee, that no region maps the APIC, belongs to the kernel's table and
  page tables (steps 4 and 5).

## Q13 — MMIO on hosted

6.4: "MMIO regions allow only aligned 32-bit accesses."

- [chosen] A region granted `r mmio` or `rw mmio` takes `u32` and `acquire
  u32` loads, `put u32` and `release u32` stores, each at a multiple of four
  and done as one volatile 32-bit access; every other width, an unaligned
  offset, `copy` and `fill` are refused.

## Q14 — The C example of the tutorial

`tests/test_amae.py` compiles every Amae program of the tutorial with
`bin/tc` and no `--link`, so a program with `use c function` cannot be one of
its checked blocks.

- [chosen] Chapter 25 shows the region program as a checked block (it
  compiles; it runs only with grants) and the C bridge as an unchecked block
  with its shell session; both were run in the pod and their output is the
  recorded one.

## Q15 — `bytes,` in a declaration and the reserved-word scan

`tests/test_kernel_words.py` (in the base harness) scans every `.amae` file
of the tree and reports `bytes` followed by `,`, `=`, `)` or `]` as a name.
In `use c function stamp bytes, whole` the word is a kind of value, not a
name, but the scan cannot tell.

- Teach the scan about `use c function`: an edit of a gate file, which the
  base harness of this pull request would not run.
- [chosen] The files under `tests/regions` put a bytes parameter only
  before `gives` (`use c function stamp whole, bytes gives whole`), so the
  scan of the base passes, and the test of a function that takes bytes and
  gives nothing writes its program at run time. The language accepts
  `bytes,` and a trailing `bytes` anywhere in the list; the scan should learn
  the declaration in a later step.
