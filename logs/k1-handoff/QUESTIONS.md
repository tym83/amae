# K1 decisions

- [chosen] Expose byte-buffer C adapters, not JSON pf_machine operations.
  Section 6.2 keeps request construction and relief policy in Amae. Existing
  typed wrappers are not ABI-compatible with `bytes gives whole`: adapters
  must accept pointer plus length and sign-extend the i32 result to int64_t.
- [chosen] Add the two exported adapters to the existing symbol allowlist.
  The base CI restriction on existing tests is expected by brief-common;
  leaving the allowlist unchanged would deliberately break test-kernel.
- [chosen] Teach bin/tc's kernel-only unresolved-C check about these two
  adapters; final linking still checks their definitions. Bare and hosted
  do not gain an exception. No JSON machine-request protocol is introduced.
- [chosen] The QEMU fixture changes the standby ID in shared RAM to 2
  before halting time. Graph caches its initial standby, so the fixture also
  halts graph to exclude its automatic takeover and attribute relief to Amae. Production election remains out of scope.
- [chosen] Widen partition-table APIC IDs (u8) to request APIC IDs (u32).
  An initial fixture incorrectly copied bytes, targeting APIC 513 and 0;
  the diagnostic QEMU run caught this. It was a fixture error, not a
  handoff/QEMU race. The test uses the OS halt command to silence the target.
