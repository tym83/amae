#!/bin/sh
# The operating system at the commit pinned in tests/limits.json, for the
# kernel platform (docs/design/kernel.md 6.9), with its accepted handoff blob
# built: build/handoff.bin, whose hash shared/handoff/ACCEPTED names.
#
#   tests/kernel/os.sh DIR
#
# AMAE_OS_TREE names a clone to fetch from instead of GitHub.
set -eu
dir=$1
here=$(cd "$(dirname "$0")/../.." && pwd)
pin=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["os_commit"])' "$here/tests/limits.json")
[ ${#pin} = 40 ] || { echo "os.sh: os_commit must be a full 40-character commit" >&2; exit 1; }
[ -d "$dir/.git" ] || git clone -q "${AMAE_OS_TREE:-https://github.com/tym83/self-modifying-os.git}" "$dir"
git -C "$dir" cat-file -e "$pin^{commit}" 2>/dev/null || git -C "$dir" fetch -q origin
git -C "$dir" checkout -q --detach "$pin"
make -s -C "$dir" build/handoff.bin
