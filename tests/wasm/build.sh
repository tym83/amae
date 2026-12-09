#!/bin/sh
# Build the reference hosts from pinned sources (tests/wasm/pins):
#   OUT/host-wasm3, OUT/host-wamr   the Amae reference hosts
#   OUT/wasm3, OUT/iwasm            the stock engine CLIs, peers for the OS set
#   OUT/wabt/bin/                   WABT, pinned by version and checksum
# Usage: tests/wasm/build.sh [OUT]      (default build/wasm)
# Sources are cached in AMAE_WASM_DEPS (default OUT/deps); nothing is
# downloaded when the pinned revisions are already there.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=${1:-build/wasm}
mkdir -p "$out"
out=$(CDPATH= cd -- "$out" && pwd)
deps=${AMAE_WASM_DEPS:-$out/deps}
mkdir -p "$deps"
pin() { sed -n "s/^$1=//p" "$here/pins"; }
cc=${HOST_CC:-cc}
jobs=${JOBS:-4}

fetch() {
    directory=$deps/$1 repository=$2 revision=$3
    if [ "$(git -C "$directory" rev-parse HEAD 2>/dev/null || true)" != "$revision" ]; then
        rm -rf "$directory"
        git init -q "$directory"
        git -C "$directory" remote add origin "$repository"
        git -C "$directory" fetch -q --depth 1 origin "$revision"
        git -C "$directory" checkout -q --detach "$revision"
    fi
    [ "$(git -C "$directory" rev-parse HEAD)" = "$revision" ] || { echo "$1 is not at $revision" >&2; exit 1; }
    [ -z "$(git -C "$directory" status --porcelain --untracked-files=no)" ] || { echo "$1 has local changes" >&2; exit 1; }
}
fetch wasm3 "$(pin WASM3_REPO)" "$(pin WASM3_COMMIT)"
fetch wamr "$(pin WAMR_REPO)" "$(pin WAMR_COMMIT)"

wabt=$deps/wabt-$(pin WABT_VERSION)
if [ ! -x "$wabt/bin/wasm-validate" ]; then
    curl -fsSL -o "$deps/wabt.tar.gz" "$(pin WABT_URL)"
    echo "$(pin WABT_SHA256)  $deps/wabt.tar.gz" | sha256sum -c - >/dev/null
    tar xzf "$deps/wabt.tar.gz" -C "$deps"
    rm "$deps/wabt.tar.gz"
fi
[ "$("$wabt/bin/wasm-validate" --version)" = "$(pin WABT_VERSION)" ]
rm -f "$out/wabt"
ln -s "$wabt" "$out/wabt"

# Stock CLIs, configured as the operating system's tools/build-wasm-host.sh.
nice cmake -S "$deps/wasm3" -B "$out/wasm3-cli" -DBUILD_WASI=none -DCMAKE_BUILD_TYPE=Release >/dev/null
nice cmake --build "$out/wasm3-cli" -j"$jobs" >/dev/null
cp "$out/wasm3-cli/wasm3" "$out/wasm3"
nice cmake -S "$deps/wamr/product-mini/platforms/linux" -B "$out/wamr" \
    -DCMAKE_BUILD_TYPE=Release -DWAMR_BUILD_INTERP=1 -DWAMR_BUILD_FAST_INTERP=0 \
    -DWAMR_BUILD_AOT=0 -DWAMR_BUILD_JIT=0 -DWAMR_BUILD_FAST_JIT=0 \
    -DWAMR_BUILD_BULK_MEMORY=1 -DWAMR_BUILD_SIMD=0 -DWAMR_BUILD_REF_TYPES=1 \
    -DWAMR_BUILD_LIBC_WASI=0 >/dev/null
nice cmake --build "$out/wamr" -j"$jobs" >/dev/null
cp "$out/wamr/iwasm" "$out/iwasm"

flags="-std=gnu11 -O2 -g -Wall -Wno-unused-function"
w3=$deps/wasm3/source
nice "$cc" $flags -include "$here/host-wasm3/config.h" -I"$w3" \
    -DWASM3_REVISION="\"$(pin WASM3_COMMIT)\"" -w \
    "$w3"/m3_bind.c "$w3"/m3_code.c "$w3"/m3_compile.c "$w3"/m3_core.c "$w3"/m3_deterministic.c \
    "$w3"/m3_env.c "$w3"/m3_exec.c "$w3"/m3_function.c "$w3"/m3_info.c "$w3"/m3_module.c \
    "$w3"/m3_parse.c "$w3"/m3_snapshot.c "$w3"/m3_validate.c "$w3"/m3_xxh64.c \
    "$here/common/host.c" "$here/host-wasm3/engine.c" -lm -lpthread -o "$out/host-wasm3"
nice "$cc" $flags -I"$deps/wamr/core/iwasm/include" -DWAMR_REVISION="\"$(pin WAMR_COMMIT)\"" \
    "$here/common/host.c" "$here/host-wamr/engine.c" "$out/wamr/libvmlib.a" \
    -lm -lpthread -ldl -o "$out/host-wamr"
"$out/host-wasm3" --version
"$out/host-wamr" --version
