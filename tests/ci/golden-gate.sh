#!/bin/sh
set -eu
cd "$1"
git diff --no-renames --diff-filter=MDT --exit-code origin/main...HEAD -- tests/golden
