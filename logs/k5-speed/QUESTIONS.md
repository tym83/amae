# k5-speed decisions

- The requested predecoder already exists at base `3aaf990`: 16-byte records,
  resolved branches, a weighted dispatch tree and fused operations. [chosen]
  Profile this implementation before adding another representation.
- The OS protocol pin uses bonds `61770ee`, which does not compile with the
  requested current compiler: `line 541 of bonds.amae: expected a name, got
  'bytes'`. [chosen] Use the worktree's bonds with its compiler in the isolated
  pod copy, updating the copy's lock hashes; preserve the original OS checkout.
  Record any further compatibility failure instead of silently changing protocol
  semantics.
- The old protocol platform omits `core/elsewhere.c` and the newer wasm
  platform hooks. [chosen] Link that core file and copy the ordinary wasm
  hooks into the isolated platform, retaining its protocol event handling.
  `wasm_speed_prepare.py` makes this adaptation reproducible.
- The current OS also requires pinned llama.cpp and musl to build the peer
  kernels. [chosen] Fetch those dependencies in the pod and build the full
  current OS, rather than substituting older peer images.
- The pod is shared with other worktrees and has an 8-CPU cgroup quota.
  [chosen] Leave their processes untouched and record contention as a
  measurement limitation; do not interpret small timing differences as wins.
- Hosted uses fixed timer inputs and the reference host's machine refusals;
  the full kernel receives real peer and lineage events. [chosen] Report
  both separately, including each event's fuel, rather than treating the
  two event traces as identical.
- The first full-kernel trace exposed a protocol-adapter incompatibility:
  forwarding presence events to the current core starts its binary elsewhere
  handshake, while the old protocol platform interprets every received letter
  as JSON. The trace reported protocol FAULT lines. [chosen] Discard that trace
  as a baseline; consume presence/space in the legacy JSON adapter and send
  CONTINUE to the core. Rebuild one fixed module and rerun every kernel variant
  against it. The benchmark now rejects traces containing protocol faults.
- Copying cached CMake build directories produced an absolute-path mismatch;
  a full pod sync during a test also temporarily removed its wrapper. [chosen]
  Keep only dependency source caches, regenerate builds locally in this pod
  worktree, rerun the interrupted suite, and transfer subsequent changes by
  individual file instead of deleting the running test tree with sync.
- The first hosted driver passed a borrowed region; the OS passes owned bytes.
  `keep` deep-copies bytes on ritual argument passing, so each full-module
  `wasm_leb` call copied 623 KB. [chosen] Default the benchmark to owned bytes,
  keep `--input-mode region` as a diagnostic, and label earlier region results.
  Inline single-byte decoding and bound every other LEB argument to 5/10 bytes.
- The shared pod was evicted for exceeding its 4-GiB ephemeral-storage limit.
  Another participant recreated it; /work survived. [chosen] Resume interrupted
  tests and use this worktree's /work-backed TMPDIR for subsequent runs.
- The larger generated kernel crosses the OS build script's default compiler
  patience (10 million steps). [chosen] In the isolated preparation script,
  pass `--patience=0` when compiling the kernel; this changes no guest policy.
- The first letters matrix passed 47/48, with wasm3/flood reporting
  `ana is absent`; the run overlapped other pod work. [chosen] Preserve the
  failure, rerun flood/wasm3 three times (all passed), then repeat the entire
  target (48/48 passed). Do not suppress the scenario or change its timeout;
  workload timing is a likely explanation, not a proven root cause.
- The initial fusion TCG run overlapped the eight-job poison target and
  showed a large late-step slowdown. [chosen] Retain its raw data and repeat
  fusion/final measurements after that target; do not claim a small speedup
  from one shared-pod wall-clock sample.
- Full Python discovery hit the known Parting flake in two tests, both at
  `life.wait(timeout=10)`. [chosen] Keep the trace, run the whole Parting
  class again (7/7 passed), then repeat full discovery with the built cache.
  Do not modify unrelated test timing or suppress these tests.
- The full Python retry again hit one timeout in the same known Parting
  class (372 tests, four skips, no other failures). [chosen] Report the lack
  of a clean full-suite run explicitly; keep the successful isolated 7/7
  class result, and do not change unrelated test order or timing to hide it.
- Fixed-module measurements isolate interpreter speed but do not measure
  runtime changes inside compiled protocol.wasm. [chosen] Also rebuild the
  guest with #72 and with the final runtime and report those end-to-end
  comparisons separately; preserve every original module and its hash.
