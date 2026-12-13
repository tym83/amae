# k3-requests report

## Change

Added instance-debt flag selection with wasm_debt, inspection with wasm_request,
and copied arg2/payload storage for host-mode requests. wasm_next_event leaves
these requests pending while other events proceed; settlement compacts all
request data by ID. Default debt, ENOSYS behavior and v1 snapshots are retained.
Host mode deliberately uses AMASNAP2 with extended debt and a 28-page limit;
existing C hosts reject v2. The generator and generated library agree.

Focused check: 1 integration test passed, checking 24 expected output lines,
including a real suspended wasm import, copied bytes, pending requests,
host answer delivery, v1/v2 restore, limits and invalid snapshot flags.

## Implementation commit

`92cc93d` — feat(wasm): retain complete requests for opt-in host handling

## Pod commands

All builds and tests run through
`/Users/tym83/projects/amae/logs/pod.sh run /Users/tym83/projects/amae/wt/k3-requests`.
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

`python3 -m unittest discover -s tests -p 'test_*.py'` ran 373 tests:
367 passed, 4 skipped, 2 errors. Both errors were known Parting timeouts:
`test_asks_again_when_an_eviction_is_refused` and
`test_waits_for_the_replacement`. The isolated retry,
`PYTHONPATH=tests python3 -m unittest test_amae.Parting`, passed all 7 tests.
`python3 tests/test_wasm_host_requests.py` also passed its single integration
test with all 24 expected output lines. Scoped cleanup used
`pkill -f '[/]work/k3-requests/'`.

The pod eviction and recovery are recorded in INFRASTRUCTURE.md and resume.sh.
Edited implementation and new test files were SHA256-compared with pod copies.
Raw logs retain initial failures and successful retries.

The first `test-letters` run had 47 passes and 1 failure: bare wedge reported
absence after 2062 ms, beyond the test tolerance. The complete
`nice make -j4 test-letters` retry passed 48/48; wedge reported 1223 ms.
The timing failure did not reproduce; its cause was not established.


## Not finished

No implementation or requested validation remains pending. The initial
Python suite was not wholly green; its two known Parting timeouts passed
on isolated retry. No CI or push was run.
