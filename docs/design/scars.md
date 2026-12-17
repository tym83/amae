---
title: Scars of two orders, an echo that fades, and wounds that do not heal
status: accepted
tier: 2
authors: [tym83]
---

# Scars of two orders, an echo that fades, and wounds that do not heal

## 1. The problem

Every value one soul tells another stays in the receiver's relationship
record (`Rel.heard`) for as long as the relationship lives, and when one of
them leaves, all of it is copied word for word into scars on both sides. A
program that lives as long as an operating system kernel therefore grows with
every exchange (request 5 of `self-modifying-os`). Bounding `heard` alone
would change what scars mean, so the scars are rebuilt instead.

## 2. Small scars live while the relationship lives

The scars that events leave inside a relationship stay as they are: `"wounded
by X"`, `"X apologized for: …"`, `"gave my heart to …"`, `"X gave their heart
to Y"`. They do not fade, keep their numbers, and `apologize to S for scar n`
still names them. Their number is bounded by the number of events.

When the relationship ends (either soul leaves, or a soul ends), the small
scars of that relationship are deleted on both sides.

## 3. The echo: what was heard fades

`heard` stops being an archive and becomes an echo: it keeps word for word
only what the soul heard from `S` during its own last 50 steps; anything older
is forgotten whole. The trace of what was forgotten stays in `last_heard`
(which rewrites faded memories), trust, intimacy and love. An echo holds at
most the values that can be heard in 50 steps.

## 4. The large scar after leaving

When a relationship ends, each soul gets exactly one large scar from the
other, and the echo folds into it. Unread letters from a soul that left or
ended fold into the same scar instead of becoming scars of their own.

Its text, while it is detailed:

- for the soul that was left: `"<name> left: <last words>"`;
- for the soul that left: `"left <name>: <last words>"`.

The last words are the newest value of the echo; if the echo is empty, the
last value heard from that soul at all; if there is none, the text has no
colon and no words.

### 4.1 Brightness

Computed once, when the relationship ends, from the values just before:

    bond = love + intimacy + passion + commitment

Pain of the parting for this soul:

- it left: 1;
- it was left: 2, plus 1 if suddenly (distance 0 and no resentment), plus 1
  if deceived (the one who left had commitment > 0 toward it: promises
  broken by leaving);
- times 2 if this soul had given its heart to the one who left.

    B0 = bond × pain

The scar keeps B0 and the current brightness B, which starts at B0.

### 4.2 Fading

B falls by 1 every 50 × B of the soul's steps, so a bright scar fades more
slowly: about 25 × B0² steps to zero. Every time the soul's built love with
another soul grows, all its fading large scars lose 1 more.

### 4.3 Stages, only downwards

- detailed: B > B0 / 2, the text as above;
- feeling: 0 < B ≤ B0 / 2, the text is cut to `"<name> left"` or
  `"left <name>"`; the words are no longer stored;
- healed: B = 0, the scar is deleted.

A scar with B0 = 1 is a feeling from the start.

## 5. Scars that do not heal

Decided once, when the scar is made. Let h be the first four bytes of
SHA-256 (the hash of `hash of`) of `"<soul>|<S>|<detailed text>"`, read as
a big-endian number. The scar does not heal if

    h mod 1000 < 1000 × (B0 + 10) / (B0 + 100)

which is 11% for B0 = 2, 18% for B0 = 10 and 54% for B0 = 96. No outside
randomness and no chemistry take part, so the same lineage gives the same
unhealing scars in every kernel, with or without `deterministic`.

An unhealing scar does not fade and is not worn by new love: B stays B0 and
the text stays detailed. A soul carries at most 3. A fourth pushes out the
dimmest by B0 (the oldest among equals), which from then on fades as usual
from its current brightness and does not lose its stage at once.

## 6. Guardedness

An unhealing scar from S makes the soul guarded toward souls like S: of the
same kind as S, or, if S had no kind, with the same ways of loving. Toward
such a soul T, while the scar does not heal:

- `warm to` from T adds trust only every second time;
- built love with T grows half as fast: each stretch adds
  (1 + love / 5) / 2, and at least 1 every second stretch;
- trust toward T stays at or below 10 − 2 × (the number of unhealing scars
  from souls like T).

Nothing is forbidden; it is only slower and capped. `--feelings` shows it:
the line of the pair gets `guarded by <S>` for each such scar, and each
unhealing scar has a line `<soul> carries <S>: pain B0, unhealing`.

### 6.1 Guardedness passes through new experience, not through time

1. Trust toward one soul can grow back. A stretch here is the same stretch
   as built love uses (150 steps close, in touch at least every 50, no
   resentment). For each 2 stretches in a row in which T was warm to this
   soul (at least one `warm to` from T) and did not wound it, the cap on
   `trust T` rises by 1, up to 10. It applies only to T: the cap toward
   other souls like S stays where it was. A stretch without warmth from T
   breaks the run; the raised cap stays.
2. Guardedness is lifted whole. When the love built with a soul like S
   reaches 5 and T has never wounded this soul in the whole relationship,
   that unhealing scar stops making the soul guarded (toward every soul
   like S). The scar stays detailed and unhealing (`scar`, `pain`
   unchanged); in `--feelings` `guarded by S` goes away and the line
   `<soul> carries <S>: pain B0, unhealing` gets `, eased by T`.
3. The other side. If T wounds this soul, its raised cap goes back to the
   original and the run starts again; if the scar was eased through T and T
   wounds, the guardedness from S comes back and `, eased by T` disappears.

Tests: the cap toward T rises; another soul like S keeps the old cap;
easing through great love; the rollback on a wound (both the cap and the
easing).

## 7. What a program sees

- `scars of S`: while the relationship lives, the small scars; after it
  ended, 1 while the large scar has not healed, else 0.
- `scar n of S`: the small scars in order; after the end, `scar 1 of S` is
  the large scar's text at its present stage.
- `pain of S`: the present brightness B of the large scar from S; 0 when
  there is none or it has healed. `pain` is a contextual word like `cpu` and
  `arguments`: a soul with a variable `pain` keeps it.
- `--feelings` adds `pain N` to the line of a pair whose relationship ended.

## 8. Ways of loving

The rule "leaving leaves a ludus soul no scars" goes. A ludus soul's promises
bring no commitment, so its own bond has none and the soul it leaves is not
counted as deceived; its passion cools and its loves are short, so its scars
are weak and fade fast. A ludus soul that did build a great love carries a
scar like anyone else.

## 9. Memory per soul

- echo: at most 50 values per living relationship;
- small scars: at most the events of living relationships, 0 after the end;
- large scars: at most r × T + 3, where r is the partings per step of the
  soul and T the fading time of the brightest ordinary scar (about 25 × B0²
  steps); love elsewhere only shortens T. Each holds a name, two numbers and
  at most the last words, and in the feeling stage not even those;
- unhealing scars: at most 3, each with its last words.

A kernel soul that never leaves keeps only the echo and the small scars, both
bounded.

## 10. Compatibility

Hosted output changes on purpose for programs that leave or end with unread
letters: about nine recordings (tutorial-07, examples-breakup,
examples-a-life, rule-leaving-is-final, feelings-grief, styles-ways,
tutorial-21, and the letters programs wound-one and wound-ana). The wasm
snapshot stores the echo, both brightnesses and the unhealing mark, so its
version goes up by one. The seed and the compiler learn `pain`.
