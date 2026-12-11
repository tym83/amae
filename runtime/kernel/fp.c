/* The floating-point part of the kernel layer (docs/design/kernel.md 6.2):
 * what lib/wasm.amae cannot do with Amae decimals, which are IEEE doubles.
 * f32 arithmetic with a single rounding, round half to even, min and max
 * with signed zeros and NaN, and truncation with a range check. Values cross
 * the bridge as bit patterns in whole numbers (an f32 in the low 32 bits),
 * so a NaN keeps its payload. Freestanding: no libm, no libc. */
#include <stddef.h>
#include <stdint.h>

static double f64(int64_t bits) {
    union { int64_t i; double d; } u = {.i = bits};
    return u.d;
}

static int64_t f64_bits(double d) {
    union { double d; int64_t i; } u = {.d = d};
    return u.i;
}

static float f32(int64_t bits) {
    union { uint32_t i; float f; } u = {.i = (uint32_t)bits};
    return u.f;
}

static int64_t f32_bits(float f) {
    union { float f; uint32_t i; } u = {.f = f};
    return (int64_t)u.i;
}

static int f64_nan(int64_t bits) {
    return (bits & INT64_MAX) > 0x7ff0000000000000;
}

int64_t kl_fp_f32_round(int64_t x) { return f32_bits((float)f64(x)); }
int64_t kl_fp_f32_add(int64_t x, int64_t y) { return f32_bits(f32(x) + f32(y)); }
int64_t kl_fp_f32_sub(int64_t x, int64_t y) { return f32_bits(f32(x) - f32(y)); }
int64_t kl_fp_f32_mul(int64_t x, int64_t y) { return f32_bits(f32(x) * f32(y)); }
int64_t kl_fp_f32_div(int64_t x, int64_t y) { return f32_bits(f32(x) / f32(y)); }

int64_t kl_fp_f32_sqrt(int64_t x) {
    float f = f32(x);
#if defined(__x86_64__)
    __asm__("sqrtss %1, %0" : "=x"(f) : "x"(f));
#elif defined(__aarch64__)
    __asm__("fsqrt %s0, %s1" : "=w"(f) : "w"(f));
#else
    f = __builtin_sqrtf(f);
#endif
    return f32_bits(f);
}

/* Round half to even to an integral value: adding and taking away 2^52
 * rounds in the current mode, which is to nearest even. */
int64_t kl_fp_nearest(int64_t x) {
    int64_t magnitude = x & INT64_MAX;
    if (f64_nan(x)) return x | 0x0008000000000000;
    if (magnitude >= 0x4330000000000000) return x;
    volatile double big = 4503599627370496.0;
    volatile double r = f64(magnitude) + big;
    double rounded = r - big;
    return f64_bits(rounded) | (x & INT64_MIN);
}

int64_t kl_fp_min(int64_t x, int64_t y) {
    if (f64_nan(x)) return x | 0x0008000000000000;
    if (f64_nan(y)) return y | 0x0008000000000000;
    double a = f64(x), b = f64(y);
    if (a == b) return x | y;
    return a < b ? x : y;
}

int64_t kl_fp_max(int64_t x, int64_t y) {
    if (f64_nan(x)) return x | 0x0008000000000000;
    if (f64_nan(y)) return y | 0x0008000000000000;
    double a = f64(x), b = f64(y);
    if (a == b) return x & y;
    return a > b ? x : y;
}

/* Truncation of the f64 pattern x toward zero. flag[0] becomes 0 when the
 * result is exact, 1 for a NaN and 2 for a value out of the range. */
static int checked(int64_t x, uint8_t *flag, size_t n, double low, double high) {
    int verdict = 0;
    double d = f64(x);
    if (f64_nan(x)) verdict = 1;
    else if (!(d > low && d < high)) verdict = 2;
    if (n) flag[0] = (uint8_t)verdict;
    return verdict;
}

int64_t kl_fp_trunc_i32(int64_t x, uint8_t *flag, size_t n) {
    if (checked(x, flag, n, -2147483649.0, 2147483648.0)) return 0;
    return (int64_t)(int32_t)f64(x);
}

int64_t kl_fp_trunc_u32(int64_t x, uint8_t *flag, size_t n) {
    if (checked(x, flag, n, -1.0, 4294967296.0)) return 0;
    return (int64_t)(uint32_t)f64(x);
}

int64_t kl_fp_trunc_i64(int64_t x, uint8_t *flag, size_t n) {
    if (f64(x) == -9223372036854775808.0) {
        if (n) flag[0] = 0;
        return INT64_MIN;
    }
    if (checked(x, flag, n, -9223372036854775808.0, 9223372036854775808.0)) return 0;
    return (int64_t)f64(x);
}

int64_t kl_fp_trunc_u64(int64_t x, uint8_t *flag, size_t n) {
    if (checked(x, flag, n, -1.0, 18446744073709551616.0)) return 0;
    return (int64_t)(uint64_t)f64(x);
}

/* The names `use c function` reaches (kernel.md 6.2). */
#define ALIAS(name) __typeof__(name) amae_c_##name __attribute__((alias(#name)));
ALIAS(kl_fp_f32_round)
ALIAS(kl_fp_f32_add)
ALIAS(kl_fp_f32_sub)
ALIAS(kl_fp_f32_mul)
ALIAS(kl_fp_f32_div)
ALIAS(kl_fp_f32_sqrt)
ALIAS(kl_fp_nearest)
ALIAS(kl_fp_min)
ALIAS(kl_fp_max)
ALIAS(kl_fp_trunc_i32)
ALIAS(kl_fp_trunc_u32)
ALIAS(kl_fp_trunc_i64)
ALIAS(kl_fp_trunc_u64)
