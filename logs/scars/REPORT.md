# Scars: report

Branch feat/scars, on top of the two design commits. Design decisions and the
points where the design and the repository disagreed are in QUESTIONS.md;
every changed and added recording is in RECORDINGS.md.

## What changed

The runtime (runtime/core/runtime.c, runtime/core/elsewhere.c,
runtime/lib/state.h, runtime/amae.h, runtime/wasm/wasm.c) implements design
sections 2 to 8 and 6.1:

- the echo: `Rel.heard` keeps only what the soul heard in its own last 50
  steps, with the step of each word, and the last word heard at all is kept
  apart for the scar; echoes are pruned only when something is due;
- small scars live with the relationship and are deleted on both sides when
  it ends; a relationship ends when one soul leaves the other or when a soul
  ends with letters from the other still unread (QUESTIONS.md 1);
- one large scar per side: text, B0 from bond times pain, fading by 50 × B
  steps and by every growth of love elsewhere, the detailed and feeling
  stages, healing at zero;
- unhealing scars by SHA-256 of `"<soul>|<S>|<detailed text>"`, at most
  three, a fourth pushing out the dimmest and oldest;
- guardedness toward souls of the same kind or ways of loving: trust on every
  second `warm to`, half-speed love, the trust cap; 6.1: the cap rising
  through warm unwounded stretches, easing through love 5 with a soul that
  never wounded, and the rollback on a wound;
- `pain of S`, `scars of S` and `scar 1 of S` after the end, and the
  `--feelings` lines (`pain N`, `guarded by S`,
  `<soul> carries <S>: pain B0, unhealing[, eased by T]`);
- unread letters fold into the large scar instead of becoming scars;
- the ludus rule "leaving leaves no scars" is gone;
- the wasm memory carries a layout number, raised from 1 to 2.

The compiler learns the contextual word `pain` (`pain of S`); the seed
(boot/tc.c) is regenerated. Examples breakup and a-life read the one scar
instead of scars that no longer exist. Documentation in English: README,
reference (contextual words, expressions, hearing, Wounds, Leaving, Memory,
ways of loving, letters), tutorial chapters 7 and 17, paradigm; the Russian
files get `<!-- TODO ru: ... -->` placeholders, and the Russian tutorial's
program and output blocks of chapter 7 match the English ones.

## Measured

- Echo bound, tests/test_scars.py: over 100000 steps of hearing one word per
  step the echo never held more than 50 values, and 50 idle steps later it
  held none.
- Memory of a real program (two souls exchanging 1000000 tell/hear pairs, in
  the pod): maximum resident size 157496 KB with the runtime of main and
  10976 KB with this branch; both took about 1.4 s.

## Regression in the pod (logs/regress-full.sh with -j2, final code)

    bootstrap exit=0 | generation 38 of the compiler ... made by generation 37
    ddc exit=0 | their children say the same of the compiler
    test exit=0 | 153 passed, 0 failed
    test-bare exit=0 | bare: 134 passed, 0 failed, 19 excluded; 220 golden boots
    test-wasm exit=0 | wasm: 1246 checks passed, 0 failed; alternating 110 (6802 snapshots)
    test-wasm-interp exit=0 | wasm-interp: 274 checks passed, 0 failed; snapshot chains (24, 668)
    test-kernel exit=0 | kernel layer: 17 passed, 0 failed
    numcheck exit=0 | 10000000 random + 14185 boundary doubles and 21 parsing cases passed
    test-poison exit=2 | inject.py: the reference runtime cannot compile F_PAIN (QUESTIONS.md 12)
    test-letters exit=0 | 48 passed, 0 failed
    test-machine exit=0 | ok: every scenario passed
    python exit=1 | Ran 375 tests: failures=3, errors=1, skipped=4
    test-musl exit=0 | 153 passed, 0 failed

With logs/scars/poison-setjmp.patch applied to a copy of the same tree,
`make test-poison` passed: 83 sites reached, 440 compared runs, 0 failures,
mutation fixture caught.

The Python failures are the three tests that assert the old scars
(test_amae.Examples.test_breakup_leaves_scars,
test_amae.ALife.test_every_rule_changes_the_story,
test_amae.Feelings.test_letters_from_the_gone_become_scars, QUESTIONS.md 11)
and the known flake test_amae.Parting, which passed when run alone (7 tests,
OK). tests/test_scars.py passed inside the suite, including the snapshot
moves between wasm3, WAMR and the Amae host (10 snapshots each way).

## Not finished

- test-poison fails in the branch until tests/poison/setjmp is updated with
  logs/scars/poison-setjmp.patch, which the brief did not allow me to apply.
- Three existing Python tests assert the old behaviour and fail; the brief
  does not allow changing them.
- The Russian prose of the changed sections is left as TODO placeholders.
