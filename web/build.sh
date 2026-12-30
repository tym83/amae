#!/bin/sh
# Builds the Amae handbook and the browser labs into one directory of static
# files: what the amae-web image serves and what GitHub Pages publishes.
#
#   web/build.sh <dist> [cache]
#
# Needs: make and a C compiler (the compiler itself, from the seed), emcc
# (Emscripten, the compiler for the browser), node (Clang compiles the
# runtime), python3 with markdown (the handbook), curl and sha512sum. The
# cache directory keeps the downloaded Clang between builds.
set -eu
dist=${1:?usage: web/build.sh <dist> [cache]}
cache=${2:-${TMPDIR:-/tmp}/amae-web-cache}
root=$(cd "$(dirname "$0")/.." && pwd)

# Clang and LLD for WebAssembly, built for WebAssembly (yowasp.org), the
# release of LLVM 21.1.4. The checksum is npm's integrity of the package.
YOWASP_VERSION=21.1.4-3
YOWASP_SHA512=xeAA7iFvDZ/C32d/h/BDSpmxEZePnorpi+EfaORDWwJN3c9rFXHvUVoHb+alo8U8jNaxJMWBLLGecT55D/YQKA==

mkdir -p "$dist" "$cache"
dist=$(cd "$dist" && pwd)
# The scripts are ES modules; node needs to be told so when the tests and the
# runtime build load them from here. Browsers ignore the file.
printf '{"type": "module"}\n' > "$dist/package.json"

echo "── the compiler, from its seed"
make -C "$root" build/tc-core.c >/dev/null

echo "── the compiler for the browser (Emscripten)"
mkdir -p "$dist/tc"
emcc -std=c11 -D_POSIX_C_SOURCE=200809L -D_DEFAULT_SOURCE -O2 -w -I"$root/runtime" \
    "$root/build/tc-core.c" "$root/runtime/amae.c" "$root/web/src/shim.c" -lm \
    -o "$dist/tc/tc-core.js" \
    -sMODULARIZE -sEXPORT_ES6 -sEXIT_RUNTIME -sALLOW_MEMORY_GROWTH -sFORCE_FILESYSTEM \
    -sEXPORTED_RUNTIME_METHODS=FS,callMain,ENV -sINVOKE_RUN=0 \
    -sENVIRONMENT=web,worker,node -sSTACK_SIZE=8388608

echo "── Clang for WebAssembly $YOWASP_VERSION"
tgz=$cache/yowasp-clang-$YOWASP_VERSION.tgz
if [ ! -s "$tgz" ]; then
  curl -fsSL -o "$tgz.part" "https://registry.npmjs.org/@yowasp/clang/-/clang-$YOWASP_VERSION.tgz"
  mv "$tgz.part" "$tgz"
fi
got=$(openssl dgst -sha512 -binary "$tgz" | openssl base64 -A)
if [ "$got" != "$YOWASP_SHA512" ]; then
  echo "❌ $tgz: sha512 $got, expected $YOWASP_SHA512" >&2
  rm -f "$tgz"
  exit 1
fi
rm -rf "$cache/package" "$dist/clang"
tar xzf "$tgz" -C "$cache"
mkdir -p "$dist/clang"
cp "$cache"/package/gen/* "$dist/clang/"
cp "$cache/package/README.md" "$dist/clang/README.md"

echo "── the wasm runtime, compiled with that Clang"
rm -rf "$dist/rt"
node "$root/web/tools/build-runtime.mjs" "$root" "$dist/clang/bundle.js" "$dist"

echo "── the library programs learn from"
rm -rf "$dist/lib"
mkdir -p "$dist/lib"
cp "$root"/lib/*.amae "$dist/lib/"

echo "── the labs"
cp "$root"/web/src/*.js "$root"/web/src/*.css "$root"/web/src/lab.html "$dist/"

echo "── the handbook"
python3 "$root/web/tools/handbook.py" "$root" "$dist"

echo "── compressed copies for gzip_static"
find "$dist" -type f \( -name '*.wasm' -o -name '*.tar' -o -name '*.js' -o -name '*.html' -o -name '*.json' -o -name '*.css' \) \
    ! -name '*.gz' -exec gzip -9 -k -f {} +

echo "── done: $(du -sh "$dist" | cut -f1) in $dist"
