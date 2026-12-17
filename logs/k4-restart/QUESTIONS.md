# k4-restart: questions

## 1. Where does the fix of the restart belong?

The request asks for "a start that works after a previous run in the same
partition". The run in the pod showed that the kernel layer refuses the
restart because the partition table it reads is in fact changed: the magic
at 0x50000000 is `cc42545053464c45` instead of `4c42545053464c45`. The graph
kernel of the operating system writes that value when it becomes the leader
and copies its private copy back into the table: its Lisp compiler's `%ld`
tags a word with `shl 1` and `%st` untags it with `sar 1`, so every word
copied through them gets bit 63 from bit 62
(`kernels/graph/kernel.lisp`, the four `(%st ... (%ld ...))` loops over
`+sizeof-so-ptable+`).

- a) Relax the layer's check, for example by comparing the magic without
  bit 63. The restart would then pass, but the kernel would accept a table
  that its writer has damaged, and the next damaged word would go unnoticed.
- b) Keep the check strict, make the refusal name the values (done), and fix
  the copy in the operating system: copy the table in 32-bit words
  (`%st32`/`%ld32`), which survive the tagging.

[chosen] b. With the four loops changed to 32-bit copies in a clone of
feat/relations-kernel in the pod, the magic stays `4c42...` after the
takeover, relations generation 2 prints its BOOT line, and
`M0B_ONLY=restart python3 tests/m0b.py` passes (1/1). The change to the
operating system is theirs to make; this branch does not touch it.

## 2. What fails before the fix?

The Amae change is the diagnostic line, so the new test fails before it on
the four refusal checks (the line carries no values) and passes after it. The
two checks of a second start with an intact table pass before and after:
the layer itself needs no change for a restart.

[chosen] Keep both kinds of check in tests/kernel/test_restart.py.

## 3. How is the new test run?

The Makefile may not change, and `python3 -m unittest discover -s tests`
does not look into tests/kernel/. [chosen] The test runs as
`python3 tests/kernel/test_restart.py` in the pod; wiring it into
`make test-kernel` is left for a change that may touch the Makefile.
