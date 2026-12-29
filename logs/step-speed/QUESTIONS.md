# Questions

## The budget is 7x away, not 3.5x

The brief puts today's step at about 4.4 s, 3.5 times the 1.25 s budget.
That is the timer step (about 324,000 fuel). `tests/m0b.py` judges the
largest later step of 40 minutes, and the later steps reach 1,056,000 and
1,608,000 fuel (14.9 s at cd68d33). The budget therefore needs about
1.3 M fuel a second under TCG, about 12 times cd68d33 and about 7 times
this branch.

- [chosen] Speed up the toolchain as far as the runtime and the compiler
  allow without changing what a program can see, report the remaining gap
  with the measurements (PROFILE.md) and the ideas that need a decision.
- Change the semantics of statements (several statements per round): not
  allowed by the brief (fading, scars and feelings unchanged).

## Fewer statements per wasm instruction needs a language decision

Every wasm instruction costs about 6.7 statements of `wasm_run`, and most
of them are the binary dispatch tree (`if byte (ps shr 20) of code < N`,
three to five levels). A statement that jumps to one of N marks by a
number (a computed `return to`) would make dispatch one statement and
bring a wasm instruction to about three. That is a new construct of the
language, with its own place in the reference and in the fading rules
(the compiler counts steps between a write and a read).

- [chosen] Not done in this branch; proposed as the next step.
- Add the construct here: outside "speed up the toolchain, not the OS".
