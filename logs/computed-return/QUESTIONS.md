# Questions

## The surface of a computed return

The brief asks for a statement that goes back to one of N marks chosen by a
number at run time.

- [chosen] Numbered moments: `mark handler 0`, `mark handler 1`, … and
  `return to handler e`. The moments are named once, where they are marked,
  and the jump does not repeat a list of names; `return to handler byte
  (ps shr 20) of code` reads as English. Numbers are whole numbers from 0 to
  65535 written in the program, in any order, with gaps allowed.
- A list of moments in the jump (`return to one of a, b, c by e`): the
  interpreter ends 176 handlers with the jump, so every one of them would
  repeat 176 names.

## A number that no moment has

- [chosen] An error that the soul can endure, as a list index or a scar
  number that does not exist (`s has no moment step 4 to return to`); the
  same for a negative number, a decimal, a word or a list. The world is
  poisoned as by every other run-time error, and the setjmp reference
  runtime of tests/poison has the same site.
- Wrapping the number around, or going on with the next statement: both
  would hide a wrong number.

## Fading

- [chosen] A `return to` with a number is one step, like the one without;
  every numbered moment counts as a place where everything was just touched
  (the compiler already treats `mark` so), and a loop built with numbered
  moments is a loop the compiler cannot count, as one built with plain
  moments. tests/golden/moments-numbered-fade records a variable that fades
  in such a loop while a durable one does not.

## The budget is still missed, by about 4.5 times

The m0b speed run of this branch (tests/m0b.py, the OS copy
/work/selfos-speed3 with its Amae pin pointed at this tree, pod load about
11 to 12) passes 10 of 11 checks. "speed 2" fails: 160 later steps in
40 minutes, median 664,762 fuel in 771 ms, the largest 4,783,765 fuel in
5,484 ms, 848,515 wasm instructions a second through the host (199,562 on
perf/relations-step). The largest step needs about 3.83 M a second, 4.5
times this branch.

What is left on processor 1 of the relations partition (TCG plugin, one
20-second window of later steps, 894 guest instructions per fuel):

| part | share |
|---|---|
| the round (amae_world_event with one_round and attempt inlined) | 43.7% |
| the work of wasm_run (S64 and its E functions) | about 25% |
| a soul waiting in `receive`, polled every round (t_receive, rel, amae_memcmp, cool_down, table_get, target, away_*) | about 17% |
| amae_memcpy, pf_step, still_together and the rest | about 14% |

Levers that keep what a program can see:

1. A waiting receiver that is not polled every round: about 17% at most,
   so about 1.2 times. It touches the cooling of feelings (`known` cools a
   relationship on every look) and the absence checks of souls elsewhere,
   so it needs the same care as the sleeper of this branch. Not done here.
2. More fusion of adjacent wasm instructions in the predecoder: fewer
   statements per fuel for the frequent pairs; at most a few tens of
   percent.

Together they do not reach 4.5 times. What would:

- [chosen] Stop here for the language: write the numbers down and leave
  the decision to the owner.
- Several statements of one soul in one round when they only compute
  (no meeting, speaking, waiting or feeling): the round is 44% of
  processor 1 and the interpreter's three statements per wasm instruction
  would cost one round. This changes how souls interleave and how fading
  counts steps, which every program can see.
- A statement that does two things, for example a store and an
  assignment (`put … in stk, then ps = …`): a typical wasm instruction
  would cost two statements instead of three, about 1.5 times; a new
  construct with its own fading rule.
