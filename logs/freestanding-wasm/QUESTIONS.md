# PR 2 contract questions

## Q1 — Total memory quota versus the required OOM fixture (blocking)

The accepted design, section 6.3a, requires linking every application with
`--stack-first -z stack-size=262144` (line 427). The stack alone occupies four
64-KiB WebAssembly pages, before static data and heap space.

Section 12's out-of-memory row (line 901) requires a list-growing application
with a memory limit of **two pages** to print `amae: out of memory` and exit 1.
The OS contract, `shared/spec.md`, section 6, explicitly says that the start
event's memory limit bounds **both initial memory and subsequent growth**.
Consequently that application cannot start within its quota, let alone grow a
list until allocation fails. Treating the quota as extra heap pages or shrinking
the specified stack would change the contract.

Which acceptance criterion should apply? Proposed resolution for the owner's
decision: retain the specified stack and total-memory semantics; test a
two-page start quota as an immediate quota failure, and separately test list
exhaustion at a quota above the linked initial memory size (for example, initial
pages plus two). Please specify whether an undersized start quota must use the
OOM diagnostic/trap convention or a normal interface error return.

Implementation is paused as requested by the brief's instruction to stop when
design and reality disagree. No runtime or test behavior has been improvised.

Evidence: Amae design at `1c4d247ab7936591daecb778fe1e6efa4d53ddaa`;
OS specification at `77ae7a6219c97d256746e4bd0b031b868132cd06` (available in the
local `master` checkout, section "Module events"). The page arithmetic is
262144 / 65536 = 4 > 2. A linker reproduction was not run: the workshop pod
currently has no `clang`, `wasm-ld`, or `wasm-validate` on PATH.
