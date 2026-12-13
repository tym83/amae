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
