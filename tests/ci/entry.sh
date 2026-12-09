#!/bin/sh
# Select by the base's capability, never by files present in the PR.
set -eu
previous=
base=$1
subject=$2
shift 2
job=
for argument in "$@"; do
    [ "$previous" != --job ] || job=$argument
    previous=$argument
done
# The pull request that introduces the wasm harness is covered by the
# gate-approved label alone (design section 12); afterwards the base runs it.
if [ -f "$base/tests/ci/run.py" ] && { [ "$job" != wasm ] || [ -f "$base/tests/wasm/test_wasm.py" ]; }; then
    harness=$base
    echo "CI harness: base $harness"
else
    harness=$(mktemp -d /tmp/amae-ci-bootstrap-XXXXXXXX)
    trap 'rm -rf "$harness"' EXIT HUP INT TERM
    # Keep the introducing PR's harness separate from the compilation tree.
    python3 - "$subject" "$harness" <<'PY'
from pathlib import Path
import shutil
import sys
shutil.copytree(Path(sys.argv[1]), Path(sys.argv[2]), dirs_exist_ok=True,
                ignore=shutil.ignore_patterns('.git', 'build', '__pycache__', '*.o'))
PY
    echo "CI harness: bootstrap $harness"
fi
python3 "$harness/tests/ci/run.py" "$subject" "$@"
