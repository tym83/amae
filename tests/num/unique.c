/* The printing rule of docs/reference.md (Values): a decimal is said with the
 * fewest significant digits that read back to the same decimal, and always
 * with a point or an exponent. So two unequal numbers never look alike: two
 * decimals differ in their text because each text reads back to its own
 * decimal, and a decimal never looks like a whole number, which is said in
 * plain digits. NaN, which is unequal even to itself, is the one exception. */
#include "num.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
static uint64_t bits(double d) { union { double d; uint64_t u; } v = {d}; return v.u; }
static double value(uint64_t u) { union { uint64_t u; double d; } v = {u}; return v.d; }
static unsigned long checked;
static void check(double d) {
    char text[40];
    amae_decimal_text(d, text);
    checked++;
    if (isnan(d)) {
        if (strcmp(text, "nan")) { fprintf(stderr, "NaN said as %s\n", text); exit(1); }
        return;
    }
    if (!strcmp(text, "inf") || !strcmp(text, "-inf")) {
        if (!isinf(d) || (d < 0) != (text[0] == '-')) { fprintf(stderr, "%a said as %s\n", d, text); exit(1); }
        return;
    }
    char *end;
    double back = amae_strtod(text, &end);
    if (*end || bits(back) != bits(d)) { fprintf(stderr, "%a said as %s reads back as %a\n", d, text, back); exit(1); }
    if (!strchr(text, '.') && !strchr(text, 'e')) { fprintf(stderr, "%a said as %s, like a whole number\n", d, text); exit(1); }
    /* not one digit too many: the text one significant digit shorter reads back differently */
    char shorter[40];
    int digits = 0;
    size_t len = strlen(text);
    if (len > 2 && !strcmp(text + len - 2, ".0")) len -= 2;   /* the point a whole-valued decimal gets */
    for (size_t i = 0; i < len && text[i] != 'e'; i++) if (text[i] >= '0' && text[i] <= '9') digits++;
    for (const char *p = text; *p == '-' || *p == '0' || *p == '.'; p++) if (*p == '0') digits--;
    if (digits > 1 && amae_general(d, digits - 1, shorter) > 0 && bits(amae_strtod(shorter, NULL)) == bits(d)) {
        fprintf(stderr, "%a said as %s although %s reads back to it\n", d, text, shorter);
        exit(1);
    }
}
static uint64_t state = UINT64_C(0x9e3779b97f4a7c15);
static uint64_t random_bits(void) { state ^= state << 13; state ^= state >> 7; state ^= state << 17; return state; }
int main(int argc, char **argv) {
    unsigned long count = argc > 1 ? strtoul(argv[1], NULL, 10) : 1000000;
    for (unsigned long i = 0; i < count; i++) check(value(random_bits()));
    /* whole-valued decimals, where a text without a point would pass for a whole number */
    for (int64_t n = -100000; n <= 100000; n++) check((double)n);
    for (int e = 0; e < 64; e++) { double p = ldexp(1, e); check(p); check(-p); check(p + 1); check(p - 1); }
    /* fractions next to whole numbers, as a period counter divided by 30000 gives */
    for (int64_t t = 0; t < 200000; t += 7) { double d = (double)t / 30000.0; check(d); check(nextafter(d, INFINITY)); }
    check(0.0); check(-0.0); check(INFINITY); check(-INFINITY); check(NAN);
    printf("number text: %lu decimals read back to themselves and never look like a whole number\n", checked);
    return 0;
}
