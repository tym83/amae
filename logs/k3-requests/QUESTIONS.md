# K3 decisions

- [chosen] The flag lives in the instance's host debt. `wasm_debt 1` opts
  in before imports; `wasm_debt 0` and existing 131816-byte allocations keep
  ENOSYS and the old layout. Requests already accepted in legacy mode
  cannot recover copied bytes, so mode is selected at instance creation.
- [chosen] Append full request data only in host mode, leaving the original
  debt prefix untouched. Preserve arg2 for slot_start and lineage_write;
  copy write bytes at import time. Settle by ID also compacts the extension.
- [chosen] Default snapshots remain exactly v1 and cross-engine compatible.
  Host-mode snapshots deliberately use AMASNAP2 with debt length 197296,
  including the extension in the checksum; existing C hosts reject them.
  Maximum memory is 28 pages in a 2 MiB slot, versus 29 in default mode.
- [chosen] Other events can proceed while host requests are pending. The
  host delivers its answer before settling debt; wasm_next_event does not
  invent a reply or block the module's unrelated events.
