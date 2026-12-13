# K2 decisions

- [chosen] `soul NAME is heart [on cpu N]` declares the duty. Names heart
  and heartbeat remain implicit aliases, preserving existing programs.
- [chosen] Heart was also a reserved word, so permit it specifically in
  soul declarations and named soul targets, keeping expressions unchanged.
- [chosen] Store the duty on Soul at creation so ritual calls preserve it.
  Preserve the existing in-world-send stamp boundary; external ring service
  followed by a local courier send remains the documented kernel pattern.
- Repository audit: kernel/relations.amae is the only kernel program with
  a heartbeat soul. Rename its duty and targets to heart, declare it, and
  retain heartbeat_step as a ritual name. New tests cover both legacy names
  and an explicitly declared differently named duty.
