# fade-warning: questions and decisions

## Q1. "More than 50 statements" or "50 steps"?

The request asks for a warning when a variable is read "more than 50
statements after it was last touched". The runtime (`t_var` in
runtime/core/runtime.c) fades a value when `(step - touched) / 50` is at
least 1, that is when the read comes 50 or more steps after the touch. The
brief asks the warning to match what actually fades.

- [chosen] Warn at 50 steps or more, as the runtime fades. The tests check
  both sides of the boundary by running the programs: 49 steps keep 1999,
  50 steps turn it into 1990, and the compiler warns only on the second.
- Warn only above 50: the read at exactly 50 steps fades without a warning.

## Q2. What is one step?

One instruction the soul attempts is one step (`one_round` increments
`s->step` once per attempt). The compiler counts what it can see:

- every instruction, including the test of `if` and `while` and the jumps
  they make, is one step;
- `perform` is exactly one step for the caller: the ritual's own steps are
  added to the `touched` of every caller variable when it returns
  (`finish_ritual`), and the `into` variable is stored at the return;
- parameters are stored by the performing step, one step before the
  ritual's first instruction;
- `hear`, `meet`, `tell`, `wait` and the other waits are at least one step
  (a waiting attempt also counts a step);
- after a block that may or may not run (`if`, `first time`, `together`,
  `endure`, `when interrupt`, `while`), only its first instruction is
  counted, and whatever was touched inside counts as touched at its end.

Not counted, so the warning can miss a fade but does not raise a false one:
the extra steps of anxious and manic souls (every fourth step is spent
asking), the steps a wait lasts, the length of a block that runs, and a
variable touched early inside a block and read long after it.

## Q3. Loops

The request: warn when a variable is set before a loop, read after it, and
the loop does not touch or recall it. Decisions:

- [chosen] The loop's test counts as touching what it reads, because it
  runs on every turn. A touch anywhere inside the body, even in a nested
  block that may not run, counts as touching.
- [chosen] A loop that lies inside a block which may be passed by (an `if`
  that ends with `give back`, for example) no longer counts after that
  block. Without this, the compiler warned on reads that only the path
  around the loop reaches (compiler.amae, `lex_number` and `e_primary`;
  kube/counsel.amae, `pull_seconds`).
- [chosen] The compiler does not try to bound the number of turns: a loop
  `while i < 3` that cannot run long enough still warns. None of the
  existing programs has such a loop around a warned variable.
- A loop made with `mark` and `return to` is not recognized as a loop. A
  moment can be returned to from anywhere, so at a `mark` every variable
  counts as touched. This can miss a fade, never invents one.

## Q4. Bytes never fade

The runtime never fades a value of bytes, whatever variable holds it. The
compiler does not know the types of values, so the first run warned on
`bin` in lib/wasm.amae (a parameter holding the module), on `b` in
tests/golden/fnv1a and on `kept` in tests/golden/bytes: false alarms.

- [chosen] A variable counts as holding bytes, for the whole unit, when the
  compiler sees it assigned `bytes n`, or used alone as the buffer of a
  load (`u32 i of b`, `byte i of b`, ...), of `put <width> ... in b`, of
  `copy ... from b ... to c` or of `fill b`. Its warnings are dropped, like
  those of durable variables. A variable that holds bytes at one time and a
  number at another loses its warnings too.

## Q5. When the warnings are said

- [chosen] The warnings are said on standard error once the program has
  compiled, before the C. A program the compiler refuses says only its
  error, so the recorded errors of the golden programs do not change.
- [chosen] `AMAE_FADE_WARNINGS=0` silences them. The C is the same either
  way.
- [chosen] The warning names the program's file: bin/tc now exports
  `AMAE_SOURCE` (the file name of the program). Without it (the compiler
  run directly on standard input) the warning says only the line, as the
  compiler's errors do. Lines of learned files are named with their file,
  as in errors.

## Q6. Warnings on the existing code

Every program in tests/golden, examples, kube, operators, tools and
amaenetes.amae, every file in lib (learned by a small soul) and
compiler.amae itself were compiled. 177 of 200 compiled; the 23 that did not
are golden programs recorded as compile errors. After the fixes of Q3 and
Q4 there are 331 warnings, 44 different ones; most repeat because 21
programs learn lib/kube.amae. Each was read and each is code that can fade:

Fading on purpose, to show it (tests and tutorial):

- tests/golden/tutorial-08 (`year`, `name`, and `name` after the second
  loop), tutorial-18 and feelings-apology / examples/feelings/apology.amae
  (`year`), values-fade (`xs`, `d`), durable-vs-let (`plain`), bytes
  (`plain`, the number next to the bytes that do not fade).

Fading for real; each is a variable set before a loop over data of unknown
length and read after it, unless noted. They are recorded here and left
unchanged, because the task asks for the warning, not for these fixes:

- compiler.amae, `lex_number`: `digits` and `q` after the loop that strips
  leading zeros (line 255). A number with more than about 16 leading zeros
  would move the lexer's position.
- compiler.amae, `compare`: `sb` after the loop over `sa`, `sa` after the
  loop over `sb`, `name_a` and `name_b` after the first loop. Two souls
  with long dialogues would be compared on faded scripts.
- lib/kube.amae: `term_holds` (`node`, line 402), `unfit` (`node`, `pod`
  and `ports`, lines 479-511), `skew` (`pod`, `chooser`, `d`, lines
  1020-1022), `allows` (`node`, `pod`, line 1042), `partner_of` (`pod`,
  line 1143).
- lib/wasm.amae: `wasm_invoke` (`f`, `inst`), `wasm_event_start`
  (`clock`), `wasm_next_event` (`moment`), `wasm_host_import`
  (`op`); and one in straight
  line: `origin` is read at line 844, 62 steps after line 782, between
  which 62 durable declarations lie.
- amaenetes.amae `let_go` (`nn`, `pn`, `binding`, `look` after the loop
  over the victims), also in the eight amaenetes golden programs.

Question for the owner: should these be fixed (a `recall` in the loop, or
`durable`) in a separate change? Each fix changes the generated C of that
program, and for compiler.amae the seed would have to follow.
