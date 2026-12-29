# Questions: requests 6, 9 and 2 of self-modifying-os (m1b)

## 6. Error lines of a merged program

The misnumbering itself did not reproduce. Every instruction of
`protocol/protocol.amae` at self-modifying-os `feat/m1b` (fe358e8) carries a
line inside its own ritual and its own file, with the pinned compiler
(097e44b) and with main (cd68d33): a script compared each unit's `.line`
values with the ritual's range in the source, 0 out of range. What the
protocol's message lacked was a file name: it was compiled from standard
input without `AMAE_SOURCE`, so its own lines said `line 265` with no file,
which reads like a line of the merged program.

[chosen] A program that learns a file names its own file in every message
(`line 12 of prog.amae, s: ...`) when the compiler knows the file
(`AMAE_SOURCE`, set by `bin/tc`); the library's lines were already named. A
program that learns nothing keeps `line 12, s: ...`, so no existing recording
changes. A build that pipes the program into `build/tc-core` (as
`tools/build-protocol.sh` does) has to set `AMAE_SOURCE=protocol.amae`.
The stranger's check "reads X, which it never remembers" now names a learned
file too; it printed only the number before.

## 9. Fractions that print as whole numbers

Did not reproduce on main or on the pinned commit: `/` between two whole
numbers already rounds down to a whole number, and a decimal is printed with
the fewest significant digits that read back to the same decimal and always
with a point or an exponent (`2.0`, `2.0000333333333336`, `4.5e+03`), so it
never looks like a whole number. `(t - t0) / 30000` with whole milliseconds
is a whole number that changes every 30 s.

[chosen] Add `a div b`, which is `whole of (a / b)` for any two numbers, and
document the printing rule; NaN is the one exception (it is unequal to
itself). No recorded output changes.
