/* Helpers a compiler may call instead of emitting instructions, which clang
 * would otherwise take from compiler-rt: on wasm32 the overflow checks of
 * 64-bit multiplication become a 128-bit multiplication. They are written
 * with 64-bit halves, so they call nothing themselves, and a module imports
 * nothing from "env". Only the wasm build links this file. */
#include <stdint.h>

typedef union {
    unsigned __int128 all;
    struct { uint64_t low, high; } s;   /* little-endian, as wasm32 and x86-64 are */
} Wide;

/* The 128-bit product of two 64-bit numbers. */
static Wide multiply64(uint64_t a, uint64_t b) {
    uint64_t a0 = a & 0xffffffffu, a1 = a >> 32, b0 = b & 0xffffffffu, b1 = b >> 32;
    uint64_t p00 = a0 * b0, p01 = a0 * b1, p10 = a1 * b0, p11 = a1 * b1;
    uint64_t middle = (p00 >> 32) + (p01 & 0xffffffffu) + (p10 & 0xffffffffu);
    Wide r;
    r.s.low = (middle << 32) | (p00 & 0xffffffffu);
    r.s.high = p11 + (p01 >> 32) + (p10 >> 32) + (middle >> 32);
    return r;
}

/* __multi3: the low 128 bits of a 128-bit product, signed or not alike. */
__int128 __multi3(__int128 a, __int128 b) {
    Wide x, y;
    x.all = (unsigned __int128)a;
    y.all = (unsigned __int128)b;
    Wide r = multiply64(x.s.low, y.s.low);
    r.s.high += x.s.low * y.s.high + x.s.high * y.s.low;
    return (__int128)r.all;
}
