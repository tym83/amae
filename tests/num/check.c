#include "num.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
void reference_text(double, char [40]);
double reference_parse(const char *, char **);
double reference_floor(double);
double reference_mod(double, double);
static uint64_t bits(double d) { union { double d; uint64_t u; } v = {d}; return v.u; }
static double value(uint64_t u) { union { uint64_t u; double d; } v = {u}; return v.d; }
static int equal(double a, double b) { return bits(a) == bits(b) || (isnan(a) && isnan(b)); }
static void parse(const char *text) {
    char *ea, *eb;
    double a = amae_strtod(text, &ea), b = reference_parse(text, &eb);
    if (!equal(a, b) || ea - text != eb - text) {
        fprintf(stderr, "parse mismatch: %s => %a / %a, consumed %td / %td\n", text, a, b, ea - text, eb - text);
        exit(1);
    }
}
static void check(double d, double divisor) {
    char a[40], b[40]; amae_decimal_text(d, a); reference_text(d, b);
    if (strcmp(a, b)) { fprintf(stderr, "format mismatch: %a => %s / %s\n", d, a, b); exit(1); }
    parse(b);
    if (!equal(amae_floor(d), reference_floor(d))) { fprintf(stderr, "floor mismatch: %a\n", d); exit(1); }
    if (!equal(amae_fmod(d, divisor), reference_mod(d, divisor))) { fprintf(stderr, "fmod mismatch: %a %% %a\n", d, divisor); exit(1); }
}
static uint64_t state = UINT64_C(0xa1ae1357913579);
static uint64_t random_bits(void) { state ^= state << 13; state ^= state >> 7; state ^= state << 17; return state; }
int main(int argc, char **argv) {
    unsigned long count = argc > 1 ? strtoul(argv[1], NULL, 10) : 10000000;
    const char *cases[] = {"", " ", "-0", "nan", "-nan(payload)", "infinity", "-inf", "0x1.fffffffffffffp1023", "0x1p-1074", "0x1p-1075", "0x1.0000000000001p-1075", "0x", "1e", "1e+", "1.00000000000000011102230246251565404236316680908203125", "1.00000000000000011102230246251565404236316680908203125001", "1.00000000000000033306690738754696212708950042724609375", "2.4703282292062327208828439643411068618252990130716238221279284125033775363510437593264991818081799618989828234772285886546332835517796989819938739800539093906315035659515570226392290858392449105184435931802849936536152500319370457678249219365623669863658480757001585769269903706311928279558551332927834338409351978015531246597263579574622766465272827220056374006485499977096599470454020828166226237857393450736339007967761930577506740176324673600968951340535537458516661134223766678604162159680461914467291840300530057530849048765391711386591646239524912623653881879636239373280423891018672348497668235089863385879256283027559956575244555072551893136908362547791869486679949683240497058205713185451396213837722826145437693412532098591327667236328125e-324", "1e99999", "1e-99999", "  -12.25tail"};
    for (size_t i = 0; i < sizeof cases / sizeof *cases; i++) parse(cases[i]);
    unsigned boundaries = 0;
    for (int e = 0; e < 2048; e++) for (int delta = -1; delta <= 1; delta++) {
        uint64_t u = (uint64_t)e << 52;
        if (!u && delta < 0) continue;
        u += delta;
        check(value(u), 3.0); check(value(u | UINT64_C(0x8000000000000000)), 0.1);
        boundaries += 2;
    }
    for (int e = -324; e <= 308; e++) {
        char text[30]; snprintf(text, sizeof text, "1e%d", e);
        double d = reference_parse(text, NULL);
        check(d, 7); check(nextafter(d, 0), 7); check(nextafter(d, INFINITY), 7);
        boundaries += 3;
    }
    for (unsigned long i = 0; i < count; i++) check(value(random_bits()), value(random_bits()));
    printf("numcheck: %lu random + %u boundary doubles and %zu parsing cases passed\n", count, boundaries, sizeof cases / sizeof *cases);
    return 0;
}
