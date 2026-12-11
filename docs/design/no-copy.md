---
title: Reading a note or a map entry without copying it
status: accepted
tier: 1
authors: [tym83]
---

# Reading a note or a map entry without copying it

## 1. The problem

Amae promises that what a soul keeps is its own. Until now the runtime kept
that promise by copying: `keep` in `runtime/core/runtime.c` copied a value
all the way down whenever a variable, a note, an item of a list or map, a
ritual's parameter, a letter or a scar took it. A map of 30 keys is about
seventy blocks of the heap (the array of values, the array of keys, the
index, a block per key, two per index entry and one per string value), so
`let record = note "record"` made some seventy allocations and freed as many
at the end of the step.

The operating system's protocol module keeps its lineage, about thirty keys
and five 64-character hashes a record, and read it whole once per tick. With
the first-fit heap walk of `runtime/bare/alloc.c` every one of those
allocations also walked every live block, and a tick cost a median of 130
million instructions (request 8 of `self-modifying-os`,
`docs/briefs/m1b-amae-requests.md`). The free lists by size class remove the
walk; this design removes the copies.

## 2. The language surface

Nothing changes in the language. `note k`, `x[i]`, `let y = x`, `perform R
with x` and every other way to read or keep a value are written as before and
mean what they meant: a value a soul keeps can only be changed through the
variable that holds it, and nobody else sees the change. Only the cost
changes: reading a note or a map entry into a variable no longer copies the
list or map, whatever its size.

## 3. The semantics

A list or a map is one of two things inside the runtime.

- **Temporary.** A list or map made during a step (a literal, `keys of`,
  `words of`, `meaning of`, a faded value, `+` of two lists) lives in the
  step's list of temporaries and is freed when the step is over, as before.
- **Kept.** When something keeps a temporary, the runtime copies it once to
  the heap; its items are kept in turn. A kept list or map has a reference
  count, `refs` in `struct Obj` (`runtime/lib/state.h`): the number of
  variables, notes, items, letters, scars and parameters that hold it.

`keep` of a kept list or map adds one to its count and returns the same
object; strings and bytes are still copied, because they have no header to
count in. `drop` takes one away when the step is over, as it freed the copy
before, and the object is freed with its items when the count reaches zero.

A kept object is never changed while more than one holder has it. Every
change to a list or map goes through a variable: `x[i] = e`, `put e into x`,
`remove k from x` and the byte deeds `put`, `copy` and `fill` into
`x[i]…`. Each of them finds its target with `place_in`, which now unshares
every list and map on the way from the variable to the target: one whose
count is above one is replaced, in its parent, by a copy of its own whose
items are shared, and the count of the original drops by one. The other
holders keep the original as it was. Only the lists and maps on the path are
copied, not the values under them.

**What happens if the value changes while it is read.** A value in hand, the
result of `note k` or `x[i]` in the middle of an expression, is borrowed: it
is not counted. It stays safe for two reasons.

1. *No dangling data.* A holder that lets go of a kept value (a note
   overwritten, a variable reassigned, an item removed) drops it, and a drop
   is applied only when the step is over. A value read during a step
   therefore lives at least until the step is over, exactly as the copy it
   replaced was freed only then.
2. *No change visible through the borrowed name.* A deed that changes a list
   keeps the value it stores before it unshares the path (`t_set`, `t_put`).
   If the stored value is the target itself or holds it, keeping it raises
   the target's count to two, so the target is copied before it is changed:
   `put x into x` gives `x` an item that is `x` as it was, and a list never
   comes to hold itself, so reference counts never meet a cycle. A list on
   the path with a count of one is held only by its parent on the path, so
   nothing else, borrowed or kept, can see it change. A variable that holds
   a shared value, and the note it was read from, see the value as it was
   when they took it.

Regions stay views: keeping a region binds the same memory, as before.

## 4. The alternatives

- **A new keyword**, for example `borrow note k as x`, binding a name to the
  note without a copy and forbidding changes through it. It needs a new
  statement in the seed and the compiler, a check that the name is never
  stored, and a rule for a note overwritten while it is borrowed. It changes
  the language for a cost the runtime can remove by itself, so it is not
  needed: sharing can be made safe.
- **Copy-on-write for strings and bytes as well.** A string is a pointer and
  a length in `Value`, often into the step's scratch arena or the program's
  constants, with no header for a count. Counting strings would need a header
  on every heap string and a tag that tells it from the others. The lists and
  maps carry the cost of the reproducer (a 30-key map is one shared object
  now), so strings stay copied.
- **Making temporaries kept in place** instead of copying them once when they
  are first kept. It would save one copy of every literal, but runtime code
  builds temporaries item by item, and a temporary kept half-built would be
  shared half-built. The one copy is kept.
- **Persistent maps** (trees with structural sharing) would make a change to
  a shared map cost a path instead of a shallow copy, at the price of a new
  representation for every list and map. A shallow copy of the changed path
  is enough for the protocol, which reads its lineage far more often than it
  changes it.

## 5. Tests

- `tests/golden/shared-values`: every way a shared value can be changed
  (`let y = x` and then a deep change, a list put into itself through a
  second name, `z[1] = z`, a note read into a variable and changed, a note
  overwritten while a variable holds the old value, a ritual changing its
  parameter, bytes inside a shared list, a part of a map taken out and
  changed on both sides). The recording is the one the copying runtime gives.
- `tests/test_shared_values.py`: `put x into x`, `z[1] = z` and
  `m["self"] = m`. The copying runtime grew the list before it copied the
  value, so `put x into x` gave a copy with one item more than the list had,
  read from the grown array (a `0` on the base runtime, undefined in C); now
  the new item is the list as it was. The injection test compares every
  golden program with that runtime, so this case is not a golden program.
- The golden programs on hosted (glibc and musl), bare and wasm, and the
  injection test of ADR-5 (`make test-poison`), which runs them under
  AddressSanitizer and UndefinedBehaviorSanitizer and so catches a value
  freed while still held.
- `tests/heap/bench.py` (below) fails when a tick of the reproducer grows with
  the number of live blocks or costs more than 20,000 instructions.
- `tests/test_alloc_cost.py`: the cost of an allocation does not grow with
  the number of live blocks, and the same calls give the same addresses.

## 6. The cost on the reproducer

`tests/heap/note-map.amae` is the operating system's reproducer: a soul keeps
a map of 30 keys in a note, five of them 64-character hashes, and reads it
into a variable once per tick, a timer event of 1 ms. `FILLER` other blocks
stay alive, a list of that many strings. `tests/heap/bench.py` compiles it for
wasm and runs it in `amae-wasm`, the Amae interpreter of `lib/wasm.amae`,
whose fuel counts one unit per instruction; a tick is the instructions of
`amae_alloc` and `amae_step` for one timer event. Medians over 12 ticks:

| Live filler blocks | Before | Free lists only | Free lists and sharing |
|---|---|---|---|
| 0 | 604,877 | 137,088 | 8,711 |
| 1000 | 2,350,147 | 135,999 | 8,711 |
| 3000 | 5,828,276 | 135,980 | 8,711 |

Before, a tick grew by about 1.7 million instructions with every thousand live
blocks, because every one of the tick's allocations walked them. The free
lists make a tick independent of the live blocks, and sharing removes the
copy of the map, so a tick costs about 70 times less than before with no
filler and about 670 times less with 3000 filler blocks. The column in the
middle was measured with the free lists of this change and the copying
`keep` of the base runtime.
