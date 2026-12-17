# k4-restart: the kernel layer refuses a relations generation the leader restarts

## Cause

The partition table's magic is changed by the operating system's graph
kernel when it takes the lead, and the kernel layer refuses the changed table
as it should.

- The new STOP line of the first reproduction (graph at f1d86bc, relations
  images built with this branch):
  `STOP kernel=relations cpu=-1 partition table of another version: record=30020000 table=50000000 want=50000000 magic=cc42545053464c45 want=4c42545053464c45 version=1 want=1`.
  The address and the version are right; byte 7 of the magic is `cc`
  instead of `4c`, which is bit 63 set.
- A QMP watch of the first 32 bytes of 0x50000000, every 0.2 s through the
  lead fixture: the table holds `454c46535054424c` (magic `4c42...`) from
  boot until 17.9 s, when graph's TAKEOVER lines appear on COM2 and the
  leader byte at offset 0x18 changes from 0 to 1; from then on it holds
  `454c4653505442cc`. The relations kernel restarted by graph reads that
  value at 33.7 s and stops.
- graph copies the table between 0x50000000 and its private copy with
  `(%st (+ X (* 8 i)) (%ld (+ Y (* 8 i))))` (kernels/graph/kernel.lisp, four
  loops). In tools/lispc/compiler.lisp `%LD` retags the loaded word with
  `shl 1` and `%ST` untags the value with `sar 1`, so each copied word gets
  bit 63 from bit 62. The magic `4c42545053464c45` has bit 62 set and bit 63
  clear and becomes `cc42545053464c45`. graph's own check of the table
  compares only the low 32 bits (`%ld32`), so graph does not notice.
- The opposite check: with the four loops changed to `%st32`/`%ld32` over
  `+sizeof-so-ptable+ / 4` words in a clone in the pod, the magic stays
  `4c42...` after the takeover, relations generation 2 prints
  `BOOT kernel=relations gen=2 cpus=5,6 mem=805306368-1342177280 reason=leader starter=1 lang=amae`,
  and `M0B_ONLY=restart python3 tests/m0b.py` reports `m0b: 1/1 checks passed`.

The kernel layer keeps no state that breaks a second start: the image is
loaded again with its data zeroed, and the second start passes the check
when the table is intact (tests/kernel/test_restart.py, and the QEMU run
above).

## What changed

- runtime/kernel/kernel.c: the refusals of the boot record and the partition
  table print the values compared beside the values expected; the prefixes
  stay. A table at another address is not read through (`magic=0 version=0`).
- tests/kernel/test_restart.py and tests/kernel/restart/setup.c: the
  layer's setup() in a hosted process with the record and the table mapped at
  0x30020000 and 0x50000000. Before the change: 2 passed, 4 failed (the
  refusals carry no values). After: 6 passed, 0 failed.
- docs/design/kernel.md section 11 and docs/reference.md (Kernel platform):
  the refusal lines; a Russian placeholder in docs/reference.ru.md.

## Regression (pod, `sh regress-full.sh` with -j2)

bootstrap 0 (generation 35), ddc 0, test 149 passed, test-bare 130 passed
(19 excluded), test-wasm 1206 checks passed, test-wasm-interp 266 passed,
test-kernel: join 11 passed and kernel layer 17 passed (1440 lines of 1500),
numcheck 10,000,000 random and 14,185 boundary doubles passed, test-poison 0
failures (83 of 83 sites), test-letters 48 passed, test-machine every
scenario passed, musl test 149 passed. Python suite: 375 tests, 1 error in
`test_amae.Parting` (a 10 s timeout, the known flake); a second run of
Parting alone failed another of its tests the same way.

## Not done here

- The fix of the copy belongs to tym83/self-modifying-os (graph kernel); it
  was applied only in a scratch clone in the pod, to prove the cause.
- The new test is not part of a make target (the Makefile may not change).
- tests/m0b.py of the operating system counts COM3 lines only after the SLOT
  line, so a STOP or BOOT line printed before it is missed (the first run
  reported `| None`); that is the operating system's test.
