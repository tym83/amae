# k2-heart report

## Change

Added `soul NAME is heart [on cpu N]`, preserving implicit heart and heartbeat
names. Heart is now permitted as a soul name/target while remaining reserved
elsewhere. The duty is fixed on Soul at creation and survives ritual calls.
Updated the repository's only heartbeat kernel program to explicit heart.
The existing local-send liveness boundary is unchanged.

Focused checks: 2 Python tests passed (5 name/declaration/send subcases);
QEMU join 11 / 0 and heart 2 / 0, beat 0 to 29, no peer SILENT.
The first DDC failed during the compiler edit; after the final edit, both
bootstrap and DDC were rerun and passed (bootstrap-final.log, ddc-final.log).

## Implementation commit

`fb7c692` — fix(kernel): declare heart duty and preserve legacy heartbeat souls

## Pod commands

All builds and tests run through
`/Users/tym83/projects/amae/logs/pod.sh run /Users/tym83/projects/amae/wt/k2-heart`.
The complete regression command list is in `regression.sh`; it runs
`nice make -j4` for bootstrap, ddc, test (glibc and musl), test-bare,
test-wasm, test-wasm-interp, test-kernel, numcheck, test-poison,
test-letters and test-machine, then Python unittest discovery and the
new request-specific test. Each command has its own log and exit status.

## Decisions

See QUESTIONS.md. No golden recording was changed. No push was performed.

## Regression results

All required make targets passed in the pod, including the retries below.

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

`python3 -m unittest discover -s tests -p 'test_*.py'` ran 374 tests:
370 passed, 4 skipped, no failures or errors. This includes the 2 new duty
tests and their 5 name/declaration/send subcases.
The final `python3 tests/kernel/heart.py` run passed join 11/11 and heart 2/2:
beat moved from 0 to 29, with no SILENT on any peer. Scoped cleanup used
`pkill -f '[/]work/k2-heart/'`.

The pod eviction and recovery are recorded in INFRASTRUCTURE.md and resume.sh.
Edited implementation and new test files were SHA256-compared with pod copies.
Raw logs retain initial failures and successful retries.

The first `test-wasm-interp` run timed out on memory_copy.wast module 8,
line 342 (4099 passed instead of 4450). A targeted retry with
`python3 logs/k2-heart/retry-memory-copy.py` passed 4450 checks. The complete
`nice make -j4 test-wasm-interp` retry passed all 264 checks, with the full
4782 passed / 6 skipped wast result. The timeout did not reproduce; its
cause was not established. The final bootstrap and DDC reruns both exited 0.


## Not finished

No implementation or requested validation remains pending. The initial
DDC and wasm-interpreter failures are retained and explained above; final
reruns passed. No CI or push was run.
