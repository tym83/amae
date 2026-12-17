# Questions and decisions (scars)

1. **Does a soul that simply ends end its relationships?** Section 2 says a
   relationship ends when "either soul leaves, or a soul ends"; section 10
   expects about nine changed recordings, all of programs that "leave or end
   with unread letters". Read literally, section 2 turns the end of every
   program into a parting: the previous attempt did that and changed about 80
   recordings (every `--feelings` line got `pain N`, examples-a-long-love lost
   love it had built, rule-scar-number stopped failing as its rule requires).
   Options: (a) every soul's end ends all its relationships; (b) a relationship
   ends when one soul leaves the other, or when a soul ends while it still has
   unread letters from a soul that ended or left it, which fold into the scar.
   [chosen] (b): it matches section 4 (unread letters fold into the same
   scar), section 9 (a soul that never leaves keeps only echoes and small
   scars, both bounded) and the list in section 10. A soul that ended still
   frees its own echoes. To get (a), `soul_ends` would call
   `relationship_ends` for every met relationship.

2. **Whose `warm to` is halved (section 6)?** "`warm to` from T adds trust only
   every second time" while the bullet is about trust toward T. In Amae
   `warm to T` raises the warmer's own trust in T. [chosen] The guarded soul's
   own `warm to T` adds trust only every second time; in 6.1, "T was warm to
   this soul" is T's `warm to` this soul.

3. **Snapshot version.** The snapshot envelope (`struct so_snapshot`, in
   tests/wasm/common/selfos.h, shared with the OS spec and the three hosts) has
   no version field, and existing files under tests/ may not change. [chosen]
   The runtime keeps a layout number in module memory, raised from 1 to 2
   (`AMAE_STATE_LAYOUT` in runtime/wasm/wasm.c); a module whose restored memory
   carries another layout refuses every event with `AMAE_BAD_VERSION`. The echo,
   both brightnesses and the unhealing mark are part of that memory, so all
   three engines carry them unchanged.

4. **Pain of the soul that left, when it had given its heart.** Section 4.1
   doubles the pain "if this soul had given its heart to the one who left".
   [chosen] For the soul that left, its pain (1) is doubled when it had given
   its heart to the soul it left.

5. **B0 = 0** (no bond at all). [chosen] No scar is kept: `scars of S` is 0 and
   `pain of S` is 0 right after the parting, as if healed at once (4.3).

6. **Letters from a soul that left but did not end.** On main such letters
   stayed unread when the reader ended. [chosen] They fold too (section 4
   names "a soul that left or ended"); the scar was already made at the
   parting, so they are marked read and add nothing.

7. **The threshold of an unhealing scar** uses exact division
   (`h mod 1000 × (B0 + 100) < 1000 × (B0 + 10)`), not integer division.

8. **A soul of another instance registered again under the same name.** Main
   copied the old relationship's scars to the new acquaintance. [chosen] Small
   scars of a relationship that has not ended are still copied; a large scar
   stays with the relationship that ended (it keeps fading and guarding).

9. **Guardedness inside an ended relationship.** [chosen] Not applied: there
   is no new experience with a soul that is gone.

10. **"Two stretches in a row" (6.1).** [chosen] A gap of 50 or more steps
    without contact, or resentment, breaks the run, like a stretch without
    warmth.

11. **Existing Python tests that hard-code the old behaviour.**
    `test_amae.Examples.test_breakup_leaves_scars` (two scars),
    `test_amae.ALife.test_every_rule_changes_the_story` (twelve scars) and
    `test_amae.Feelings.test_letters_from_the_gone_become_scars` (two scars
    from unread letters) assert outputs the design changes on purpose. The
    brief forbids editing existing test files. [chosen] Left unchanged; they
    fail and are listed in REPORT.md.

12. **The reference runtime of test-poison.** `make test-poison` compiles
    every golden program against a frozen copy of the older setjmp runtime
    (tests/poison/setjmp/) and compares output and a digest of the world with
    the current runtime. The project has kept that copy in step with every
    runtime change (commits 386cafa and 2314ebc), but the brief forbids
    changing existing test files, and without the change test-poison cannot
    compile the programs that read `pain of S`, nor agree on what scars hold.
    [chosen] The tree is left unchanged; the port is in
    logs/scars/poison-setjmp.patch (`git apply logs/scars/poison-setjmp.patch`),
    and with it applied to a copy in the pod test-poison passes (see
    REPORT.md). The echo keeps the field name and type `List heard` so the
    existing tests/poison/inject.c still digests it.

13. **test-kernel and the pinned operating system checker.** The OS checker
    at the commit pinned in tests/limits.json rejects any `0F 37` byte pair
    in executable bytes, including the displacement of a call; the OS fixed
    that later (a match inside a direct branch's displacement is its
    operand), but the pin may not change. Every change of code size is a new
    draw, and one of my builds had a call whose displacement read `0F 37`.
    [chosen] Behaviour-preserving rewrites (a shared `guarding` helper,
    `rel_if` built on `rel_raw`, `grieve` folding letters from an ended
    writer before looking up the relationship) give a layout that passes. A
    later change to the runtime may hit the same chance again; the real fix
    is moving the pin past the OS checker fix.
