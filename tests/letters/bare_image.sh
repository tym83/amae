#!/bin/sh
# bare_image.sh OUT.mb prog0.amae [prog1.amae ...]: one kernel image whose
# CPUs run one program each (instance k runs the k-th program).
set -e
root=$(cd "$(dirname "$0")/../.." && pwd)
out=$1; shift
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
objects=
k=0
for source in "$@"; do
    "$root/bin/tc" --platform=bare "$source" -o "$work/p$k.o"
    if [ $k -gt 0 ]; then objcopy --redefine-sym amae_program=amae_program_$k "$work/p$k.o"; fi
    objects="$objects $work/p$k.o"
    k=$((k + 1))
done
${CC:-cc} -ffreestanding -nostdlib -mno-red-zone -fno-pic -no-pie -static "$root/runtime/bare/kernel.o" $objects \
    "$root/build/bare/libamae.a" -T "$root/runtime/bare/kernel.ld" -o "$work/image.elf"
cp "$work/image.elf" "${out%.mb}.elf"
objcopy -O elf32-i386 "$work/image.elf" "$out"
