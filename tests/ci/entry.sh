#!/bin/sh
# Select by the base's capability, never by files present in the PR.
set -eu
base=$1
subject=$2
shift 2
if [ -f "$base/tests/ci/run.py" ]; then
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
