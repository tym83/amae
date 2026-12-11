# Questions: where the design and reality disagree (rollout step 4, kernel platform)

Each entry names the question, the option taken (closest to the design) and
where it lives. Marked **[chosen]**.

1. **How a soul is placed.** 6.7 gives one world per processor and a soul on
   entry, but the language table of 6.1 has no syntax for either.
   **[chosen]** `soul NAME is on entry` (runs alone in the world of processor
   0 before every other soul) and `soul NAME is on cpu N` (N from 0 to 7; the
   other worlds see the soul as elsewhere, so it is reached by letters, as
   `is elsewhere` is). `compiler.amae` (`soul_placement`), `Unit.place`,
   `Unit.entry`, `runtime/core/runtime.c` (`one_round`, `amae_world_start`),
   `runtime/core/elsewhere.c` (`unit_here`).

2. **What `when interrupt "NAME"` does.** 6.5 names the construct, not its
   shape. **[chosen]** a block `when interrupt "NAME"` … `end` that waits for
   the next arrival and runs its body once per arrival, for the rest of the
   soul's life; arrivals during the body coalesce into one run, the exact
   count is `interrupts "NAME"`. The first arrival after the soul reaches the
   block only records the count. A hidden durable slot keeps the count seen.
   Hosted and bare compile it and fail at run time ("no interrupt reaches this
   program"); wasm refuses it at compile time. `compiler.amae`
   (`when_interrupt`, `kernel_primary`), `OP_INTERRUPT`, `t_interrupt`,
   `t_interrupts`.

3. **Interrupt names.** The spec sends a letter and a space notice on the same
   vector, VEC_LETTER. **[chosen]** `"letter"` and `"space"` both count
   VEC_LETTER; `"wake"` is VEC_WAKE from the other processor; `"com3"` never
   arrives because no I/O APIC entry is routed to the partition; `"mailbox"`
   counts lost mailbox entries. `runtime/kernel/pf.c` (`pf_interrupts`).

4. **The beat word's window.** 6.5 says ten ticks; spec section 3 says
   `WEDGE_TICKS` (15). **[chosen]** the spec's WEDGE_TICKS, the rule the other
   two kernels follow. No EOI for the spurious vector (the APIC must not get
   one). `runtime/kernel/kernel.c` (`isr`).

5. **`heart` is a reserved word.** 6.5 names the duty soul `heart`, which
   cannot name a soul. **[chosen]** the soul is `heartbeat`; the runtime
   stamps the beat when the soul named `heartbeat` sends a letter.
   `runtime/core/runtime.c` (`t_send`).

6. **When the page tables are loaded, and processor 1 released.** The fixed
   set of `ask machine` commands has no load or release. **[chosen]** the
   core calls `pf_entered` when the soul on entry has ended (or at once when
   there is none); the kernel checks the tables leaf by leaf, loads them with
   `kl_load_cr3`, makes region "page tables" read-only and releases
   processor 1, which loads the same root. `runtime/kernel/pf.c`.

7. **The VEC_LETTER wake-up.** Amae publishes a letter with a release store of
   the ring's head, and Amae never reaches the APIC. **[chosen]** a release
   store into a region calls `pf_released`; for a ring header the kernel
   wakes the receiver, for a consumer page the sender, through
   `kl_ho_send_ipi`. `runtime/core/elsewhere.c` (`region_released`),
   `runtime/kernel/pf.c`.

8. **The per-processor context.** 6.7 wants the core's state per processor
   without writing an MSR other than IA32_EFER. **[chosen]** the core's
   instance-local state is TLS under `%fs`, whose base comes from a GDT
   descriptor per processor (no `wrmsr` to FS_BASE); the processor's `Cpu`
   sits at the thread pointer. `test_kernel_layer.py` checks that runtime/core
   and runtime/lib keep no writable state outside TLS.

9. **Exactly the symbols of 6.2.** `kernel.c` and `pf.c` share state, and
   `nm --defined-only` lists local statics too. **[chosen]** the two files
   share it through the `Kernel` and `Cpu` structures reached from `%fs:0`;
   ISR stubs are local; `symbols.txt` lists the global symbols (`nm -g`),
   which are the names of 6.2, the `pf_*` set and the `amae_c_kl_fp_*`
   aliases. The CR3 write sits in a static function named `paging_load`,
   which the operating system's checker allows by name (`areas.json`
   `cr3_writers`); a request to the operating system: allow a CR3 writer by
   symbol of the image rather than by a fixed name list.

10. **Letters between the two worlds.** 6.7 puts both worlds in one kernel,
    which the spec's rings do not cover. **[chosen]** a private ring per
    direction in the kernel's data, framed like spec section 2 (version,
    lengths, sequence numbers) with the CRC left zero, because the layer may
    compute no CRC; the wake-up is VEC_WAKE. `runtime/kernel/pf.c`
    (`pf_letter_send`), `runtime/kernel/kernel.c` (`peer`).

11. **Constants in Amae.** Amae has no constants. **[chosen]**
    `tools/kernel-layout.py` turns the operating system's
    `shared/gen/selfos.lisp` into `lib/kernel/layout.amae` (a ritual that
    gives back a map) and `runtime/kernel/so.h`; a soul copies the map into
    notes, which never fade. `--check` runs in `test_kernel_layer.py`.

12. **Long copies.** 6.5 splits `copy` and `fill` into pieces between drains.
    **[chosen]** 64 KiB a step on the kernel (`pf_bulk_piece`), the whole
    copy elsewhere, so hosted output is unchanged; a pass is `KL_BUDGET` (64)
    rounds until `bench-wasm` measures the fuel of 6.5.

13. **Durable state (6.6) and the 10,000-pass comparison.** Rollout step 4
    lists the layer, the platform, entry, two worlds, interrupts and the
    join; the durable kernel state and its byte-identical comparison need
    the duty souls of step 5. **[chosen]** not in this step.

14. **The machine on the kernel.** Relief (stop and start through the
    handoff code from processor 1) belongs to the duty souls of step 5.
    **[chosen]** `pf_machine` answers every request ENOSYS in this step; the
    wrappers `kl_ho_stop_cpus` and `kl_ho_start_partition` exist and are
    checked like the others.

15. **The line budget of 6.2.** The layer counts every header it includes:
    `amae.h`, `core.h`, `platform.h`, `fmt.h`, `mem.h`. **[chosen]** `so.h`
    keeps only the names the layer's sources use, packed into enums; the few
    lines of the shared headers over 100 characters are wrapped.

16. **Grants without a spec name.** 6.4 names the regions of the partition
    record; the page tables must also map the kernel's own memory, which no
    region names. **[chosen]** kernel-private grants (`PF_KERNEL`): "image
    text" (the only executable one), "image rodata", "image data", "stack N",
    "scratch", "heap", "boot record", "page tables", and a read-only
    descriptor table "regions" that `lib/kernel/paging.amae` reads; `region`
    refuses the `PF_KERNEL` ones.

17. **The program and its arguments.** **[chosen]** the kernel's program is
    `kernel/relations.amae` (6.9), started with `relations --patience=0`;
    `pf_runs` counts boots of the partition from the partition record.
