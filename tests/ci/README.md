The workflow checks out the base into `trusted/` and the tested commit into
`subject/`. `run.py` removes the latter's recordings and build outputs,
installs base build recipes and auxiliary fixtures, and directly executes
base comparators. The compiler sees copies of golden sources without their
recordings. Tests added in a PR enter the trusted suite after review and merge;
they must also be run locally before that merge.

`selftest.py` makes real scratch Git commits for additions, renames, changed
recordings, symlinks and deletions. The bypass fixtures pair the disabled
Makefile/shell tests with an incorrect compiler result: otherwise correct
code would pass an independent harness even with a disabled PR test. The
normal first probe of each CI job must detect that incorrect result. A third
fixture tries to embed a recording from the compilation checkout and fails
because that file is absent. These checks do not claim to sandbox arbitrary
malicious code capable of reading other directories on the same runner.

Rollout requires installing this reviewed harness and `gate-files.yml` in the
base branch before PR checks can use them. There is deliberately no fallback
to a PR-supplied harness. On GitHub, require `gate-files` and all four CI jobs,
enable `enforce_admins`, then open the design's fixture PR that turns the test
workflow green unconditionally. It must remain blocked until the owner sets
`gate-approved`; another push must remove that label. API mocks and local
fixtures cannot verify branch protection, actual label permissions or this
rollout PR. No fixture PR is opened or pushed by the local test suite.
