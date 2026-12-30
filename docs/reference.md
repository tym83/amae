# Amae reference

This is the complete description of Amae as its compiler builds it. The
[tutorial](tutorial.md) teaches the language from the first program on; this
document is where to look up exactly what a statement does, when a soul waits,
and how every feeling is counted.

- [Programs and souls](#programs-and-souls)
- [Lexical rules](#lexical-rules)
- [Values](#values)
- [Expressions](#expressions)
- [Statements](#statements)
- [Rituals](#rituals)
- [Kinds and new souls](#kinds-and-new-souls)
- [Time: rounds and steps](#time-rounds-and-steps)
- [Meeting](#meeting)
- [Speaking and hearing](#speaking-and-hearing)
- [Relationships](#relationships)
- [Memory](#memory)
- [Runs](#runs)
- [The world](#the-world)
- [Before souls meet](#before-souls-meet)
- [Ways of loving](#ways-of-loving)
- [Consent](#consent)
- [Boundaries](#boundaries)
- [Letters and grief](#letters-and-grief)
- [Enduring](#enduring)
- [Learning](#learning)
- [Regions, ports and C functions](#regions-ports-and-c-functions)
- [How a program ends](#how-a-program-ends)
- [The command line](#the-command-line)
- [Kernel platform](#kernel-platform)
- [The compiler](#the-compiler)
- [Constants](#constants)
- [What Amae does not have](#what-amae-does-not-have)
- [lib/bonds.amae](#libbondsamae)
- [lib/wasm.amae](#libwasmamae)

## Programs and souls

```
written by "ana"     who wrote the program: its consent to be compiled
```

Every program says, once, outside any soul, who wrote it; a program without it
is not compiled ([Compiling is a date](#compiling-is-a-date)).

A program is a list of declarations. Each declaration starts with a header
line and ends with a line that says only `end`.

```
soul NAME            a soul that is alive when the program starts
kind NAME            a kind of soul, from which souls are brought to life
ritual NAME a, b     a ritual (a subroutine) with parameters a and b
```

Every line of a program belongs to one of them; nothing may stand outside.
Names of souls, kinds and rituals must be unique within their own sort. A
program needs at least one `soul`.

A soul has its own code, its own memory, its own notes and its own view of
every soul it has met. Souls never share variables. The only way one soul can
learn anything from another is to be told.

## Lexical rules

- One statement per line. A line is split into numbers, strings, names and
  operators; spaces between them do not matter, indentation does not matter.
- `#` starts a comment that runs to the end of the line, outside strings.
- A number is a run of decimal digits; with a point and more digits,
  `3.25`, it is a decimal. A minus sign is the unary operator.
- A string is written in double quotes. Inside it `\n` is a new line, `\"` a
  quote and `\\` a backslash, read once from left to right; a backslash before
  anything else stays a backslash.
- A number written in the program must fit in 64 bits.
- A name starts with a letter or `_` and goes on with letters, digits and `_`.
  Names are case-sensitive.
- Operators: `+ - * / % == != < <= > >= = ( ) , [ ] { } :`, and `+% -% *%`
  for [machine words](#bytes-and-machine-words).

### Reserved words

These cannot be used as names of variables, parameters, souls, kinds,
rituals or moments:

```
afraid and anyone as back bond bring commitment confide cool end else
first for forgive from give goodbye hear heart if in intimacy into kind
knowingly leave length let mark me meet named not note number of or part passion
perform place promise recall return ritual runs say scar scars silence
soul tell time to trust wait warm while with word words world wound cry
ask telling listen read write append file seconds endure when hurts learn
keys json meaning whole fate now put remove lines send receive letters thank
hope hoping resentment toward apologize tenderly take distance jealous ashamed
before longing admit consent withdraw together apart guard crossings
is anxious avoidant secure eros ludus storge pragma mania agape knowingly deterministic chemistry love phase core lineage hash source written by
bytes durable interrupt
```

Common words such as `word`, `words`, `first`, `back` and `kind` are among
them; a program that wants a variable with such a meaning has to call it
something else.

### Contextual words

`elsewhere` and `machine` are not reserved names. The design assigns
`elsewhere` after `soul NAME is` to stage 2, and `machine` after `ask` to
stage 3; neither construct is implemented in stage 1. Existing declarations
such as `soul machine` remain valid.

The words of [bytes and machine words](#bytes-and-machine-words) are
contextual as well: `byte`, `u16`, `u32`, `u64`, `s16`, `s32`, `acquire`,
`release`, `low`, `signed`, `clz`, `ctz`, `popcount`, `bits`, `decimal`,
`copy`, `fill`, `at`, `bnot` and the operator words `band`, `bor`, `bxor`,
`shl`, `shr`, `sar`, `rotl`, `rotr`, `udiv`, `urem`, `ult` and `ule`, and the
operator `div` of [expressions](#expressions). Each of
them is read as a construct only where the construct fits, for example `byte`
followed by an offset or `low` followed by a number of bits, and stays an
ordinary name everywhere else, so `let low = 3` and `put u32 into list` mean
what they meant before. `bytes`, `durable` and `interrupt` are reserved;
`interrupt` names the kernel's interrupts ([Kernel platform](#kernel-platform)).
`on`, `entry`, `cpu`, `interrupts`, `dma` and `address` are contextual: `cpu`
is the processor's number only in a soul that has no variable of that name.
`arguments` is contextual in the same way: it is the program's
[arguments](#arguments-and-the-clock) only in a soul that has no variable
called `arguments`.

`pain` is contextual in the same way: `pain of S` reads the pain of a parting
([Leaving](#leaving)) only in a soul that has no variable called `pain`, and a
soul that has one keeps reading its variable.

The words of [regions, ports and C functions](#regions-ports-and-c-functions)
are contextual too. `region` and `port` begin the construct only when a
string, a bracket or a name follows them; `out` begins a statement only when
`u8`, `u16` or `u32` and a value follow it; `use c function`, and `gives`
after it, mean something only at the top of a program. `let region = 4` and
`say out + 1` keep their old meaning. `in u8 of p` begins with the reserved
word `in`, which no name can be.

## Values

| Value | Written | Notes |
|---|---|---|
| a whole number | `42`, `-7` | 64 bits, from −2⁶³ to 2⁶³ − 1; a result that does not fit is an error |
| a decimal | `3.25`, `1 / 4.0` | a 64-bit floating-point number |
| a string | `"hello"` | UTF-8; lengths and parts count characters |
| a list | `[1, "two", [3]]` | items counted from 1 |
| a map | `{"name": "ana", "age": 30}` | keys are words, kept in the order they were first written |
| bytes | `bytes 16` | a buffer of a fixed number of bytes, all zero at first; `say` shows them as hex ([Bytes](#bytes-and-machine-words)) |
| a region | `region "status page"` | bytes that view memory granted to the program, never a copy ([Regions](#regions)) |

A number is said, in `say`, when joined to a string and in JSON, by one rule,
so that two unequal numbers never look alike. A whole number is its plain
digits, `42` or `-7`. A decimal is said with the fewest significant digits
that read back to exactly the same decimal, and always with a point or an
exponent: `2.0`, `0.30000000000000004`, `2.0000333333333336`. It is written
with an exponent, as C's `%g` would write it with those digits, when its
exponent is at least the number of digits: `4500.0` is `4.5e+03`, `1e+20`
stays `1e+20`. Two different decimals therefore never print alike, and a
decimal never prints like a whole number, even when its value is whole: `2`
and `2.0` are equal under `==`, but they print differently. The one
exception is `nan`, which is not equal even to itself; `inf` and `-inf` are
written as such, and `-0.0` keeps its sign.

There are no booleans: a comparison gives `1` or `0`, and a condition is false
when it is `0`, `0.0`, the empty string, an empty list, an empty map or bytes
of length 0. A key
of a map, like the key of a [note](#notes), is turned into a word: `m[1]` and
`m["1"]` are the same.

What a soul keeps is its own. Storing a value in a variable or a note, telling
it, giving it to a ritual or keeping it as a scar makes a copy all the way
down, so a list can only be changed through the variable that holds it. A
region is the one exception: it is a view of memory the program was granted,
and every copy of it views the same memory.

The copy costs nothing until somebody changes it. Inside the runtime a kept
list or map is shared by everything that keeps it, and a change through one
variable first gives that variable a list or map of its own; the others go on
seeing the value as it was ([no-copy.md](design/no-copy.md)). Reading a note
or a map entry into a variable therefore takes the same time whatever the
size of the value, and the program sees no difference from a copy.

## Expressions

From the loosest binding to the tightest:

| Level | Operators | Notes |
|---|---|---|
| 1 | `a or b` | `1` if either is true, else `0`; `b` is looked at only if `a` is false |
| 2 | `a and b` | `1` if both are true, else `0`; `b` is looked at only if `a` is true |
| 3 | `not a` | `1` if `a` is false, else `0` |
| 4 | `== != < <= > >= ult ule` | one comparison per level; `a < b < c` is an error |
| 5 | `+ - +% -%` | left to right |
| 6 | `* / % div *% band bor bxor shl shr sar rotl rotr udiv urem` | left to right |
| 7 | `-a`, `bnot a` | numbers only |
| 8 | everything below, a name, a literal, `( … )` | |

`+` joins two values into a string if either of them is a string, joins two
lists into one, and adds numbers otherwise: `"pod " + 3` is `"pod 3"`,
`[1] + [2]` is `[1, 2]`. A whole number and a decimal together make a decimal;
`/` between two whole numbers still rounds down, `/` with a decimal divides
exactly. `a div b` divides and keeps the whole part, rounded down, whatever
sort of numbers `a` and `b` are: it is `whole of (a / b)`, so `7 div 2` and
`7.5 div 2` are both `3`, `-7.5 div 2` is `-4`, and `(t - t0) div 30000`
counts whole periods even when `t` is a decimal. It fails as `/` does, on
something that is not a number and on a division by zero. `==` and `!=` compare any two values
and a number never equals a string. `< <= > >=` need two values of the same
sort; strings compare by character code. `- * / %` need numbers; `/` and `%`
round towards minus infinity, and dividing by zero is an error.

A name standing alone reads a variable from the soul's memory, which may have
[faded](#memory). Reading a name that was never set is an error.

### About the soul itself and the run

| Expression | Value |
|---|---|
| `me` | the soul's own name |
| `runs` | how many times this program ran before ([Runs](#runs)) |
| `arguments` | the program's own arguments, a list of texts ([Arguments and the clock](#arguments-and-the-clock)) |
| `note k` | the note written under key `k` ([Notes](#notes)); an error if there is none |

### About another soul

`S` below is either the name of a soul written in the code or
`soul named <expr>`, a name computed while the program runs.

| Expression | Value |
|---|---|
| `trust S` | the trust this soul has in `S`, calculated with `warm to` and `cool to` |
| `intimacy S` | how close this soul feels to `S` |
| `passion S` | how much this soul is drawn to `S` |
| `commitment S` | how many promises this soul has made to `S` |
| `bond with S` | the name of the bond, from Sternberg's triangle ([Bonds](#bonds)) |
| `afraid of S` | `1` while this soul is afraid of `S`, else `0` |
| `scars of S` | while the relationship lives, how many small scars this soul carries from `S`; after it ended, `1` until the large scar from `S` heals, then `0` ([Leaving](#leaving)) |
| `pain of S` | how bright the large scar from `S` is now; `0` when the relationship has not ended or the scar has healed |
| `scar n of S` | the n-th small scar, counted from 1, or after the relationship ended `scar 1 of S`, the large scar at its present stage; an error if there is no such scar |
| `distance from S` | how far apart they have grown ([Distance](#distance-and-attention)) |
| `longing for S` | `1` while they are far apart (distance 2 or more) and passion is left |
| `resentment toward S` | `1` while this soul resents a wound `S` gave it |
| `ashamed before S` | `1` after wounding `S`, who had given this soul its heart, until it apologizes |
| `jealous of S` | `1` once `S`, who has this soul's heart, confided in someone else |
| `hoping for S` | `1` while this soul hopes for `S` |
| `letters from S` | how many letters from `S` have arrived and are not yet read |
| `consent from S` | `1` while `S` consents to this soul |
| `crossings with S` | how many times a boundary between them was crossed |
| `chemistry with S` | what their first meeting brought that nobody could work out: −1, 0 or 1 ([Chemistry](#chemistry)) |
| `love for S` | the love this soul has built with `S` ([Love is built](#love-is-built)) |
| `phase with S` | `"strangers"`, `"acquaintance"`, `"lust"`, `"attraction"`, `"attachment"` or `"love"` ([Love is built](#love-is-built)) |
| `note k of S` | the note `k` of another soul, if it lets this one in ([Boundaries](#boundaries)) |

All of them describe how this soul sees `S`; relationships are not symmetric.
A soul that has never met `S` sees nothing: zeros, `nothing yet`, no scars.

### Text

| Expression | Value |
|---|---|
| `length of s` | the number of characters in `s`, or of items in a list or a map |
| `part a b of s` | characters `a` to `b` of `s`, counted from 1, both included |
| `words of s` | the number of words in `s`, split on spaces |
| `word n of s` | the n-th word of `s`, or `""` if there is none |
| `place of x in s` | the position of the word `x` among the words of `s`, of an item equal to `x` in a list, or of the key `x` in a map; `0` if there is none |
| `number of s` | the number written in `s`, whole or decimal; an error if `s` is not a number |
| `lines of s` | the lines of `s`, as a list, without their endings |

### Lists, maps and JSON

| Expression | Value |
|---|---|
| `[a, b, …]` | a list |
| `{k: v, …}` | a map |
| `x[i]` | the i-th item of a list, the value under the key `i` of a map, or the i-th character of a string; an error if there is none |
| `keys of m` | the keys of a map, as a list |
| `json of v` | `v` written as JSON |
| `meaning of s` | the JSON in `s` read back: objects become maps, arrays lists; `true` is `1`, `false` `0` and `null` the empty string |
| `whole of x` | the whole part of a number, rounded down |

### Environment and time

| Expression | Value |
|---|---|
| `world e` | the environment variable named `e`, or `""` |
| `now` | the time, in seconds since 1970, as a decimal; `AMAE_CLOCK` changes it ([Arguments and the clock](#arguments-and-the-clock)) |
| `fate n` | a whole number from 0 to `n − 1`, as chance decides; `AMAE_FATE` fixes the chance for a run |
| `lineage` | the compilers that made this program, one line each ([Lineage](#lineage)) |
| `source` | the source this program was compiled from |
| `hash of x` | the SHA-256 of `x` as text, in hex |

The operand after `of` and `in`, and the indexes of `word`, `part` and
`scar`, are unary: a literal, a name, another of these expressions or
something in parentheses. `word i + 1 of s` is an error; write
`word (i + 1) of s`. The same holds for `note`: `note ("likes " + name)`.

### Bytes and machine words

Binary formats, such as a checksum, a hash or a page of WebAssembly memory,
need bytes and the arithmetic of a processor, which strings and checked
numbers do not give. A bytes value is a buffer of a fixed length; it is read
and written at offsets counted from 0, and every value of more than one byte
is little-endian. A machine operation takes whole numbers and works on their
64-bit two's-complement patterns: it wraps around instead of failing, and a
pattern above 2⁶³ − 1 is the negative whole number with the same bits. The
checked operators `+ - * /` keep their meaning, so a program that does not
use these words behaves as before.

| Expression | Value |
|---|---|
| `bytes n` | `n` bytes, all zero; `length of b` is `n` |
| `byte i of b`, `u16 i of b`, `u32 i of b`, `u64 i of b` | the unsigned value at offset `i`; `u64` gives the 64-bit pattern as a whole number |
| `s16 i of b`, `s32 i of b` | the same, sign-extended |
| `acquire u32 i of b`, `acquire u64 i of b` | an ordered load for memory shared with others; the offset must be a multiple of the width |
| `a +% b`, `a -% b`, `a *% b` | addition, subtraction and multiplication modulo 2⁶⁴ |
| `a band b`, `a bor b`, `a bxor b`, `bnot a` | and, or, exclusive or and not, bit by bit |
| `a shl n`, `a shr n`, `a sar n` | shift left, shift right filling with zeros, shift right keeping the sign; `n` is taken modulo 64 |
| `a rotl n`, `a rotr n` | rotation left and right, `n` modulo 64 |
| `a udiv b`, `a urem b` | unsigned division and remainder; dividing by zero is an error |
| `a ult b`, `a ule b` | unsigned `<` and `<=`: `1` or `0` |
| `low 8 of x`, `low 16 of x`, `low 32 of x` | the low 8, 16 or 32 bits of `x`, as a number from 0 |
| `signed 8 of x`, `signed 16 of x`, `signed 32 of x` | the same bits, sign-extended |
| `clz of x`, `ctz of x`, `popcount of x` | leading zero bits, trailing zero bits and one bits of the pattern; `clz of 0` and `ctz of 0` are 64 |
| `bits of d` | the IEEE-754 bit pattern of the decimal `d` |
| `decimal of bits w` | the decimal whose bit pattern is `w` |

A load or a store that reaches outside the buffer is an error that names the
width, the offset and the length, `u32 at offset 6 does not fit in bytes of
length 8`, and the line it happened on. An offset or a value of the wrong kind
is an error too: machine operations and stores take whole numbers, and
`bits of` takes a decimal.

Bytes are written with four statements, which change the bytes in a variable
or in an item of it (`in shelf[2]`):

| Statement | Effect |
|---|---|
| `put byte x at i in b` (and `u16`, `u32`, `u64`) | stores the low bits of `x` at offset `i` |
| `release u32 x at i in b`, `release u64 x at i in b` | an ordered store, on an offset that is a multiple of the width |
| `copy n from a at i to b at j` | copies `n` bytes of `a` from offset `i` to offset `j` of `b`; `a` may be `b` itself, and the two ranges may overlap |
| `fill b at i with x for n` | sets `n` bytes from offset `i` to the low 8 bits of `x` |

`put e into x` still adds to a list: the word after the width tells the two
apart, so `put u32 into list` puts the variable `u32` into `list`.

Bytes are copied like lists: storing them in another variable, telling,
sending or giving them to a ritual makes a copy, and only the variable that
holds them changes them. Bytes never [fade](#memory). Two bytes values are
equal when they have the same length and the same bytes; `<` and `+` with a
number are errors. `say` and `+` with a string show them as hex, two digits a
byte from offset 0, and `json of` writes the same hex as a string. `hash of b`
is the SHA-256 of the bytes themselves, so `hash of bytes 0` equals
`hash of ""`. A letter to a soul that lives elsewhere carries bytes as bytes.

## Statements

| Statement | Effect | Waits? |
|---|---|---|
| `let x = e` or `x = e` | stores `e` in the variable `x` | no |
| `durable x = e` | stores `e` in `x`, which never [fades](#memory) | no |
| `say e` | prints `e` and a new line to standard output | no |
| `cry e` | prints `e` and a new line to standard error | no |
| `meet S` | [meets](#meeting) `S` | until `S` meets back |
| `meet anyone as x` | meets whoever is looking for this soul; their name goes to `x` | until someone does |
| `tell S e` | [tells](#speaking-and-hearing) `S` the value of `e` | until `S` hears |
| `tell S e tenderly` | the same, gently: it puts no pressure on `S` and brings `S` closer | until `S` hears |
| `knowingly confide S e` | tells `S` a secret; only to a soul this one gave its heart to | until `S` hears |
| `hear S into x` | hears from `S` into `x` | until `S` tells |
| `hear anyone into x` | hears from whoever speaks to this soul first | until someone does |
| `hear anyone into x from y` | the same, and the speaker's name goes to `y` | until someone does |
| `hear world into x` | reads a line from [the world](#the-world) into `x` | while the world is slow |
| `warm to S` | trust in `S` grows by one | no |
| `cool to S` | trust in `S` falls by one, not below zero | no |
| `promise S` | commitment to `S` grows by one | no |
| `give heart to S` | gives `S` this soul's heart, and takes it from whoever had it ([Fidelity](#fidelity)) | no |
| `knowingly wound S` | wounds `S` ([Wounds](#wounds)) | no |
| `forgive S` | opens this soul to `S` again after a wound | no |
| `apologize to S for scar n` | apologizes for the wound that is `S`'s scar `n` ([Apologies](#apologies)) | no |
| `admit resentment toward S` | names this soul's resentment, which lets it go | no |
| `thank S` | gratitude: commitment to `S` grows, and `S` feels closer | no |
| `hope for S` | this soul hopes: its passion for `S` no longer cools | no |
| `take back heart from S` | takes back the heart given to `S` | no |
| `consent to S` | consents to doing things together with `S` | no |
| `withdraw consent from S` | withdraws it, even in the middle of something done together | no |
| `together with S` … `apart` … `end` | does something together with `S` ([Consent](#consent)) | until both consent and come |
| `guard k` | puts the note `k` behind this soul's boundary | no |
| `send S e` | sends `S` a letter, which arrives in its own time ([Letters](#letters-and-grief)) | no |
| `receive from S into x` | reads a letter from `S` | until one has arrived |
| `receive anyone into x from y` | reads the first letter that has arrived, and who wrote it | until one has arrived |
| `knowingly leave S` | leaves `S` for good ([Leaving](#leaving)) | no |
| `note k = e` | writes `e` down under the key `k` ([Notes](#notes)) | no |
| `recall a b …` | reads the variables, which keeps them from fading | no |
| `bring K named e` | brings a new soul of kind `K`, named `e`, to life | no |
| `perform R with a, b into x` | performs the ritual `R` ([Rituals](#rituals)) | while it lasts |
| `give back e` | ends the current ritual with the value `e` | no |
| `wait` | does nothing for one step | one step |
| `wait for silence` | waits until nobody else can do anything ([Silence](#silence)) | yes |
| `x[i] = e` | changes an item of a list or a map, however deep: `grid[2][1] = 9` | no |
| `put e into x` | adds `e` to the end of the list in `x` (or `x[i]…`) | no |
| `remove k from x` | takes item `k` out of a list, or key `k` out of a map | no |
| `put u32 x at i in b`, `release u32 x at i in b`, `copy …`, `fill …` | write [bytes](#bytes-and-machine-words) | no |
| `out u8 x to p` (and `u16`, `u32`) | writes the low bits of `x` to the port `p` ([Ports](#ports)) | no |
| `perform F with a, b` | calls the C function `F`, which gives nothing back ([C functions](#c-functions)) | no |
| `ask world c into x` | runs the command `c` and waits for what it prints ([The world](#the-world)) | until it ends |
| `ask world c telling t into x` | the same, with `t` as the command's input | until it ends |
| `listen to world c` | starts the command `c`; every line it prints comes to `hear world` | no |
| `read file f into x` | the whole file `f` | no |
| `read bytes file f into x` | the whole file `f`, as [bytes](#bytes-and-machine-words) | no |
| `write e to file f` | writes `e` into the file `f`, replacing what was there | no |
| `append e to file f` | adds `e` to the end of the file `f` | no |
| `wait e seconds` | sleeps for `e` seconds while the others live | while it sleeps |
| `endure` … `when it hurts as p` … `end` | lives through mistakes ([Enduring](#enduring)) | no |
| `goodbye` | ends this soul's life | — |
| `goodbye with e` | ends this soul's life; the program ends with the exit code `e` ([How a program ends](#how-a-program-ends)) | — |
| `mark m` | names this moment of the soul's life `m` | no |
| `return to m` | goes back to the moment `m` | no |
| `mark m 3` | names this moment `m 3`, one of the numbered moments `m` | no |
| `return to m e` | goes back to the numbered moment `m` whose number is `e` | no |

All the statements that name `S` need a soul that exists and is not this soul
itself. All of them except `meet` need a soul this one has met and has not
left.

### Blocks

```
if e                while e             first time
    …                   …                   …
else                end                 end
    …
end
```

`if` and `while` run their body when `e` is true. `first time` runs its body
only in the first run of the program ([Runs](#runs)). `else`, `end` stand alone
on their lines. A `while` has no `else`.

`mark` and `return to` move inside the code they are written in: a soul's
body, a kind's body or a ritual's. A moment can be marked once, and `return to`
needs a moment that is marked somewhere in the same code, before or after.

### Numbered moments

```
mark step 0
…
mark step 1
…
return to step (i % 2)
```

A moment can carry a number: `mark step 0` and `mark step 1` are two moments
of the same name, and `return to step e` goes back to the one whose number is
the value of `e`, worked out when the soul gets there. A soul chooses among
any number of ways on in one step this way, as an interpreter chooses the
code for the instruction it has just read; the interpreter in
[lib/wasm.amae](#libwasmamae) runs every WebAssembly instruction so.

The number of a moment is a whole number from 0 to 65535 written in the
program. The numbers need not come in order or without gaps, but each is
marked once. A name is either a single moment or a set of numbered moments,
never both, so `mark step` next to `mark step 0` does not compile, and
neither does `return to step` without a number when the moments called
`step` are numbered. Numbered moments belong to the code they are marked in,
as other moments do: `return to step e` needs at least one moment of `step`
marked in the same soul, kind or ritual.

When no moment has the number, the soul cannot go on, and that is an error
that it can [endure](#enduring). The same holds for a negative number and
for a value that is not a whole number at all, a decimal such as `1.0`, a
word or a list:

```text
amae: line 12, s: s has no moment step 4 to return to
```

## Rituals

```
ritual greet who, how
    tell soul named who how
    give back length of how
end

soul alice
    meet bob
    perform greet with "bob", "hello" into n
end
```

A ritual is performed by the soul that performs it: it meets, speaks and feels
as that soul and writes to that soul's notes. It does not see the soul's
variables. It starts with a memory that holds only its parameters, given in
order after `with`; it must get exactly as many values as it has parameters.

`give back e` ends the ritual and puts `e` into the variable after `into`, if
there is one. A ritual that reaches its `end` gives back `0`. Rituals may
perform other rituals and themselves; ten thousand rituals inside each other
is an error.

While a ritual lasts, the variables of the soul that performed it are held,
not aged: when the ritual ends they are as fresh as they were when it began.
A ritual that takes long does not make the soul forget what it was doing.

## Kinds and new souls

A `kind` is the code of souls that do not exist yet. `bring K named e` brings
one to life: a new soul named `e`, which must be a non-empty string that no
soul has yet, running the code of `K`. The new soul starts in the next round,
after every soul that already lived, and does not remember anything.

`soul named e` lets any statement or expression reach a soul whose name is
only known at run time:

```
let i = 1
while i <= 3
    bring worker named "w" + i
    i = i + 1
end
meet soul named "w2"
tell soul named ("w" + 2) "start"
```

`bring` takes a whole expression after `named`; `soul named` takes a unary
one, so a computed name goes in parentheses.

## Time: rounds and steps

Souls run side by side. The world goes in rounds; in every round every living
soul, in turn, takes one step: it tries the statement in front of it. A
statement that cannot be done yet (a meeting nobody answers, words nobody
hears) leaves the soul where it is, and it tries again next round.

The order of souls in a round is the order of their declarations, turned by
the number of runs: in run `n`, the souls start from number `n mod count`.
Souls brought to life later come after everyone, in the order they were born.

Every soul counts its own steps; a soul's step is a round in which it was
alive. Memory and passion fade with the soul's own steps, not with the
rounds of the world.

A step that `meet`, `tell` or `hear` completes also moves the other soul past
its own `meet`, `tell` or `hear`: the two do it together, in the step of
whichever of them came second.

## Meeting

`meet S` succeeds when `S` is at `meet` this soul (by name or by
`soul named`), or at `meet anyone`. `meet anyone as x` succeeds only with a
soul that is looking for this one by name; two souls that both meet anyone
never meet.

Two souls cannot meet when either has left the other or either is closed to
the other after a [wound](#wounds).

On meeting, both souls have met, both remember the moment, and passion grows
on both sides: by three at first sight (the first meeting, when both came to it
in the same round), by one otherwise.

## Speaking and hearing

A transfer happens when one soul is at `tell S` or `confide S` and `S` is at
`hear` that soul, at `hear anyone`, or at `hear anyone … from`. Both move on;
the value of the expression, evaluated by the speaker at that moment, goes into
the listener's variable.

A soul does not hear:

- a soul it has never met;
- a soul it is closed to after a wound;
- a soul it is afraid of;
- after either of them left the other.

`confide` is only allowed towards a soul this one gave its heart to; trying
it otherwise is an error.

`hear anyone` takes the first speaker in the order of the round who can be
heard. What a soul hears from another stays word for word only as an echo of
its own last 50 steps; anything older is forgotten whole, and its trace
remains in what the soul remembers last, in trust, intimacy and love. The last
value heard from the other is kept apart from the echo, for the scar a
[parting](#leaving) leaves.

### Answers and fear

Every soul counts how many times it has spoken to another without being
answered; call it pressure.

- When `B` hears `A` while `B` itself had been speaking to `A` unanswered,
  `A`'s words are an answer: intimacy grows by one on both sides, and `B`'s
  pressure on `A` is gone.
- Either way, `A`'s pressure on `B` grows by one.
- When `A`'s pressure on `B` becomes greater than `B`'s intimacy with `A`
  plus two, `B` is frightened: it stops hearing `A` for `3 + pressure` of its
  own steps, its passion for `A` falls by one, and `A`'s pressure starts again
  from zero.

So between strangers the third word in a row without an answer frightens
(it is still heard); between close souls it takes more.

## Relationships

Every soul has its own view of every soul it has met:

| Part | Starts at | Changed by |
|---|---|---|
| trust | 0 | `warm to` +1, `cool to` −1 (not below 0), a wound sets it to 0 |
| intimacy | 0 | +1 on both sides for an answer, halved by a wound |
| passion | 0 | +3 at first sight, +1 for a later meeting while it is below 6, −1 for fright, cools while apart, kept up by love |
| love | 0 | built once passion has been full, a little more for every 150 steps spent close ([Love is built](#love-is-built)) |
| commitment | 0 | `promise` +1, `leave` sets it to 0 |
| heart given | no | `give heart to` |
| closed | no | a wound, unless the heart was given; `forgive` opens |
| scars | none | wounds and leaving |

### Bonds

`bond with S` names the relationship by which of intimacy, passion and
commitment have reached 3:

| Intimacy | Passion | Commitment | Bond |
|---|---|---|---|
| | | | nothing yet |
| ✓ | | | liking |
| | ✓ | | infatuation |
| | | ✓ | empty love |
| ✓ | ✓ | | romantic love |
| ✓ | | ✓ | companionate love |
| | ✓ | ✓ | fatuous love |
| ✓ | ✓ | ✓ | consummate love |

Two strangers who meet at first sight start with passion 3: infatuation.

### Love is built

Passion and infatuation are the spark, not the love. Until passion has once
been full (3 or more), nothing is built. From then on, every 150 steps the two
souls spend close, in touch at least every 50 steps and with no resentment
between them, add to their love, and each such stretch adds `1 + love / 5`:
the more love has been built, the faster it grows. What it lives through
builds it too: an apology accepted where there is love adds one on both sides.
Love stops growing at 1,000,000,000,000,000, which a pair that stays close
reaches after about seven thousand answered words; it stays there.

The stronger the love, the more it shows:

- a soul is frightened only by more than `intimacy + 2 + love` unanswered words;
- intimacy, which fades without attention, does not fade below love;
- from 3, a wound no longer closes the soul, as if it had given its heart;
- from 6, a wound leaves no resentment, and words between them arrive at once,
  however far apart they have grown;
- passion, which cools without meetings, is kept at a quarter of the love, up
  to full: built love brings back the fire the spark began.

`phase with S` follows Helen Fisher's stages and goes on past them: `lust`
while passion is there alone, `attraction` when intimacy has come too,
`attachment` once love has reached 3, and `love` from 10. A long love moves
through Sternberg's names the same way: infatuation at first sight, romantic
love, consummate love with commitment; while the spark cools it may pass
through companionate love, and as the built love grows it brings the passion
back, and the love is consummate again, and stronger every year.

### Chemistry

Two souls that did everything right may still not fall in love. At their first
meeting a pair gets a chemistry of −1, 0 or 1, added to the passion of both;
it comes from who they are and from the lives the program has already lived,
so nobody can declare it or work it out from the code. A program's first life
has none: the first time, nothing stands in the way.

Infrastructure wants the same life every run. A program that starts with the
line `deterministic`, or runs with `--deterministic` or `AMAE_DETERMINISTIC`
set, has no chemistry; Amaenetes and the operators are such programs.

### Passion cools

For every 50 of its own steps since the last meeting, a soul's passion for
another cools by one, down to zero. Meeting again starts the count again.
Passion for a soul one has left does not change any more.

### Distance and attention

Two souls drift apart while nothing passes between them. For every 50 of its
own steps without a word, a letter or a meeting, a soul's distance from the
other grows by one; words from far away take that many rounds on their way
before they can be heard, and a letter arrives that many rounds after it was
sent. Words in flight are time passing, not a deadlock. Each meeting halves the
distance, so closeness comes back gradually.

Intimacy needs attention: it falls by one for every 100 steps without contact,
or every 50 while there is resentment. Trust does not fade; it is what the
language computes with.

### Feelings

Feelings happen in a relationship and change it.

| Feeling | Comes | Does | Goes |
|---|---|---|---|
| resentment | with a wound | answers no longer bring the two closer, and intimacy fades twice as fast | when it is admitted, or the wound apologized for |
| shame | after wounding someone who gave this soul their heart | `ashamed before` | with an apology |
| jealousy | when the one who has this soul's heart confides in another | passion grows by one, intimacy falls by one | stays |
| longing | while far apart with passion left | `longing for` | when they are close again |
| gratitude | `thank S` | commitment grows, and `S` feels closer | stays |
| hope | `hope for S` | passion for `S` no longer cools; a lament says that it still hopes | stays |
| tenderness | `tell S e tenderly` | the word puts no pressure on `S` and brings `S` closer | — |

### Apologies

An apology names the wound it is for: `apologize to S for scar n`, where `n`
is the number of the scar `"wounded by <this soul>"` among `S`'s scars from this
soul. An apology without `for` does not compile, and one for a scar that is not
a wound this soul gave is an error. `S`'s resentment goes, this soul's shame
goes, `S`'s trust grows by one, and `S` keeps one more scar:
`"<this soul> apologized for: wounded by <this soul>"`. The wound stays.

### Wounds

`knowingly wound S` changes how `S` sees this soul: `S`'s trust drops to zero, its
intimacy is halved (rounded down), it keeps the scar
`"wounded by <name>"` and it resents the wound. If `S` had not given its heart to this soul, `S` is
also closed: it will not hear this soul and will not meet it until it
forgives. If it had, it stays open: the heart given is what lets a
relationship survive a wound.

A wound, like the other events of a relationship (an apology, a heart given to
someone else), leaves a small scar. Small scars do not fade and keep their
numbers, so `apologize to S for scar n` can always name the wound, but they
live only as long as the relationship: when it ends, the small scars of both
sides are deleted. A wound from a soul also takes back what this soul had
eased toward it, as [Leaving](#leaving) describes.

### Leaving

`knowingly leave S` is final for both. This soul's commitment to `S` becomes
zero. Neither can meet, tell or hear the other again; trying to from the side
that left is an error, the other side simply waits forever.

A relationship ends when one of the two leaves the other, or when a soul ends
while the other still has letters from it that it has not read
([Letters and grief](#letters-and-grief)). A soul that simply ends does not end
its relationships. When a relationship ends, the small scars of both sides are
deleted, and each side keeps exactly one large scar from the other. While the
scar is detailed, its text is `"<name> left: <last words>"` for the soul that
was left and `"left <name>: <last words>"` for the soul that left. The last
words are the last value this soul heard from the other; when it never heard
anything, the text has no colon and no words.

How bright the scar is when it is made, B0, is counted once from the values
just before the parting: the bond, `love + intimacy + passion + commitment`,
times the pain of the parting. Leaving hurts 1. Being left hurts 2, one more
if it was sudden (distance 0 and no resentment), and one more if the one who
left had made promises to this soul (commitment above 0), which leaving
breaks. The pain is doubled when this soul had given its heart to the other.

The present brightness B starts at B0 and falls by one every 50 × B of the
soul's own steps, so a bright scar fades slowly: about 25 × B0² steps until it
is gone. Every time the soul builds more love with another soul, all its
fading large scars lose one more. A scar only goes down in stages. While
B > B0 / 2 it is detailed; once 0 < B ≤ B0 / 2 it becomes a feeling, its text
shrinks to `"<name> left"` or `"left <name>"` and the words are let go; at
B = 0 it has healed and is deleted. A scar with B0 = 1 is a feeling from the
start. `pain of S` reads B.

Some scars never heal. This is decided once, when the scar is made: let h be
the first four bytes of the SHA-256 hash (the one `hash of` gives) of
`"<soul>|<S>|<detailed text>"`, read as a big-endian number; the scar does not
heal if `h mod 1000 < 1000 × (B0 + 10) / (B0 + 100)`. That is about 11% of
scars with B0 = 2, 18% with B0 = 10 and 54% with B0 = 96. Nothing random and
no chemistry takes part, so the same program leaves the same unhealing scars
on every run and in every kernel, with or without `deterministic`. An
unhealing scar keeps its brightness B0 and its detailed text, and new love
does not wear it. A soul carries at most three. A fourth pushes out the
dimmest by B0, the oldest among equals, which from then on fades as usual from
its present brightness and keeps its stage until it fades.

An unhealing scar from `S` makes the soul guarded toward souls like `S`: souls
of the same kind as `S`, or, when `S` had no kind, souls with the same ways of
loving. Toward such a soul `T`, `warm to T` adds trust only every second time,
each stretch of built love adds half of what it would, and at least 1 every
second stretch, and trust in `T` stays at or below 10 − 2 × the number of
unhealing scars from souls like `T`. Nothing is forbidden; it is only slower
and capped.

Guardedness passes through new experience, not through time. For every two
stretches in a row (the stretches of [Love is built](#love-is-built)) in which
`T` was warm to this soul at least once and did not wound it, the cap on trust
in `T` rises by one, up to 10; the cap toward other souls like `S` stays where
it was, and a stretch without warmth from `T` starts the count again. When the
love built with `T` reaches 5 and `T` has never wounded this soul, the scar
stops making the soul guarded at all, toward every soul like `S`, though it
stays detailed and unhealing. If `T` wounds this soul, the cap it raised falls
back, and a scar that was eased through `T` guards again.

With `--feelings`, the line of a pair whose relationship ended gets `pain N`,
the line of a pair this soul is guarded in gets `guarded by <S>` for each scar
that guards it, and each unhealing scar gets a line of its own,
`<soul> carries <S>: pain B0, unhealing`, followed by `, eased by <T>` once
love with `T` has eased it.

## Memory

What a soul keeps of its relationships is bounded. An echo holds at most the
values heard from one soul in 50 of its steps; small scars are no more than the
events of a living relationship; a large scar holds a name, two numbers and at
most the last words, which it lets go of when it becomes a feeling; and a soul
carries at most three scars that never heal. A soul that never leaves keeps
only the echoes and the small scars.

Variables fade. A variable remembers the step it was last touched: set by
`let` or by an assignment, filled by `hear`, `meet anyone as` or `into`, or
read. When it is read, every full 50 of the soul's steps since then take
something away:

- a number loses its last digit, which becomes zero: after 50 steps 1999 is
  1990, after 100 it is 1900;
- a string loses its last character: after 50 steps `"hello"` is `"hell"`;
- a decimal loses its last digit after the point first, then its whole digits;
- a list loses its last item, a map its last key.

The faded value is what the soul remembers from then on, and reading it
touches it again. `recall a b` reads the variables only to keep them fresh.
A loop that runs long touches its counter every turn and is safe; a variable
the loop does not use fades while it runs.

Parameters of a ritual are fresh when the ritual starts, and the variables of
the soul that performs it are held while the ritual lasts.

Some state must not fade: a count of what was sent, an offset into a buffer,
anything a later decision depends on exactly. `durable x = e` declares such a
variable. A variable declared durable anywhere in a soul, kind or ritual is
durable everywhere in it: later assignments `x = e` keep it durable, and it is
never touched by fading, however long nobody reads it. Bytes never fade
either, whatever variable holds them; a list that holds bytes still loses its
last items.

### Fading the compiler can see

The compiler warns, on standard error, about a variable it can see fading
before it is read; the program compiles as before, and the exit code does not
change. It counts the fewest steps the soul can take between the instruction
that last touched the variable and the one that reads it. Every instruction on
the way is one step, including the test of an `if` or a `while`. A ritual the
soul performs is one step, because the soul's variables are held while the
ritual lasts, and a ritual's parameters are set one step before its first
instruction. `hear`, `meet`, `wait` and the other waits count as one step,
although they may last longer. A block that may not run counts only its first
step, and what is touched inside it counts as touched at its end. When the
count reaches 50, the compiler warns:

```text
amae: line 54 of prog.amae: warning: x is read at least 50 steps after it was last touched, at line 4, and fades every 50 steps: recall it sooner, keep it in a note, or declare it durable
```

It also warns about a variable touched before a `while` and read after it when
the loop, its test included, neither reads, sets nor recalls the variable,
because a loop can run for any number of steps:

```text
amae: line 9 of prog.amae: warning: count was last touched at line 4, before the loop at line 6, which does not touch it; the loop can run long enough for count to fade: recall it in the loop, keep it in a note, or declare it durable
```

A loop inside a block that may be passed by, such as an `if` that ends with
`give back`, does not count after that block. Durable variables are never
warned about, and neither are variables the compiler sees holding bytes: one
made by `bytes n`, or the buffer of a load, a store, a copy or a fill. A `return
to`, with a number or without, is one step like any other instruction, and
every moment, numbered or not, counts as a place where everything was just
touched, because the soul can come back to it from anywhere. The
compiler does not see how long a soul waits, the doubts of an anxious soul or
a loop built with `mark` and `return to`, numbered moments included, so it can
miss a fade it cannot count. The warnings come once the program has compiled; `tc` tells the
compiler the name of the program's file, so that the warnings name it, and
`AMAE_FADE_WARNINGS=0` silences them.

### Remembering rewrites

A memory cannot be read without being rewritten. When a soul reads a variable
that has faded, what was lost is filled in from the end of what the soul heard
last, if that was the same kind of thing: a number's lost digits from the last
digits of the number it heard, a string's lost letters from the end of the
string it heard. A soul that remembered the year 1999 and last heard 47 recalls
1997; one that heard nothing, or heard words, recalls 1990.

### Notes

`note k = e` writes `e` down under the key `k`, turned into a string: `note 1`
and `note "1"` are the same note. Notes never fade, they belong to the soul,
and rituals performed by the soul share them. Reading a note never written is
an error. Notes are how a Amae program keeps tables: `note ("likes " + name)`.
Reading a note does not copy it: `let record = note "record"` shares the
value with the note until one of them changes, so a large note can be read
on every step ([Values](#values)).

## Runs

Amae remembers how many times every program has run. Before a program
starts, it looks up the SHA-256 of the source it was compiled from in
`~/.amae/history.json` (or the file named by `AMAE_HISTORY`), takes the
count it finds as `runs` and writes back one more. Changing the program by a
single character makes it a new program that has never run.

`runs` is `0` the first time, `first time` blocks run only then, and the
order of souls in a round turns by one with every run, so a program with
several souls never lives the same life twice in a row.

## The world

`hear world into x` reads one line, without its line ending, from what the
world says: standard input, and every command the program listens to. At the
end of all of them it gives the number `0`, so a loop `while line != 0` reads
to the end. The world is not a soul: it cannot be met, told or wounded.

Off hosted, someone else says the world. On wasm the host does, with two
world events of its own (`runtime/wasm/events.h`): kind 64,
`{u32 source, u32 n, n bytes, zero padding to four}`, carries bytes the world
said, and kind 65, `{u32 source}`, ends the world; the source is always 0.
Both are only taken in, `amae_step` answers 1 (more), and a continue event
runs the rounds that hear them. The world is open from the start, so a host
that has no world sends kind 65 right after the start event; until it does, a
soul that hears the world waits. The reference hosts are the world with
`--world=FILE` (`-` is standard input): they hand the file over in pieces of
at most 4096 bytes and then end the world, and a journal records and replays
those events like any other. On bare the kernel asks the board through
`long bare_world_read(char *buf, size_t cap)` (`runtime/bare/io.h`) before
every event it hands the core and, while a soul waits to hear, once a
millisecond; it gives the bytes received, 0 when nothing more has come yet,
or -1 once the world has fallen silent. The default reads COM1's receive
line and takes the byte `0x04` (end of transmission) as the end of the
world; a board that links its own `bare_world_read` replaces it. Only an
image of one instance has a world: with several instances or with slots the
world is silent, and `hear world` gives `0` at once. The kernel platform has
no world, and the compiler refuses `hear world` there. `ask world` and
`listen to world` stay hosted only.

`listen to world c` starts the command `c` with `/bin/sh`; each line it prints
is one more thing the world says. A soul waiting for the world is not stuck:
if nobody else can move, the whole world waits for the next line instead of
ending. So does a soul that sleeps with `wait n seconds`. When the program
ends, the commands it listens to end with it, and so does everything they
started.

`ask world c into x` runs `c` with `/bin/sh` and waits for it to end; `x`
gets everything it printed, without the last line ending. With `telling t`,
the command reads `t` as its input. A command that ends with an exit code
other than 0 is an error, which the soul can [endure](#enduring); the error
says what the command printed on standard error.

`read file`, `write … to file` and `append … to file` read and write whole
files; paths are relative to where the program runs. `read bytes file f into x`
reads the same file as bytes, so a binary format, such as the TZif files of
`/usr/share/zoneinfo`, is read with `byte i of x` one byte at a time; an empty
file gives `bytes 0`.

### Silence

`wait for silence` waits until no soul can do anything: everyone else is
waiting for someone, and nobody can be met, told or heard. Then every soul
waiting for silence moves on, together, in the same round. A soul that waits
for silence while the world still has something to say waits for the world
first.

This is how a Amae program knows that a computation spread over many souls
has settled: the scheduler in `amaenetes.amae` waits for silence and then
asks every pod where it lives.

## Before souls meet

The compiler looks at what souls will do to each other before they ever
meet, and refuses three things.

### What cannot be undone

A confession, a wound and a leaving cannot be undone, so they are only done
knowingly: `knowingly confide S e`, `knowingly wound S`, `knowingly leave S`.
Without the word the program does not compile. Forgiving is possible after
them; the scar stays.

### Dialogues

When two souls name each other in their code, the compiler reads what each
of them does with the other, in order: meetings, words said and heard, things
done together. The two must fit: a meeting answers a meeting, words told
answer words heard, `together` answers `together`. Two souls that both wait to
hear, or both speak first, or one of whom says something the other never
listens to, cannot get along, and the program does not compile:

```
amae: line 3: a and b cannot get along: here a tells b, but at line 7 b tells a
```

Only what is certain is compared: a soul whose partners the code cannot tell
(one that performs rituals, meets or hears strangers, or marks moments) is
not, and neither is anything inside `if`, `while` or another block. After a
wound, a leaving or a `goodbye`, the rest is the souls' story, and the
compiler stops comparing.

### Fidelity

A heart is given to one at a time. A soul whose code gives its heart to two
different souls by name, and never takes it back with `take back heart from`,
does not compile. When it happens at run time anyway, through a computed name,
the heart moves: the one who had it loses it and keeps the scar
`"<giver> gave their heart to <new>"`, and the giver keeps `"gave my heart to
<new>"`. Both know.

## Ways of loving

```
soul ana is anxious and agape
kind pod is avoidant
```

A soul or a kind may say how it loves; the souls of a kind love the way the
kind does. Attachment styles are ways of waiting, the styles of John Alan Lee
are ways of feeling.

| Style | What changes |
|---|---|
| `secure` | nothing: the rules as written |
| `anxious` | every fourth step it spends asking whether the other is still there, and the asking presses on them |
| `avoidant` | it comes to a meeting and hears words only after it has waited two rounds, even when it was ready |
| `eros` | passion at first sight is 5, not 3, and cools twice as fast |
| `ludus` | its promises bring no commitment, so the soul it leaves is not deceived; its passion cools and its loves are short, so its scars are weak and fade fast |
| `storge` | trust grows by one for every second `warm to`; `cool to` takes nothing, and a wound only halves its trust |
| `pragma` | it gives its heart only where it trusts at least 3; trying otherwise is an error |
| `mania` | it asks like an anxious soul, and is jealous of every word the one who has its heart says to another, twice as much |
| `agape` | a wound does not close it, and it holds no resentment |

An unknown style does not compile.

## Consent

```
together with ben
    …               done together
apart
    …               if it stopped halfway
end
```

What two souls do together they do only with the consent of both. A soul
gives it with `consent to S` and takes it back with `withdraw consent from S`.
`together with S` waits until `S` is at `together with` this soul and both
consent; then both go in. Whatever happens inside, each soul goes on with its
own steps; at the `end` of the block each waits for the other, and both go on
only when both have come, so what is done together is done by both or by
neither.

Consent can be withdrawn at any moment, by either soul, even in the middle. If
it is, or if one of them leaves or is gone, both stop wherever they are, let
go of the rituals they were in, and go to `apart`. A block without `apart`
simply ends.

## Boundaries

A soul reads another soul's note with `note k of S`, if `S` lets it in: a note
in the open needs `S`'s calculated trust (`S` has warmed to this soul at least
once); a note `S` keeps behind its boundary with `guard k` opens only to a soul
`S` gave its heart to, and every crossing is seen by both: `crossings with S`
grows on both sides. Without that, reading is an error that names the
boundary.

## Letters and grief

`send S e` writes `S` a letter and goes on at once; it does not wait for `S`. The
letter arrives after as many rounds as the two are far apart, and waits until
`S` reads it with `receive from` or `receive anyone`. Letters are kept even after
the one who wrote them is gone: they cannot be stopped, only read. Whatever a
soul has not read of the letters from a soul that ended or left it does not
become scars of their own when it ends: the letters fold into the one large
scar from that soul, and when that soul had ended without leaving, they end the
relationship as if it had left.

## Enduring

```
endure
    …
when it hurts as pain
    …
end
```

A mistake ends the program, unless the soul that makes it is inside an
`endure`. Then the soul goes on after `when it hurts as pain`, with the reason
in `pain`, a string such as `"there is no item 5 in a list of 1"`. Whatever went
wrong inside, however deep in rituals, the soul comes back to the ritual where
it endured, and the rituals it was in are let go, their memories with them.
A mistake made while a soul hears another (in the value the speaker computes)
is the listener's to endure.

## Learning

```
learn "kube.amae"
```

At the top of a program, outside any soul, `learn` brings in the kinds and
rituals of another file, as if they were written there. The file is looked
for next to the program (`AMAE_DIR`, set by `bin/tc`), then in the library
(`AMAE_LIB`, `lib/` by default). A file learned twice is learned once. A
mistake in a learned file names it: `line 7 of kube.amae, s: …`. The
learned files are part of the program's source, and so of the history of its
runs.

A program that learns a file names its own file in every message as well,
because a bare line number could then be read as a line of either file. When
`prog.amae` learns `kube.amae`, a run-time error on line 12 of the program
reads `amae: line 12 of prog.amae, s: …`, one on line 7 of the library reads
`amae: line 7 of kube.amae, s: …`, and compile-time mistakes and warnings
are named the same way. The line is always the line in that file, not in
the merged program. The program's file name comes from `AMAE_SOURCE`, which
`bin/tc` sets to the name of the source file; a build that pipes the program
into `build/tc-core` should set it too, or the program's own lines stay
unnamed (`line 12, s: …`) while the library's are still named. A program
that learns nothing keeps the short form `line 12, s: …`. The messages are
the same on every platform that prints them (hosted, bare and wasm); the
kernel platform's fault report carries the file as `line=12 file=kube.amae`.

## Regions, ports and C functions

An operating-system kernel written in Amae has to read memory it did not
allocate, talk to devices through I/O ports and run the few instructions a
language should not own. Amae gives it three ways to do so, each checked: a
region is a window on memory with bounds and rights, a port belongs to a
range granted to the program, and a C function is declared with the kinds of
its values and reached only through a check of them. A program reaches no
other memory and no other port, and it has no pointers.

What a program is granted depends on where it runs. Hosted, the grants come
from the file `AMAE_REGIONS` names, so the code that will run in a kernel can
be tested as an ordinary program; in the kernel they come from the partition
table. The bare test kernel grants nothing, so `region` and `port` fail there
at run time. A WebAssembly module reaches the machine only through its seven
imports, and the compiler rejects every construct of this section for wasm:

```
amae: line 5: region needs memory granted to the program, and the wasm platform has none;
build it for hosted or bare: a WebAssembly module reaches the machine only through the seven amae imports
```

### Regions

| Expression | Value |
|---|---|
| `region "NAME"` | the memory granted under that name, as bytes; an error when none is |

A region is read and written with the operations of
[bytes](#bytes-and-machine-words): `u32 8 of r`, `put u32 x at 8 in r`,
`acquire` and `release`, `copy` and `fill`. It differs from bytes in one way:
it is a view, so assigning it, giving it to a ritual, putting it in a list or
sending it as a letter binds the same memory, and a store through any name of
a region reaches the memory every other name sees. `copy n from r at i to b
at j` is how bytes leave a region for a buffer of the program's own.

Every access is checked against the grant before it happens, and a refused
access changes nothing:

- an access outside the region: `u32 at offset 4094 does not fit in region
  "shared" of length 4096`;
- a store, `copy` or `fill` into a region granted read-only: `byte at offset 0
  is a write into region "table", which is granted read-only`;
- a region that holds a device's registers (MMIO) takes only aligned 32-bit
  loads and stores, each a single access of the machine; any other width, an
  unaligned offset, `copy` and `fill` are refused: `u16 at offset 4: region
  "storage" holds a device's registers and takes only aligned u32 accesses`;
- a name nothing is granted under: `no region "apic" is granted to this
  program`. No region ever maps the local APIC.

Each is an error with the line, which `endure` can catch. `say` shows a
region by its name, `region "shared"`, rather than by its bytes; two regions
are equal when they are the same region, a region never equals bytes of its
own, and `hash of r` hashes what `say` shows. `length of r` is its length.
Like bytes, a region never fades. A letter to a soul that lives elsewhere
carries a region by its name, and the other instance binds the region of that
name granted to it, which is the same memory when the two share the grant; a
letter naming a region the other instance is not granted is dropped.

### Ports

| Expression | Value |
|---|---|
| `port "NAME"` | the first port of the range granted under that name, a whole number |
| `in u8 of p`, `in u16 of p`, `in u32 of p` | the value read from the port `p` |

| Statement | Effect |
|---|---|
| `out u8 x to p`, `out u16 x to p`, `out u32 x to p` | writes the low 8, 16 or 32 bits of `x` to the port `p` |

A port is a whole number, so `port "com3" + 5` is the sixth port of the
range. `in` and `out` reach every port of every granted range and nothing
else: all the ports an access of its width touches must lie in one range, and
`out` needs a range granted for writing. A refused access is an error with
the line: `in u8 at port 1008 is outside every port range granted to this
program`, `out u8 at port 1544 is a write into port range "pm timer", which
is granted read-only`. `in u8 of p + 1` is `(in u8 of p) + 1`; write
`in u8 of (p + 1)` for the next port.

### The grant file

Hosted, `AMAE_REGIONS` names a file with one grant a line. Fields are
separated by commas, and `#` begins a comment:

```
# name,       size, rights,  backing file
status page,  4096, rw,      status.bin
table,        1056, r,       table.bin
storage,      4096, rw mmio, storage.bin
# port NAME,  first port, count, rights, backing file
port com3,    1000, 8,      rw,    com3.bin
```

A region takes its name, its size in bytes, its rights and the file that
backs it; a port range takes `port` and its name, its first port, the number
of ports, its rights and its file. Numbers are decimal or, with `0x`,
hexadecimal. Rights are `r` (read-only) or `rw`; a region whose rights end in
` mmio` holds a device's registers. A backing file is named relative to the
directory of the grant file and must hold at least the bytes of the region,
or one byte a port. It is mapped shared: a store through a region reaches the
file at once, and `in` and `out` read and write the byte of each port in it,
little-endian across wider accesses. A program reads the file the first time
it asks for a region or a port; a file it cannot use is an error with its
line, for example `AMAE_REGIONS grants, line 3: region "x" is granted twice`,
and no grant is made. Without `AMAE_REGIONS` nothing is granted.

### C functions

```
use c function NAME
use c function NAME T1, T2, … gives T
```

At the top of a program, like `learn`, `use c function` declares a function
of a C object linked into the program. Each `T` is `whole`, `decimal` or
`bytes`, and a function gives back `whole`, `decimal` or, without `gives`,
nothing; it cannot give back bytes. The name is written with lowercase
letters, digits and `_`, and a program reaches the C symbol `amae_c_NAME`, no
other: `NAME` cannot reach an arbitrary function of the C library.

| Amae | C |
|---|---|
| `whole` | `int64_t` |
| `decimal` | `double` |
| `bytes` | two parameters, `uint8_t *` and `size_t`, valid only during the call |
| `gives whole`, `gives decimal`, nothing | `int64_t`, `double`, `void` |

`use c function mix whole, decimal, bytes gives decimal` therefore declares
`double amae_c_mix(int64_t, double, uint8_t *, size_t)`. A function that
gives nothing back is called with `perform NAME with a, b`, or `perform NAME`
when it takes nothing; one that gives back a value is called in an expression
with `NAME of a, b`, or `NAME` alone when it takes nothing. Each value of
`NAME of a, b` binds like the value of `length of`, so `add of 1, 2 * 10` is
`(add of 1, 2) * 10`. The C function may change the bytes it is given, and
the change is seen through the variable that holds them; a region given to
it is the region's memory itself. It must not keep the pointer.

The compiler counts the values: a call with the wrong number of them, a
`perform` of a function that gives a value back, or a function that gives
nothing used in an expression is a compile error. The kinds of the values are
checked when the call happens, before the C function runs, and a wrong one is
an error with the line that `endure` can catch: `the C function add takes a
whole number as value 2, not 2.5`. A decimal is not turned into a whole
number, nor the other way round.


On the kernel platform the following declarations reach the handoff:

```amae
use c function kl_ho_stop_cpus bytes gives whole
use c function kl_ho_start_partition bytes gives whole
```

Pass a `SIZEOF_SO_HANDOFF_REQ` byte buffer laid out with the
`SO_HANDOFF_REQ_*` offsets from `lib/kernel/layout.amae`. The C ABI is
`int64_t amae_c_kl_ho_NAME(uint8_t *request, size_t length)`; a wrong length
returns -22 without entering the handoff. The buffer is borrowed only for
the call. All fields are little endian. Fill target base, size, CPU count
and APIC IDs from the partition table (widen each u8 ID to a u32
request entry); use the caller's scratch area,
the table's BSP APIC and PM timer device, and the spec's trampoline and
park pages. For start, supply the selected image address and size (or an
entry and `HANDOFF_F_NO_COPY`), generation, reason, starter and table address.
The handoff validates the request and returns its signed status unchanged:
stop returns 0 on success; start returns the number of processors started,
or a negative error. Run relief on processor 1 because start may block for
10 seconds. Authorization, silence detection and restart policy remain in
Amae; these calls do not update the partition table or choose an image.
`pf_machine` remains unsupported on this platform.

The object is linked with `--link`, on hosted and bare:

```
cc -c -O2 functions.c -o functions.o
bin/tc program.amae --link functions.o
bin/tc --platform=bare program.amae --link functions.o -o program.o
bin/run-bare --link functions.o program.amae
```

For bare, compile the object freestanding, as `bin/tc` compiles the program
(`-ffreestanding -fno-builtin -fno-stack-protector -mno-red-zone -fno-pic
-fno-pie`). A function that no linked object defines is an error of the
link: hosted, the linker reports an undefined reference to `amae_c_add`; bare,
`bin/tc` refuses the object with `amae: amae_c_add is declared with use c
function, and no object given with --link defines it`. In the operating
system's kernel the bridge reaches only the few functions of the kernel layer
that need an instruction Amae does not have; everything that decides stays in
Amae.

## How a program ends

| Exit code | When |
|---|---|
| 0 | every soul reached its end or said `goodbye` |
| `e` | every soul reached its end, and the last to say `goodbye with e` said this number, from 0 to 255 |
| 1 | an error: a mistake in the program or something a soul cannot do |
| 2 | everyone left is waiting for someone and nobody can move |
| 4 | the world ran out of patience ([Constants](#constants)) |
| 64 | the program was called wrongly |

When everyone is waiting, Amae laments on standard error:

```
the end.
bob is still waiting for alice, who left
carol is still waiting for anyone at all
```

An error names the line and the soul:
`amae: line 7, alice: alice can confide only in someone they gave their heart to`.

## The command line

```
make                                build the compiler, build/tc-core, from the seed
bin/tc program.amae              compile a program to ./program
bin/tc program.amae -o path      compile it to path
bin/tc program.amae -c           print the C the compiler makes of it
bin/tc program.amae --link f.o   link f.o, which defines the program's C functions
./program                           run it; the world is its standard input
./program a b                       run it with the arguments "a" and "b"
./program --feelings                run it, then print every relationship
./program --patience=N              give up after N rounds; 0 never gives up
./program --deterministic           no chemistry, the same life every run
./program --lineage                 say which compilers made it, and stop
./program -- --a                    everything after -- is an argument, here "--a"
bin/tc compiler.amae --give-heart
                                    rebuild the heart of the compiler
bin/tc compiler.amae --give-heart --forgive
                                    rebuild it after a wound
make ddc                            the seed and the living compiler remember each other
```

`bin/tc` and `make` run the compiler with `--patience=0`, because compiling a
large program takes more rounds than the default patience allows.

`--feelings` prints, on standard error, one line per soul and soul it met:

```
alice -> bob: romantic love; trust 3, intimacy 4, passion 3, commitment 0, scars 0, heart given
```

A program that does not compile ends the compiler with exit code 1 and the
reason: `amae: line 4: expected 'of'`.

### Arguments and the clock

Every word of the command line after the program's name that does not begin
with `--` belongs to the program, and so does every word after a lone `--`.
`arguments` gives them in their order as a list of texts; a program started
without any gets an empty list. The runtime's own flags (`--feelings`,
`--patience=N`, `--deterministic` and `--lineage`) may stand before, between
or after the arguments and never appear among them. Any other word that
begins with `--` is still an error: the program ends with exit code 64 and
`unknown flag --x` on standard error before any soul lives.

```amae
written by "amae"

soul reader
    let given = arguments
    if length of given > 0
        say "first: " + given[1]
    end
end
```

`./reader protocol 0` says `first: protocol`. Every platform gives the same
list: hosted takes the process's arguments, bare the words of the boot command
line that are not `NAME=value` pairs (those are the environment), wasm the
arguments of the start event, so a module started with `protocol 0` gets
`["protocol", "0"]`. The kernel layer starts its worlds with `--patience=0`
alone, and `arguments` is empty there.

The environment variable `AMAE_CLOCK` changes what `now` and
`wait n seconds` count. Unset, `now` is the wall clock in seconds since 1970.
A number fixes the time at that many seconds: `now` gives it on every call,
and a `wait` never ends, which suits tests of programs that print the time.
`AMAE_CLOCK=monotonic` makes `now` the clock the platform's events and timers
run on, which no one can set back: `CLOCK_MONOTONIC` on hosted, so `now` counts
from an arbitrary moment such as the boot of the machine; the time of the
latest event on wasm, which the host gives in every event; the processor's
time-stamp counter since boot on bare. Differences of `now` and every `wait`
then follow that clock, so a program measures intervals correctly even when
the wall clock is moved, and on wasm a journal of events replays them exactly.

A sleeping soul does not look at the clock in every round while the others
live. After a look that tells it to sleep on, it sits out as many rounds as
the last rounds took to spend a quarter of the time it has left, but never
more than 256 rounds or about half a millisecond, and its steps go on counting
as before. It therefore wakes at most that much after its time, within the
millisecond every wait allows. When nobody else can move, it looks again in
the next round, before the world waits for time; a clock that has not moved
since the last look, such as a fixed `AMAE_CLOCK`, makes it look in every
round as before.

## Bare platform

`bin/tc --platform=bare program.amae -o program.o` produces an x86-64
freestanding object exposing `const Program *amae_program(void)`, without
`main`. `AMAE_PLATFORM=bare` has the same effect. Options work on either side
of the source, `--help` lists them, and an unknown option exits 64 with an
`amae: usage:` line. The compiler remains hosted.

Use `make bare PROG=program.amae` to link a Multiboot image, and
`make run-bare PROG=program.amae ARGS="--feelings amae.runs=1"` to boot it.
Prerequisites and manual commands are in the [README](../README.md#bare-platform).
`make run-bare` prints `exit N`. Use `bin/run-bare program.amae [ARGS...]`
to build, boot, stream COM1/COM2, and return the COM4 exit code (0–255);
`bin/run-bare --link f.o program.amae` links the object that defines the
program's [C functions](#c-functions). The test kernel grants no
[region or port](#regions-ports-and-c-functions), so `region "NAME"` and
`port "NAME"` are errors at run time there.

`hear world into x` reads the world on COM1, which ends with the byte `0x04`
([The world](#the-world)). With QEMU, `-chardev file,id=world,path=out.txt,input-path=in.txt -serial chardev:world`
in place of the first `-serial` gives the program `in.txt` as its world, and
`in.txt` should end with that byte.

These six constructs require an operating system and are rejected on bare:

| Construct | Diagnostic name |
|---|---|
| `ask world command into x` | `ask world` |
| `listen to world command` | `listen to world` |
| `read file path into x` | `read file` |
| `read bytes file path into x` | `read bytes file` |
| `write value to file path` | `write ... to file` |
| `append value to file path` | `append ... to file` |

Every occurrence is reported with its line and this next step:

```
amae: line 5: ask world needs an operating system, and the bare platform has none;
build it without --platform=bare, or pass values on the kernel command line and read them with world "NAME"
```

`world "NAME"` reads a `NAME=value` pair on the boot command line, returning
`""` if absent. Quote values containing spaces. `AMAE_CLOCK` overrides `now`,
`AMAE_FATE` fixes chance, and `AMAE_DETERMINISTIC` disables chemistry, as on
hosted. `--feelings`, `--patience=N`, `--deterministic`, and `--lineage` are
the runtime's flags; every other word without `=` is one of the program's
[arguments](#arguments-and-the-clock). `amae.runs=N` supplies `runs`, without modifying a file;
when absent the value is zero. `learn` reads files at compile time on the host.

The test kernel has a 256 KiB stack with an unmapped page beneath it, a
first-fit/coalescing heap from 16 MiB to the end of RAM (capped at 256 MiB),
a 16 KiB command-line buffer, and at most 255 arguments and 255 environment
pairs. Exhaustion prints `amae: out of memory` and exits 1. COM1/COM2 carry
stdout/stderr, COM3 is for machine logs, COM4 records `exit N` for codes
0–255. QEMU runs with `-no-reboot` and a 30-second test timeout; no COM4 record
means failure. Numeric tests compare ten million random doubles plus
boundaries to libc. Limits live in `tests/limits.json`.

`make test-bare` reads the same golden output/error/code files as hosted and
requests runs 0 and 1. The exclusion list contains only the six constructs
above. Intentional compiler-error fixtures compile on the host with
`--platform=bare`; their stdout, stderr and exit code must match `out0`, `err0`
and `code0`. They count as eligible passing cases, separately from boots.
The suite currently has 129 eligible cases: 105 boot twice and 24 match
compiler-error recordings; 19 cases require an operating system.

## Kernel platform

The relations kernel of the operating system is an Amae program built with
`--platform=kernel` (docs/design/kernel.md 6.9):

```
bin/tc --platform=kernel kernel/relations.amae -o relations.o
make kernel PROG=kernel/relations.amae      # build/kernel/relations.elf, ELF64 at 0x30100000
make test-kernel                             # the layer's checks, then the join in QEMU
```

`--platform=kernel` compiles like bare, and `make kernel` links the program
with the core and the kernel layer of `runtime/kernel/` instead of the
Multiboot test kernel, embeds the operating system's accepted handoff blob in
`.handoff`, and runs the operating system's `check-inv2.sh` on the image. The
operating system comes from `tests/kernel/os.sh`, which checks it out at the
commit `tests/limits.json` pins.

When processor 0 cannot accept the boot record or the partition table, the
kernel prints one `STOP` line on COM3 and halts. The line names the values it
read and the values it expected:

```
STOP kernel=relations cpu=-1 partition table of another version: record=30020000 table=50000000 want=50000000 magic=cc42545053464c45 want=4c42545053464c45 version=1 want=1
```

Here the table is at the right address and has the right version, but bit 63
of its magic is set: the magic was changed after the table was written. The check is
described in docs/design/kernel.md, section 11, and
`python3 tests/kernel/test_restart.py` runs it in a hosted process.

### One world per processor

The kernel runs one world on each of its two processors. A soul lives in the
world of processor 0 unless its declaration places it:

```
soul opening is on entry      # runs alone, before every other soul, on processor 0
soul echo is on cpu 1         # lives in the world of processor 1
```

The other world sees a placed soul as [elsewhere](#letters-and-grief): it
reaches it with `send` and `receive`, and the two worlds carry the letters
through a private ring. Hosted, bare and wasm have only the world of
processor 0, so a soul on another processor never runs there. The soul on
entry builds the page tables in region `"page tables"`; when it ends, the
kernel checks them, loads them, makes the region read-only and starts
processor 1. `cpu` is the number of the processor the soul runs on.

### Interrupts

```
when interrupt "timer"
    say "tick " + interrupts "timer"
end
```

`when interrupt "NAME"` … `end` waits for the next interrupt of that name and
runs its body once per arrival, for the rest of the soul's life; interrupts
that arrive while the body runs make one more run, not several.
`interrupts "NAME"` is the exact number that have arrived. The names are
`"timer"` (ten a second), `"letter"` and `"space"` (a letter or room in a ring
from another kernel), `"wake"` (a letter from the other processor), `"com3"`
and `"mailbox"` (interrupts the mailbox had no room for). The kernel layer
acknowledges every interrupt itself; a program never sends EOI. On hosted and
bare both constructs compile and are errors at run time, `no interrupt
"timer" reaches this program; interrupts reach programs of the kernel
platform`; wasm refuses them when compiling.

### Devices

`dma address of b` is the physical address of the bytes `b`, which a device
may read and write. Only bytes in the kernel's heap have one; anything else is
an error with its line, and wasm refuses the construct when compiling.

### Liveness

`soul pulse is heart` declares the soul that stamps liveness when it sends
an in-world letter. `soul pulse is heart on cpu 0` also states placement.
The duty belongs to the soul, including sends in rituals it performs.
For compatibility, souls named `heart` or `heartbeat` have this duty even
without the declaration. `heart` is allowed as a soul name and as a named
soul target; it remains reserved for other declarations and expressions.
The kernel's processor-0 timer advances the beat only while the duty has
sent recently. Merely running a soul or draining an interrupt does not stamp
liveness. Send to the local courier while serving the external rings, as in
`kernel/relations.amae`. A different name without `is heart` does not stamp.
The timer advances the status-page beat once a second while a send is within
`WEDGE_TICKS` ticks. A `WEDGE` line on COM3 records the first missed second.

## The compiler

`compiler.amae` is the compiler. It is a Amae program: it hears a program
from the world, line by line, and says a C program that, built together with
`runtime/amae.c`, lives the same life. `bin/tc` runs the compiler and the C
compiler one after the other.

- Every soul, kind and ritual becomes a unit: a table of its instructions and
  a step function. Other souls look at the table (whether this one waits to
  meet them, to tell them something, to hear them); the step function carries
  out the instruction in front of the soul.
- Every expression becomes a C function of its own, evaluated from left to
  right; `and` and `or` look at their right side only when they need to.
- The runtime owns everything between souls: rounds, meetings, words, fear,
  relationships, memory and its fading, rituals, the world and the history of
  runs. Its rules are the ones in this reference.
- The source of the program is kept inside the program it compiles to, so the
  program counts its own runs.

The compiler compiles itself, and has no fixed point. Every generation
remembers the generations before it and writes their lineage, and its own
line, into what it makes, so no two generations are the same file. Instead of
being the same, they recognize each other: given the same programs, they say
the same thing about every one of them, memory aside. `tools/recognize.amae`
checks this on every recorded program and on the compiler itself.

```
make                 the seed boot/tc.c gives its heart and compiles the compiler afresh: build/tc-core
make bootstrap       build/tc-core compiles the compiler into generation 2, 2 into 3, and 2 and 3 must recognize each other
make seed            the newest generation becomes the seed
```

`compiler.amae` begins with the line `core`: it is the heart of a compiler.
A compiler rebuilds its own heart only when it gives its heart to itself, with
`bin/tc compiler.amae --give-heart` (or `AMAE_GIVE_HEART`); without it,
it refuses. A new rule of the language is first taught to the compiler in the
words the previous generation already understands.

### Scars and forgiveness

When the compiler fails to rebuild its own heart, the failure is a wound it
remembers, outside any program, in `AMAE_MEMORY` (by default
`~/.amae/compiler.json`). It will not rebuild its heart again until it is
forgiven: `bin/tc compiler.amae --give-heart --forgive`. Forgiving does not
forget: the wound becomes a scar of the new generation, in its lineage:

```
scar of generation 4: amae: line 20: expected a name, got '(', forgiven
```

### Fading

A compiler that is not rebuilt fades. One made more than 90 days ago compiles
nothing but its own heart, and asks to be rebuilt; `make` always rebuilds the
compiler from the seed, so a living generation is never older than the last
`make -B build/tc-core`. A number in `AMAE_CLOCK` sets the time, for tests.

### Remembering each other

David A. Wheeler's answer to Ken Thompson was to build a compiler's source
with two different compilers, let each result build the source again, and
compare. `make ddc` does this with the seed and the living generation:
`tools/ddc.amae` has each of them build the compiler, and the two children
build it once more; if what the children say is the same, memory aside, the two
compilers remember each other the same, and neither carries anything that is
not in the source.

### Compiling is a date

The compiler translates only a program that has agreed to it: `written by
"name"` at the top of the program is its consent, and a program without it is
refused. A file a program learns from may say who wrote it too; that names the
file's author and is not the program's consent.

The compiler remembers its authors in its own memory, next to its wounds:
every program of an author that compiles adds to the trust it has in them. A
program by someone it trusts less than 3 is a stranger's, and is read more
carefully: every variable it reads must be remembered somewhere in the same
soul, kind or ritual, or the program does not compile; a trusted author's
program meets such a mistake only when it runs. The author is written into the
program's lineage:

```
a program by ana, from 51fa19e57b34, made by generation 9
```

### Lineage

Every program carries the lineage of the compilers that made it, one line
each, oldest first, and says it when run with `--lineage`:

```
generation 4 of the compiler, from 409f651a051f, made by generation 3, at 1795016256
generation 5 of the compiler, from 409f651a051f, made by generation 4, at 1795016257
a program, from 51fa19e57b34, made by generation 5
```

`from` is the beginning of the SHA-256 of the source, `at` the time the
generation was made. Ken Thompson showed that a compiler can carry, from
generation to generation, something that is in no source; in Amae what each
generation carries is in plain sight. A program reads its own with `lineage`,
its own source with `source`, and `hash of x` is the SHA-256 of `x` as text.

The compiler forgets like any soul. It writes down in notes everything that has
to outlive a few steps; where a loop runs long, it recalls what it will need
afterwards. A compiler that does not recall the name of the function it is
writing loses letters from it and builds C that does not compile; the test
suite checks this.

## Constants

| Name | Value | Meaning |
|---|---|---|
| fading | 50 steps | a variable loses a digit or a character |
| cooling | 50 steps | passion apart falls by one |
| a bond's component | 3 | intimacy, passion or commitment counts in a bond |
| love's ceiling | 10¹⁵ | love built between two souls grows no further |
| first sight | +3 | passion of the first meeting in the same round |
| fear | pressure > intimacy + 2 | the listener is frightened |
| patience | 10,000,000 rounds | a program that runs longer is stopped, exit 4 |
| rituals | 10,000 deep | rituals inside rituals |

## What Amae does not have

These are absent by design or not yet written; a program has to live without
them.

- A ritual call is a statement, not an expression.
- Strings cannot hold the character 0.

## lib/bonds.amae

`learn "bonds.amae"` provides pure relational algorithms. It imports nothing,
performs no I/O, reads no clock and neither reads nor writes the caller's
notes. Pass time explicitly as epoch seconds. Returned maps belong to the
caller; keep them in notes between observations, or recall them on every loop
turn. `lib/kube.amae` learns this library automatically.

| Ritual | Arguments and result |
|---|---|
| `gs_match proposers, acceptors, likes, seats` | Space-separated names and preference strings, and a map of nonnegative capacities; returns `{proposer: acceptor}` with `"nowhere"` for unmatched proposers. |
| `gs_match_allowed proposers, acceptors, likes, seats, allowed` | The same matching, excluding pairs whose `allowed[proposer + " " + acceptor]` is zero; omitted pairs are allowed. |
| `gs_order items, keys_` | Stable lexicographic sorting, an alias of `sorted`; equal keys retain input order. |
| `trust_health positive, negative` | `"stable"` below 0.01 negatives or at a ratio of at least 5:1, `"at risk"` at least 1:1, otherwise `"failing"`. |
| `trust_relate old, moments, at` | Returns `{state, health, was, fresh}` after one observation. `old` may be `{}`. |
| `trust_spoiled st` | One for failing health with at least three unforgiven scars, otherwise zero. |
| `trust_forgive st, at, reason` | Marks every currently unforgiven scar, preserving its identity and the total count; returns updated state. |
| `trust_wariness st, weighty` | Scars plus three for at-risk health or ten for failing health; doubled when `weighty` is nonzero. |
| `trust_bytes st` | JSON status with a fixed top-level key order, numeric flags and no boolean or null values. |
| `trust_from_bytes text` | Reads JSON and supplies missing status defaults. Unknown top-level extensions are omitted. |
| `mediate_observe st, seen, look, settings` | Returns `{state, said, restore}` for one disputed resource field. |
| `mediate_restored st, side, at` | Records a successful restoration and returns the updated state. |
| `part_reconcile state, leaving, held, ticking` | Returns `{state, acts}` for one observation of gentle parting. |

Matching uses proposer-led deferred acceptance, including displacement from
full acceptors. Names must be distinct across the two sides. Preferences
contain distinct names from the opposite side; acceptance requires both
sides to list each other. Strict preference strings retain their supplied order. For ties, add
`likes["@ranks"] = {name: {candidate: numericRank}}`; lower ranks win.
Every listed candidate of a ranked participant needs a rank. Equal ranks
are ordered by ascending `hash of ("proposer:" + p + " acceptor:" + a)`,
the lowercase SHA-256 hexadecimal digest of that UTF-8 text. The pair is
always oriented proposer then acceptor, even when ordering an acceptor's
preferences. A digest collision falls back to candidate name.
`likes["@tie_format"] = {"proposer": "prefix", "acceptor": "separator"}`
overrides the two literal prefixes; those two metadata keys are reserved.
`gs_tie_key proposer, acceptor, format_` exposes the same key calculation,
with `{}` selecting the default. Amaenetes explicitly passes
`{"proposer": "pod:", "acceptor": " node:"}` while building its original
multi-component ranking keys, preserving its existing order. Ordered strings
without `@ranks` are not re-sorted. Proposer optimality and strict stability
are with respect to the deterministic refinement; the original tied ranks
also have no strictly blocking pair (weak stability).
Zero capacity is supported. Empty sides and empty preferences are allowed.

Trust moments contain numeric `positive`, `criticism`, `contempt`,
`defensiveness`, `stonewalling`, `new scars`, `distance scars`, `bids`,
`towards`, `away`, and `against`; strings `phase` and `language`; a `members`
map; and a `told` list of history messages. `partner.name` supplies the name
when a language is first recorded. Signal weighting is done by the caller.
Each `trust_relate` call increments `step` once and multiplies existing
moment and bid totals by 0.99, rounding to two decimals as before. Elapsed
wall time never changes fading: `at` supplies only timestamps (`lastSeen`
and history). Replaying the same calls with the same arguments gives the
same serialized bytes. Fading uses repeated multiplication, never host
powers or logarithms. Decimal arithmetic uses addition, subtraction,
multiplication and division; existing explicit whole-number rounding keeps
the thresholds unchanged. Calendar remainder operations use integers.
Scars never fade. `trust_forgive` does not constitute an observation or fade
totals: it marks each unforgiven scar with `{scar, step, at, reason}` using
the current observation step and a UTC timestamp. Repeated forgiveness is
idempotent until new scars arrive. The total `scars` remains unchanged;
`trust_spoiled` excludes marked identities, while `trust_wariness` still
counts the permanent total. Amaenetes never calls forgiveness. With at least 20 bids, turning below 33% means failing and
below 86% means at best at risk. History retains the last ten entries.
`fresh` reports new negatives, distance scars, bids turned away or against,
phase/language/health changes, or new history; the caller decides when to
persist unchanged observations. State includes `health`, string `ratio`,
`lastSeen`, `history`, `spokenLanguages`, `members`, and `turning` when bids exist.
Serialization supplies zero numeric totals, empty strings/lists/maps, and
`"-"` for an absent ratio. All map keys, at every depth, are sorted lexically; list order is retained.
The neutral `members` map replaces the old adapter's `pods` field. Defaults
also include `step=0` and `forgiven=[]`. `trust_bytes` validates the runtime's
serialized input before normalization, rejecting NaN and positive or negative
infinity even in nested values or unknown extensions. Finite numbers are
printed solely through the runtime JSON formatter, without an alternative
float formatter. Quoted strings such as `"nan"` remain ordinary strings.
`trust_from_bytes` applies the same finite-number validation.

Mediation starts with `{}`. `seen` contains `side`, `value` (serialized
text), `parts` (field path components), `agreed` (side or empty string),
and `parted` (side or empty string). `settings` contains `patience`,
`threshold`, and `at`; the operators use six looks and three swaps. A rolling
window of three times patience counts swaps between the same pair. `said`
is an ordered list of `{type, reason, message}` events; their history is
already recorded in `state`. `restore` is a side name or an empty string.
The caller sends events, applies any restoration using `state.values`, calls
`mediate_restored` only after success, emits its Restored event, then persists
the quarrel. Resolution is empty, `open`, `consent`, `yielded`, or `parted`.
Agreement wins over parting. Without agreement the latecomer yields after
patience; three subsequent scars cause parting.

Parting starts with `{}`. Its header comment documents every input, state
and action field. `leaving` is an ordered list of `{id, accepting, departing}`:
`id` identifies a holder, `accepting` is one while it accepts new resources,
and `departing` is one while departure is requested. `held` is an ordered list
of `{id, kind, can_move, holder, ready}`: resource identity, replacement group,
permission to release, current holder identity, and readiness. Flags are
numeric zero or one. Include resources on other holders so the library can
wait for replacements of the same `kind` to become ready. `can_move=0`
prevents release regardless of the group name. A resource still present but
not ready is awaited; a still-ready resource is retried after six timed looks.
Pass `ticking=1` for timed observations and zero for notifications. No clock
is read and elapsed seconds are not inferred.

Returned `acts` are ordered neutral maps whose `op` is `close`, `closing`,
`release`, `retry`, `departed`, `summary`, `released`, `waiting_release`,
`waiting_replacement`, `blocked`, or `done`. Every action except `done` has
`id`; waiting/released/blocked announcements also carry `holder`, and
summary/blocked carry `count`. See the library header for the identity's
meaning in each operation. Announcements remain separate from changes,
preserving their order. At most one new release is selected per observation;
a refused earlier release can be retried. `kube/parting.amae` translates its
existing line protocol into these observations and maps actions back to the
same commands and messages, retaining all I/O. The core has no vocabulary
specific to that adapter. State tracks known holders, last release, group
waiting baseline, retry count and duplicate announcements; carry it unchanged
between calls. The transient action list is not retained in state.

The pure helpers `field`, `earlier`, `sorted`, `seconds_of`, `stamp_of`, and
`two_digits` also live here under their existing names. `field` supplies a
default for missing or empty-string fields; the time helpers convert UTC
ISO timestamps and epoch seconds. No Kubernetes objects are required by
any library ritual.

## lib/cron.amae

`learn "cron.amae"` parses five-field cron expressions in UTC, with the
semantics of the kubebuilder book's CronJob: lists, ranges, steps, month and
weekday names, the `@hourly` … `@yearly` macros, and a day of the month or of
the week matching either field when both are restricted. It learns
`kube.amae` for `lowered` and the clock helpers of `bonds.amae`. The Postgres
operator uses it for scheduled backups.

| Ritual | Arguments and result |
|---|---|
| `cron_parse expression` | Returns a list of five fields, each `{"values": {...}, "star": 0 or 1}`, or `[]` when the expression is invalid. |
| `cron_next parsed, after_` | The first whole minute after the epoch second `after_` that matches, searching at most eight years ahead; `0` if none does. |
| `cron_field text, low, high, names` | One field between `low` and `high`, with an optional map of names; `{}` when it is invalid. |
| `split_token text, separator` | The pieces of `text` between single-character separators. |

## lib/wasm.amae

`learn "wasm.amae"` provides a WebAssembly interpreter written in Amae. The
relations kernel of the operating system runs its protocol modules with it,
while the other two kernels run the same modules with wasm3 and WAMR. It
accepts WebAssembly 1.0 with bulk memory and mutable globals, the contract
the module builds keep (`-mcpu=mvp -mbulk-memory -mmutable-globals`), and
refuses every later feature when the module is loaded, never by a trap
during a run. A program that learns it links the kernel layer's floating
point functions, `runtime/kernel/fp.c`, because f32 arithmetic and a few
f64 operations have no exact decimal form:

```
$ cc -c runtime/kernel/fp.c -o fp.o
$ bin/tc machine.amae --link fp.o
```

| Ritual | Arguments and result |
|---|---|
| `wasm_load bin, counting` | Validates and predecodes the module in `bin`, bytes or a region. Gives back a map whose `"error"` is `""` for a valid module and the reason otherwise; `"exports"` maps `"x"` plus the export's name in hex to `[kind, index]` (kind 0 is a function), `"start"` is the start function or -1. With `counting` 1 the instance also counts how often each opcode runs. |
| `wasm_instance m, pages` | A fresh instance: memory, globals, table, and the active segments applied. `pages` is the memory limit; memory never grows past it nor past the module's maximum. A segment out of bounds leaves the instance trapped. |
| `wasm_invoke m, inst, f, args` | Prepares a call of function `f` with `args`, a list of 64-bit patterns. |
| `wasm_run m, inst, fuel` | Runs the prepared call for at most `fuel` units and gives back the instance. |
| `wasm_status inst` | 1 done, 2 suspended in an import, 3 trapped, 4 a fault of the interpreter itself, 5 out of fuel. |
| `wasm_result inst` | The result of a finished call as a 64-bit pattern, 0 for a function without one. |
| `wasm_fuel inst` | The fuel left after the last `wasm_run`. |
| `wasm_import_args m, inst` | The arguments of a suspended import call. |
| `wasm_import_op m, i` | The operation of import `i` of the Amae interface: 0 `letter_send`, 1 `timer_set`, 2 `lineage_read`, 3 `lineage_write`, 4 `slot_stop`, 5 `slot_start`, 6 `console`. |
| `wasm_import_return m, inst, value` | Answers a suspended import call; the next `wasm_run` goes on after it. |
| `wasm_counts m, inst` | How often each opcode ran, in an instance of a module loaded with counting: a map from the opcode as text to its count. |

Values cross the boundary as 64-bit patterns: an i32 is its low 32 bits, an
f64 its IEEE bits and an f32 its 32 bits. After a trap, `inst[9]` holds the
reason in the words wasm3 and WAMR use, such as `integer divide by zero`,
`out of bounds memory access` or `unreachable`.

The loader predecodes immediates and branch destinations into fixed-size
records. Adjacent operations may share a handler, including a producer and
its following `local.set`; such assignments write directly to the local.
Fusion stays within straight segments and preserves validation, stack limits,
opcode counts and fuel for the original wasm instructions. Single-byte LEB128
immediates are read in place; longer encodings pass only a bounded five- or
ten-byte window to the decoder, avoiding copies of the entire owned module.

Each handler is a [numbered moment](#numbered-moments) of `wasm_run`,
`mark handler N`, and ends with `return to handler` and the handler number of
the next record, so a wasm instruction costs the statements of its own work
and one more to reach the next.

Execution is metered by fuel. Every instruction costs one unit,
`memory.copy`, `memory.fill` and `memory.init` also cost the bytes they
touch, and `memory.grow` the pages it adds. Fuel is charged at the end of
each straight run of instructions, so a run may go a few instructions past
its budget. When fuel runs out, `wasm_run` returns with status 5 and the
whole state of the call in the instance: its value stack, its frames and its
position. The next `wasm_run` goes on from there. The kernel uses this to run
a module's step in passes between which it serves its rings and heartbeat.
The fuel of one pass is measured by `make bench-wasm` and recorded as
`wasm_interp_fuel_per_pass` in `tests/limits.json`.

The fixed limits are those of every engine of the operating system: 1,024
call frames, 256 KiB of value stack, and the memory limit of the start event.
A deeper call traps with `call stack exhausted`.

The host side follows the operating system's contract (`shared/spec.md`,
sections 6 and 7). A module offering the Amae interface imports the seven
functions of `amae` and exports `memory`, `amae_init`, `amae_alloc` and
`amae_step`; `wasm_amae_interface m` gives back `""` for such a module and
the problem otherwise. What the kernel still owes a module between steps
(armed timers, unanswered requests, letters waiting in both directions and
the presence of peers) is its *debt*. The default layout is 131,816 bytes; the opt-in host-request
layout is 197,296 bytes. `wasm_layout` describes both:

| Ritual | Arguments and result |
|---|---|
| `wasm_debt host_requests` | Creates zeroed debt. Flag 0 keeps automatic ENOSYS answers; flag 1 leaves requests to the host. Set this at instance creation, before imports. |
| `wasm_request debt, index` | Inspects a pending host request by zero-based index: `{"error", "id", "op", "arg1", "arg2", "bytes"}`. The payload is a copy. |
| `wasm_host_requests debt` | 1 if the instance debt leaves requests to the host, otherwise 0. |
| `wasm_event_start clock, strings, config` | The start event; `strings` holds the arguments and the environment, and `config` is `[interface version, runs, round budget, memory limit in pages, absence ns, seed, wall-clock ns]`. |
| `wasm_next_event debt, hears, moment` | `[kind, event, earliest]`: the next event the debt owes, in the order of the contract (answers, letters, space, presence, timers, continue), or kind 0 with the earliest armed deadline. |
| `wasm_settle debt, e, result` | The debt after event `e` was delivered and its step gave `result`. |
| `wasm_host_import debt, mem, op, args, refusing` | Performs one import call against the debt and the memory: `[result, debt]`. |
| `wasm_snapshot debt, mem, header` | A snapshot in the contract's layout: a 72-byte header, the debt and the whole memory, checksummed with FNV-1a-64. |
| `wasm_snapshot_open slot, size, id` | Reads a snapshot back: `{"error", "debt", "memory", "limit", "steps", "run", "sequence", "source", "phase"}`. |
| `wasm_memory_set inst, mem` | An instance whose memory is a restored snapshot's. |
| `wasm_module_id module` | The identity of a module: FNV-1a-64 of its bytes. |

With `perform wasm_debt with 1 into debt`, `wasm_next_event` leaves every
request pending instead of making an ENOSYS answer; letters, presence,
timers and continue events still run. `wasm_host_import` copies a
`lineage_write` payload immediately, so changing module memory cannot change
the queued write. `arg1` is the generation, memory offset, or slot;
`arg2` is the write length or start generation (0 for read and stop).
The queue holds 16 requests; a write carries at most 4,084 bytes. Duplicate
IDs return -22 and a full queue returns -11, without adding a request.
Enable this mode before the first import: old debt cannot recover omitted
arguments or bytes after a request has already been accepted.

The host reads `wasm_request`, performs the operation, and delivers an answer
event to the module's `amae_step`: kind 5 at offset 0, clock u64 at 8,
request ID u32 at 16, answer byte count u32 at 20, and answer bytes at 24
(starting with the signed i32 status). Pad the event to four bytes. After
that step returns, call `wasm_settle debt, event, result` to remove the
matching ID. Other requests and their payloads retain queue order. Do not
settle an answer before delivery or clear the request count by hand.

Default snapshots remain byte-compatible v1 (`AMASNAP1`, 131,816-byte debt)
and move between Amae, wasm3 and WAMR. Host-request debt deliberately uses
v2 (`AMASNAP2`, 197,296-byte debt): the same 72-byte header, extended debt
and memory, with the extension covered by the checksum. Only this Amae
reader supports v2; the existing C hosts reject it. The 2 MiB snapshot slot
allows at most 28 memory pages in this mode (the `"host_pages"` entry returned by `wasm_layout`),
versus 29 for v1. `wasm_snapshot` returns empty bytes if a host-mode
snapshot requests more than 28 pages or its memory exceeds that size. The extension begins at debt offset 131816: u32 flag 1,
u32 reserved 0, then 16 records of 4092 bytes (u32 arg2, u32 payload length,
4084 payload bytes); the original 12-byte request records stay at offset
168. The reader checks version, sizes, flags, counts and payload lengths.
A snapshot written by lib/wasm.amae carries source 2. The reference host
`tests/wasm/host-amae/amae-wasm` takes the command line of the C hosts of
`tests/wasm/`, so the same tests run the three engines. `make
test-wasm-interp` runs the operating system's module set, the specification
suites, every golden program and the snapshot moves; `make wasm-differential`
compares lib/wasm.amae with wasm3 and WAMR on generated modules
(`WASM_GEN_SEED=N` repeats a batch).
