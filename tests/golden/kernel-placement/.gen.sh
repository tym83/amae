set -e
case=$1; out=$(mktemp -d); here=$PWD
flags="-std=c11 -D_POSIX_C_SOURCE=200809L -D_DEFAULT_SOURCE -O1 -w -I$here/runtime"
if AMAE_LIB=$here/lib AMAE_MEMORY=$out/memory.json AMAE_HISTORY=$out/compiler.json build/tc-core < $case/prog.amae > $out/prog.c 2> $out/compile.err; then
  cc $flags $out/prog.c runtime/amae.c -o $out/prog -lm
  for k in 0 1; do (cd $out && AMAE_HISTORY=$out/history.json ./prog --feelings < /dev/null > $here/$case/out$k 2> $here/$case/err$k; printf "%s" $? > $here/$case/code$k) || true; done
else
  code=$?; for k in 0 1; do : > $case/out$k; cp $out/compile.err $case/err$k; printf "%s" $code > $case/code$k; done
fi
head -30 $case/out0 $case/err0 $case/code0
