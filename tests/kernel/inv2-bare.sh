#!/bin/sh
# Invariant 2 of the operating system on the bare images of a tree
# (docs/design/kernel.md 6.2, rollout step 1; see inv2_bare.py).
#
#   tests/kernel/inv2-bare.sh TREE [BASE_TREE]
#
# The checker is tools/check-inv2.sh of tym83/self-modifying-os at the commit
# pinned as os_commit in TREE/tests/limits.json. The pin must be reachable
# from the operating system's master, and when BASE_TREE pins another commit
# the new pin must descend from it, unless AMAE_PIN_DOWNGRADE=1 (set by CI
# only for a pull request with the owner's pin-downgrade label).
set -eu
tree=$(cd "$1" && pwd)
base=${2:-}
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d /tmp/amae-inv2-XXXXXXXX)
trap 'rm -rf "$work"' EXIT HUP INT TERM
pin_of() {
    python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("os_commit", ""))' "$1"
}
pin=$(pin_of "$tree/tests/limits.json")
case $pin in
    [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]*) ;;
    *) echo "inv2: tests/limits.json pins no operating-system commit (os_commit)" >&2; exit 1 ;;
esac
[ ${#pin} = 40 ] || { echo "inv2: os_commit must be a full 40-character commit" >&2; exit 1; }
os=$work/os
git init -q "$os"
git -C "$os" remote add origin "${AMAE_OS_REPO:-https://github.com/tym83/self-modifying-os.git}"
git -C "$os" fetch -q --filter=blob:none origin master
if ! git -C "$os" merge-base --is-ancestor "$pin" FETCH_HEAD 2>/dev/null; then
    echo "inv2: the pin $pin is not reachable from the operating system's master" >&2
    exit 1
fi
if [ -n "$base" ] && [ -f "$base/tests/limits.json" ]; then
    old=$(pin_of "$base/tests/limits.json")
    if [ -n "$old" ] && [ "$old" != "$pin" ] && ! git -C "$os" merge-base --is-ancestor "$old" "$pin" 2>/dev/null; then
        if [ "${AMAE_PIN_DOWNGRADE:-0}" != 1 ]; then
            echo "inv2: the pin $pin does not descend from the base's pin $old; a downgrade needs the owner's pin-downgrade label" >&2
            exit 1
        fi
        echo "inv2: pin downgrade from $old to $pin, allowed by the pin-downgrade label"
    fi
fi
git -C "$os" checkout -q "$pin"
echo "inv2: checker of tym83/self-modifying-os at $pin"

# A copy of the tree, so the build never touches the tree under test.
src=$work/src
mkdir "$src"
(cd "$tree" && tar cf - --exclude=.git --exclude=build --exclude=runtime/bare/kernel.o .) | (cd "$src" && tar xf -)
nice make -s -C "$src" -j4 build/tc-core build/bare/libamae.a runtime/bare/kernel.o >/dev/null
status=0
for prog in examples/hello.amae tests/golden/crc32c/prog.amae tests/golden/machine-words/prog.amae; do
    [ -f "$src/$prog" ] || continue
    name=$(echo "$prog" | tr / -)
    (cd "$src" && AMAE_MEMORY="$work/memory" AMAE_HISTORY="$work/history" \
        bin/tc --platform=bare "$prog" -o "$work/$name.o")
    ${CC:-cc} -ffreestanding -nostdlib -mno-red-zone -fno-pic -no-pie -static \
        "$src/runtime/bare/kernel.o" "$work/$name.o" "$src/build/bare/libamae.a" \
        -T "$src/runtime/bare/kernel.ld" -Wl,-Map="$work/$name.map" -o "$work/$name.elf" 2>/dev/null
    python3 "$here/inv2_bare.py" --checker "$os/tools/check-inv2.sh" --map "$work/$name.map" \
        --bare-sources "$src/runtime/bare" "$work/$name.elf" || status=1
done
exit $status
