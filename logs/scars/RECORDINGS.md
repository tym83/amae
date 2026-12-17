# Recordings changed or added by scars

Compared with main (3aaf990). Every other recording under tests/golden is
byte-identical to main.

## Changed on purpose

Each of these programs leaves, or ends with letters it has not read, so its
relationship now ends with one large scar per side instead of a copy of
everything heard (design sections 2, 4, 7 and 10). `--feelings` adds `pain N`
to the line of a pair whose relationship ended, and a line
`<soul> carries <S>: pain B0, unhealing` for a scar that never heals.

- **examples-a-life** (out0, out1, err0, err1, prog.amae). The program read
  `scar (scars of ben) of ben`, the last of twelve scars that no longer exist.
  `examples/a-life.amae` and its golden copy now print the one scar and its
  pain, keeping the story: `ben left and keeps 1 scar, pain 12` and
  `ana keeps 1 scar, pain 36; it says: ben left: I met someone at the port`
  (before: `ben left and keeps 4 scars`, `ana keeps 12 scars; the last one
  says: ben left`). The feelings lines show `scars 1` and `pain 36` / `pain 12`
  instead of `scars 12` / `scars 4`.
- **examples-breakup** (out0, out1, err0, err1, prog.amae). The program read
  `scar 2 of bob`, which no longer exists, and ended with an error.
  `examples/breakup.amae` and its golden copy now print
  `alice keeps 1 scar: left bob: sleep well` (before:
  `alice keeps 2 scars: morning, love, sleep well`); exit code 2 and the
  waiting line are as before. Feelings: `scars 1, left, pain 6` and
  `scars 1, abandoned, pain 18` instead of `scars 2` / `scars 3`.
- **feelings-grief** (err0, err1). `a` ends with two unread letters from `b`,
  which ended: they fold into one large scar (`scars 1, pain 9`, before
  `scars 2`), and `b` gets the scar of the one who left (`scars 1, pain 3`).
- **feelings-jealousy** (err0, err1). `eve` ends with letters from `zoe` still
  unread: `eve -> zoe` shows `scars 1, pain 2` (before `scars 2`) and
  `zoe -> eve` `scars 1, pain 1`. Not in the design's list of nine; it is the
  same case as feelings-grief (a program that ends with unread letters).
- **rule-leaving-is-final** (err0, err1). `a` leaves `b`: `a -> b` now has
  `scars 1, left, pain 3` (before `scars 0`), `b -> a` `scars 1, abandoned,
  pain 9` (before `scars 1`). The scar `b` carries never heals
  (`b carries a: pain 9, unhealing`), as SHA-256 of `b|a|a left` decides.
- **tutorial-07** (out0, out1, err0, err1, prog.amae). The chapter on leaving
  now reads the pain: `ana keeps 1 scar, pain 12:` followed by
  `ben left: I met someone at the port`, and `ben keeps 1 scar: left ana:
  stay` (before: two scars for ana, `I met someone at the port` and
  `ben left`, and `stay` for ben). docs/tutorial.md, docs/tutorial.ru.md (code
  and output blocks only) and the golden copy changed together.

The design also expected styles-ways and tutorial-21 to change. They do not:
neither program leaves or ends with unread letters, so under the decision in
QUESTIONS.md (a soul that simply ends does not end its relationships) their
output stays as on main. The letters programs wound-one and wound-ana have no
recordings; test-letters compares the one-process run with the two-instance
run, and both use the new runtime.

## Added

New programs in examples/scars/, recorded as `scars-*` (tools/make_golden.py
now records that folder too):

- **scars-stages**: a scar fades by time, detailed from pain 9 to 5, a feeling
  from 4 to 1, then healed (`scars 0, pain 0`).
- **scars-new-love**: the same scar wears faster while love with another soul
  grows; it heals on day 114 with love 5.
- **scars-guarded**: an unhealing scar from an eros soul; trust in another
  eros soul grows on every second `warm to` and stops at 8, warm stretches
  raise the cap to 9 and 10, love 5 eases the guard (trust then grows past
  10), and a wound from that soul brings `guarded by sven` back in
  `--feelings`.
- **scars-eased**: the same without the wound; `--feelings` shows
  `olga carries sven: pain 9, unhealing, eased by tom`.
- **scars-snapshot**: `voice` leaves `keeper` with an unhealing scar
  (`voice left: word-7`, pain 9), which keeper reads twice; tests/test_scars.py moves this program between wasm3, WAMR and the Amae
  host with snapshots and compares the result.
