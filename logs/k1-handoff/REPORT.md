# k1-handoff report

## Change

Added kernel-only bytes/whole C adapters for STOP_CPUS and START_PARTITION,
including the compiler driver check and symbol allowlist. Request construction
and relief policy remain in Amae. Documented the ABI, u32 APIC request entries,
return values and processor-1 call requirement. The QEMU fixture silences time
and excludes graph takeover, then proves stop, start of both CPUs, boot by
starter 2 and advancing beat.

Focused checks: kernel layer 17 passed / 0 failed; handoff QEMU 5 / 0.

## Implementation commit

`132b047` — feat(kernel): expose typed handoff adapters for standby relief

## Pod commands

All builds and tests run through
`/Users/tym83/projects/amae/logs/pod.sh run /Users/tym83/projects/amae/wt/k1-handoff`.
The complete regression command list is in `regression.sh`; it runs
`nice make -j4` for bootstrap, ddc, test (glibc and musl), test-bare,
test-wasm, test-wasm-interp, test-kernel, numcheck, test-poison,
test-letters and test-machine, then Python unittest discovery and the
new request-specific test. Each command has its own log and exit status.

## Decisions

See QUESTIONS.md. No golden recording was changed. No push was performed.

## Regression results

All required make targets passed in the pod:

| Command | Result |
| --- | --- |
| `nice make -j4 bootstrap`, `nice make -j4 ddc` | exit 0 each |
| `nice make -j4 test`, `nice make -j4 test CC=musl-gcc` | 148 passed, 0 failed each |
| `nice make -j4 test-bare` | 129 passed, 0 failed, 19 excluded; 210 golden boots, 24 compile errors, 5 exit-code checks |
| `nice make -j4 test-wasm` | 1196 checks, 0 failed; wast 4856 passed / 4 skipped per engine; 420 golden runs |
| `nice make -j4 test-wasm-interp` | 264 checks, 0 failed; wast 4782 passed / 6 skipped; 210 golden runs; 24 snapshot chains / 668 crossings |
| `nice make -j4 test-kernel` | join 11 passed; layer 17 passed; 0 failed |
| `nice make -j4 numcheck` | 10,000,000 random, 14,185 boundary and 21 parsing cases passed |
| `nice make -j4 test-poison` | 83/83 sites reached, 127 programs, 441 compared runs, 0 failures; mutation caught |
| `nice make -j4 test-letters` | 48 passed, 0 failed |
| `nice make -j4 test-machine` | every scenario passed |
| `python3 tests/kernel/handoff.py` | 5 passed, 0 failed |

`python3 -m unittest discover -s tests -p 'test_*.py'` ran 372 tests:
367 passed, 4 skipped, 1 error. The error is the known
`test_amae.Parting.test_a_crowded_cluster_does_not_make_it_forget`
10-second timeout. `PYTHONPATH=tests python3 -m unittest test_amae.Parting`
reproduced it: 7 tests, 6 passed, 1 error. Both logs are retained.
The negative inv2 fixture messages in python.log are expected assertions,
not additional suite failures.

The pod was evicted during regression; see INFRASTRUCTURE.md and resume.sh.
Completed stages were retained and the interrupted stage rerun. All edited
implementation and new test files were SHA256-compared with their pod copies.
Scoped process cleanup used `pkill -f '[/]work/k1-handoff/'`.
Raw logs and exact runner scripts are committed alongside this report.

## Not finished

A completely green Python suite remains unachieved because the documented
Parting flake reproduced on its isolated retry. No implementation work is
left pending. No CI or push was run.
