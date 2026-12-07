# PR 2 — freestanding wasm

Status: contract review completed; implementation paused on Q1 in
[QUESTIONS.md](QUESTIONS.md). This is not a completed wasm platform.

## Starting state and reviewed contract

- Worktree: `/Users/tym83/projects/amae/wt/freestanding-wasm`.
- Branch: `feat/freestanding-wasm`; clean starting revision
  `1c4d247ab7936591daecb778fe1e6efa4d53ddaa`, also the current PR 1 tip.
- Read design sections 1–6.3a, 8, 9, 12, 14 item 2, ADR-5 and ADR-6.
- The OS event layout exists: `/Users/tym83/projects/self-modifying-os/shared/spec.md`,
  section 6, at revision `77ae7a6219c97d256746e4bd0b031b868132cd06`.
  No provisional event layout is needed.

## Implementation checklist against the brief

All implementation and acceptance items below remain pending; no production
code, generated code, seed, golden recording or protected documentation changed.

1. Poison: four propagation rules, explicit owners, pure-function exemptions,
   remove jumps and noreturn declarations; source checks, site injection against
   the original runtime, sanitizers, depth >1000 and deleted-return mutation.
2. Events: core entry points, inward/outward waits, hosted input/EOF/SIGTERM,
   bare events, timer/finish/OOM platform calls; unchanged silence/deadlock.
3. Wasm: exact flags and ABI, builtins, frameless wrappers, stack-drift code 3,
   explicit conversions, total memory quota and OOM convention. Q1 blocks the
   specified quota acceptance test.
4. Wire events: decode all seven kinds using the existing OS contract, fixed
   16-byte header, little endian and four-byte alignment; matching host encoder.
5. Module checks: feature validation, opcode scan, exact signatures, one mutable
   global, three negative fixtures.
6. Hosts: pinned wasm3/WAMR classic, per-instance processes and watchdog,
   1024 call depth / 64-KiB value stack, conformance wast files, full-send mode,
   golden runs 0/1, alternating snapshots, journal replay/mutation, drift fixtures,
   version rejection and hung-module coverage within PR 2 scope.
7. Regression: glibc/musl golden tests, bootstrap, DDC, bare, numcheck, Python;
   preserve existing recordings.
8. CI: wasm job, base-branch harnesses, gate files, SHA-pinned actions and
   harness-tampering checks.

## Pod commands and actual results

Executed from the Mac only through `/Users/tym83/projects/amae/logs/pod.sh`:

```sh
logs/pod.sh sync /Users/tym83/projects/amae/wt/freestanding-wasm
# exit 0; no output
logs/pod.sh run /Users/tym83/projects/amae/wt/freestanding-wasm \
  'command -v clang; command -v wasm-ld; command -v wasm-validate; clang --version'
# sh: 1: clang: not found
# command terminated with exit code 127
```

None of the three tool lookups printed a path. No compiler, engine, QEMU,
sanitizer or test suite was run. Tests executed: **0**. No successful test
counts are claimed. Toolchain setup remains pending after the contract decision.

## Documentation the final implementation must describe

The owner will update protected docs. They must describe `--platform=wasm`,
`make run-wasm` with both hosts, `make test-wasm`, prerequisites and engine pins;
link to the OS event specification; enumerate imports/exports and return codes;
explain the 262144-byte C stack, 1024 call-depth and 64-KiB value-stack limits,
10000-round default budget, total memory quota and the resolution of Q1,
OOM trapping, snapshot host debt, deterministic event replay, poison ownership,
hosted events and remaining PR 3/4 exclusions. Verified performance and test
numbers must be added after actual pod runs.
