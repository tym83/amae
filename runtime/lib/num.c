/* Exact rational conversion. Binary64 boundaries are dyadic rationals;
 * integer arithmetic decides rounding, including halfway ties to even.
 * The decimal formatter rounds the exact expansion at the requested decimal
 * digit, then uses the same fixed/scientific choice as printf's %g. */
#include "num.h"
#include "mem.h"
#include <stddef.h>
AMAE_INSTANCE_LOCAL int amae_num_range;
#define NLIMB 192
/* At most 1200 retained decimal digits plus a sticky remainder. Every
 * binary64 rounding boundary has fewer than 1100 significant decimal digits.
 * The count comes first: after the limbs it would sit at offset 0x300, the
 * offset of the local APIC's interrupt command register, and every store to
 * it would be a false positive of the operating system's invariant-2 checker
 * (docs/design/kernel.md 6.2). */
typedef struct { int n; uint32_t v[NLIMB]; } Big;
static void trim(Big *a) { while (a->n && !a->v[a->n - 1]) a->n--; }
static void small(Big *a, uint64_t x) {
    a->n = 0;
    while (x) { a->v[a->n++] = (uint32_t)x; x >>= 32; }
}
static void mul(Big *a, uint32_t m, uint32_t add) {
    uint64_t carry = add;
    for (int i = 0; i < a->n; i++) { carry += (uint64_t)a->v[i] * m; a->v[i] = (uint32_t)carry; carry >>= 32; }
    if (carry) a->v[a->n++] = (uint32_t)carry;
}
static void shift(Big *a, int bits) {
    if (!a->n || !bits) return;
    int words = bits / 32; bits %= 32;
    for (int i = a->n - 1; i >= 0; i--) a->v[i + words] = a->v[i];
    for (int i = 0; i < words; i++) a->v[i] = 0;
    a->n += words;
    if (bits) {
        uint64_t carry = 0;
        for (int i = words; i < a->n; i++) {
            carry |= (uint64_t)a->v[i] << bits;
            a->v[i] = (uint32_t)carry; carry >>= 32;
        }
        if (carry) a->v[a->n++] = (uint32_t)carry;
    }
}
static int cmp(const Big *a, const Big *b) {
    if (a->n != b->n) return a->n > b->n ? 1 : -1;
    for (int i = a->n - 1; i >= 0; i--) if (a->v[i] != b->v[i]) return a->v[i] > b->v[i] ? 1 : -1;
    return 0;
}
static void sub(Big *a, const Big *b) {
    uint64_t borrow = 0;
    for (int i = 0; i < a->n; i++) {
        uint64_t x = a->v[i], y = (i < b->n ? b->v[i] : 0) + borrow;
        a->v[i] = (uint32_t)(x - y); borrow = x < y;
    }
    trim(a);
}
static int bitlen(const Big *a) {
    if (!a->n) return 0;
    uint32_t x = a->v[a->n - 1]; int bits = 0;
    while (x) { bits++; x >>= 1; }
    return (a->n - 1) * 32 + bits;
}
static uint32_t divsmall(Big *a, uint32_t d) {
    uint64_t rem = 0;
    for (int i = a->n - 1; i >= 0; i--) {
        uint64_t x = (rem << 32) | a->v[i];
        a->v[i] = (uint32_t)(x / d); rem = x % d;
    }
    trim(a); return (uint32_t)rem;
}
static double from_bits(uint64_t u) { union { uint64_t u; double d; } x = {u}; return x.d; }
static uint64_t to_bits(double d) { union { double d; uint64_t u; } x = {d}; return x.u; }
static int whitespace(char c) { return c == ' ' || (c >= '\t' && c <= '\r'); }
static int digit(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'z') return c - 'a' + 10;
    if (c >= 'A' && c <= 'Z') return c - 'A' + 10;
    return -1;
}
uint64_t amae_strtoull(const char *s, char **end, int base) {
    const char *original = s;
    while (whitespace(*s)) s++;
    int neg = *s == '-'; if (*s == '-' || *s == '+') s++;
    if ((!base || base == 16) && s[0] == '0' && (s[1] == 'x' || s[1] == 'X') && digit(s[2]) >= 0 && digit(s[2]) < 16) { base = 16; s += 2; }
    if (!base) base = *s == '0' ? 8 : 10;
    const char *start = s; uint64_t n = 0; int overflow = 0;
    while (digit(*s) >= 0 && digit(*s) < base) {
        unsigned d = (unsigned)digit(*s++);
        if (n > (UINT64_MAX - d) / (unsigned)base) overflow = 1;
        n = n * (unsigned)base + d;
    }
    if (end) *end = (char *)(s == start ? original : s);
    if (overflow) { amae_num_range = 1; return UINT64_MAX; }
    return neg ? -n : n;
}
int64_t amae_strtoll(const char *s, char **end, int base) {
    const char *p = s; while (whitespace(*p)) p++;
    int neg = *p == '-';
    uint64_t n = amae_strtoull(s, end, base);
    if (neg) {
        uint64_t magnitude = -n;
        if (magnitude > UINT64_C(0x8000000000000000)) { amae_num_range = 1; return INT64_MIN; }
        return (int64_t)n;
    }
    if (n > INT64_MAX) { amae_num_range = 1; return INT64_MAX; }
    return (int64_t)n;
}
static int word(const char *s, const char *w) {
    while (*w) { if ((*s++ | 32) != *w++) return 0; } return 1;
}
static double rational(Big a, Big b, int sticky, uint64_t sign) {
    if (!a.n) return from_bits(sign);
    int exponent = bitlen(&a) - bitlen(&b);
    Big t;
    if (exponent >= 0) { t = b; shift(&t, exponent); if (cmp(&a, &t) < 0) exponent--; }
    else { t = a; shift(&t, -exponent); if (cmp(&t, &b) < 0) exponent--; }
    if (exponent > 1023) return from_bits(sign | UINT64_C(0x7ff0000000000000));
    if (exponent < -1075) return from_bits(sign);
    int scale = exponent < -1022 ? 1074 : 52 - exponent;
    if (scale >= 0) shift(&a, scale); else shift(&b, -scale);
    uint64_t q = 0;
    int bits = bitlen(&a) - bitlen(&b);
    for (int i = bits; i >= 0; i--) {
        t = b; shift(&t, i);
        if (cmp(&a, &t) >= 0) { sub(&a, &t); q |= UINT64_C(1) << i; }
    }
    shift(&a, 1);
    int half = cmp(&a, &b);
    if (half > 0 || (half == 0 && (sticky || (q & 1)))) q++;
    if (exponent < -1022) return from_bits(sign | q);
    if (q == UINT64_C(0x20000000000000)) { q >>= 1; exponent++; }
    if (exponent > 1023) return from_bits(sign | UINT64_C(0x7ff0000000000000));
    return from_bits(sign | ((uint64_t)(exponent + 1023) << 52) | (q & UINT64_C(0xfffffffffffff)));
}
double amae_strtod(const char *s, char **end) {
    const char *original = s;
    while (whitespace(*s)) s++;
    uint64_t sign = *s == '-' ? UINT64_C(0x8000000000000000) : 0;
    if (*s == '-' || *s == '+') s++;
    if (word(s, "inf")) {
        s += 3; if (word(s, "inity")) s += 5;
        if (end) *end = (char *)s;
        return from_bits(sign | UINT64_C(0x7ff0000000000000));
    }
    if (word(s, "nan")) {
        s += 3;
        if (*s == '(') {
            const char *p = s + 1;
            while (digit(*p) >= 0 || *p == '_') p++;
            if (*p == ')') s = p + 1;
        }
        if (end) *end = (char *)s;
        return from_bits(sign | UINT64_C(0x7ff8000000000000));
    }
    int base = 10, hex = 0;
    if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) {
        const char *p = s + 2; if (*p == '.') p++;
        if (digit(*p) >= 0 && digit(*p) < 16) { s += 2; hex = 1; base = 16; }
    }
    Big a, b; small(&a, 0); small(&b, 1);
    int point = 0, any = 0, retained = 0, exponent = 0, sticky = 0;
    while (1) {
        int d = digit(*s);
        if (*s == '.' && !point) { point = 1; s++; continue; }
        if (d < 0 || d >= base) break;
        any = 1; s++;
        if (point) exponent -= hex ? 4 : 1;
        if (!a.n && !d) continue;
        if (retained < 1200) { mul(&a, (uint32_t)base, (uint32_t)d); retained++; }
        else { exponent += hex ? 4 : 1; sticky |= d != 0; }
    }
    if (!any) { if (end) *end = (char *)original; return 0; }
    if ((*s | 32) == (hex ? 'p' : 'e')) {
        const char *p = s + 1; int minus = *p == '-'; if (*p == '+' || *p == '-') p++;
        if (*p >= '0' && *p <= '9') {
            int e = 0;
            while (*p >= '0' && *p <= '9') { if (e < 100000) e = e * 10 + *p - '0'; p++; }
            exponent += minus ? -e : e; s = p;
        }
    }
    if (end) *end = (char *)s;
    if (!a.n) return from_bits(sign);
    int order = hex ? bitlen(&a) + exponent : retained + exponent;
    if (order > (hex ? 1025 : 310)) return from_bits(sign | UINT64_C(0x7ff0000000000000));
    if (order < (hex ? -1075 : -325)) return from_bits(sign);
    if (hex) { if (exponent >= 0) shift(&a, exponent); else shift(&b, -exponent); }
    else if (exponent >= 0) { for (int i = 0; i < exponent; i++) mul(&a, 10, 0); }
    else { for (int i = 0; i < -exponent; i++) mul(&b, 10, 0); }
    return rational(a, b, sticky, sign);
}
/* The exact expansion fits in 1075 digits, including subnormals. */
static int expansion(double d, char *digits, int *exponent) {
    uint64_t u = to_bits(d) & UINT64_C(0x7fffffffffffffff);
    int e = (int)(u >> 52);
    uint64_t m = u & UINT64_C(0xfffffffffffff);
    if (e) m |= UINT64_C(0x10000000000000);
    e = (e ? e : 1) - 1023 - 52;
    Big a; small(&a, m);
    int scale = 0;
    if (e >= 0) shift(&a, e);
    else { scale = -e; for (int i = 0; i < -e; i++) mul(&a, 5, 0); }
    char reverse[1200]; int n = 0;
    while (a.n) {
        uint32_t chunk = divsmall(&a, 1000000000);
        int k = 0;
        do { reverse[n++] = (char)('0' + chunk % 10); chunk /= 10; k++; } while (chunk || (a.n && k < 9));
    }
    if (!n) reverse[n++] = '0';
    for (int i = 0; i < n; i++) digits[i] = reverse[n - i - 1];
    *exponent = n - scale - 1;
    if (!m) *exponent = 0;
    return n;
}
static int general_digits(uint64_t u, int precision, char *out, const char *exact, int n, int e) {
    char *p = out;
    if (u >> 63) *p++ = '-';
    if ((u & UINT64_C(0x7ff0000000000000)) == UINT64_C(0x7ff0000000000000)) {
        amae_strcpy(p, (u & UINT64_C(0xfffffffffffff)) ? "nan" : "inf");
        return (int)amae_strlen(out);
    }
    if (precision < 1) precision = 1;
    if (precision > 17) precision = 17;
    char digits[1200];
    amae_memcpy(digits, exact, (size_t)n);
    if (n > precision) {
        int round = digits[precision] > '5';
        if (digits[precision] == '5') {
            round = (digits[precision - 1] - '0') & 1;
            for (int i = precision + 1; i < n; i++) round |= digits[i] != '0';
        }
        n = precision;
        if (round) {
            int i = n - 1;
            while (i >= 0 && digits[i] == '9') digits[i--] = '0';
            if (i >= 0) digits[i]++; else { digits[0] = '1'; e++; }
        }
    }
    while (n > 1 && digits[n - 1] == '0') n--;
    if (e < -4 || e >= precision) {
        *p++ = digits[0];
        if (n > 1) { *p++ = '.'; for (int i = 1; i < n; i++) *p++ = digits[i]; }
        *p++ = 'e'; *p++ = e < 0 ? '-' : '+';
        unsigned x = (unsigned)(e < 0 ? -e : e);
        if (x >= 100) *p++ = (char)('0' + x / 100);
        *p++ = (char)('0' + x / 10 % 10); *p++ = (char)('0' + x % 10);
    } else if (e < 0) {
        *p++ = '0'; *p++ = '.';
        for (int i = -1; i > e; i--) *p++ = '0';
        for (int i = 0; i < n; i++) *p++ = digits[i];
    } else {
        for (int i = 0; i <= e || i < n; i++) {
            if (i == e + 1) *p++ = '.';
            *p++ = i < n ? digits[i] : '0';
        }
    }
    *p = 0; return (int)(p - out);
}
int amae_general(double d, int precision, char *out) {
    char digits[1200]; int e = 0, n = 0;
    uint64_t u = to_bits(d);
    if ((u & UINT64_C(0x7ff0000000000000)) != UINT64_C(0x7ff0000000000000)) n = expansion(d, digits, &e);
    return general_digits(u, precision, out, digits, n, e);
}
void amae_decimal_text(double d, char out[40]) {
    if (d != d) { amae_strcpy(out, "nan"); return; }
    if ((to_bits(d) & UINT64_C(0x7fffffffffffffff)) == UINT64_C(0x7ff0000000000000)) {
        amae_strcpy(out, d < 0 ? "-inf" : "inf"); return;
    }
    char digits[1200]; int e, n = expansion(d, digits, &e);
    for (int p = 1; p <= 17; p++) {
        general_digits(to_bits(d), p, out, digits, n, e);
        if (amae_strtod(out, NULL) == d) break;
    }
    if (!amae_strchr(out, '.') && !amae_strchr(out, 'e') && !amae_strchr(out, 'n')) amae_strcat(out, ".0");
}
double amae_floor(double d) {
    uint64_t u = to_bits(d); int e = (int)((u >> 52) & 2047) - 1023;
    if (e >= 52 || !(u << 1)) return d;
    if (e < 0) return u >> 63 ? -1 : 0;
    uint64_t mask = (UINT64_C(1) << (52 - e)) - 1;
    if (!(u & mask)) return d;
    if (u >> 63) u += mask;
    return from_bits(u & ~mask);
}
double amae_fmod(double x, double y) {
    uint64_t sign = to_bits(x) & UINT64_C(0x8000000000000000);
    uint64_t a = to_bits(x) & ~sign, b = to_bits(y) & UINT64_C(0x7fffffffffffffff);
    if (!b || a >= UINT64_C(0x7ff0000000000000) || b > UINT64_C(0x7ff0000000000000)) return (x * y) / (x * y);
    if (a < b) return x;
    if (a == b) return from_bits(sign);
    int ea = (int)(a >> 52), eb = (int)(b >> 52);
    if (!ea) { ea = 1; while (!(a >> 52)) { a <<= 1; ea--; } }
    else a = (a & UINT64_C(0xfffffffffffff)) | UINT64_C(0x10000000000000);
    if (!eb) { eb = 1; while (!(b >> 52)) { b <<= 1; eb--; } }
    else b = (b & UINT64_C(0xfffffffffffff)) | UINT64_C(0x10000000000000);
    for (; ea > eb; ea--) { if (a >= b) a -= b; a <<= 1; }
    if (a >= b) a -= b;
    if (!a) return from_bits(sign);
    while (!(a >> 52)) { a <<= 1; ea--; }
    if (ea > 0) a = (a & UINT64_C(0xfffffffffffff)) | ((uint64_t)ea << 52);
    else a >>= 1 - ea;
    return from_bits(sign | a);
}
