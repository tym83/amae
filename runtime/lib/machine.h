/* The canonical commands of `ask machine` (design 6.5), as the core hands
 * them to pf_machine, read back by the platforms that turn them into their
 * own calls (wasm imports, the bare test kernel):
 *
 *   {"do":"lineage","index":I}            I = -1 is LINEAGE_HEAD, the newest record
 *   {"do":"record",FIELDS}                 the record is {FIELDS}
 *   {"do":"stop","slot":S}  or  {"do":"stop","slot":S,"reset":1}
 *   {"do":"start","slot":S,"gen":G}
 *
 * The core writes exactly these shapes, so reading them needs no JSON
 * parser: only the prefixes and the whole numbers after them. */
#ifndef AMAE_LIB_MACHINE_H
#define AMAE_LIB_MACHINE_H
#include <stddef.h>
#include <stdint.h>

enum { AMAE_MC_LINEAGE = 1, AMAE_MC_RECORD, AMAE_MC_STOP, AMAE_MC_START };

typedef struct {
    int op;
    int64_t slot, gen, reset, index;   /* index: lineage; gen: start */
    const char *fields;     /* record: the fields after "do", without the braces */
    size_t nfields;
} AmaeMachineCommand;

static inline int amae_mc_prefix(const char *s, size_t n, size_t *at, const char *p) {
    size_t k = 0;
    while (p[k]) {
        if (*at + k >= n || s[*at + k] != p[k]) return 0;
        k++;
    }
    *at += k;
    return 1;
}

static inline int amae_mc_number(const char *s, size_t n, size_t *at, int64_t *out) {
    int neg = 0;
    if (*at < n && s[*at] == '-') { neg = 1; (*at)++; }
    if (*at >= n || s[*at] < '0' || s[*at] > '9') return 0;
    int64_t v = 0;
    while (*at < n && s[*at] >= '0' && s[*at] <= '9') {
        if (v > 214748364700LL) return 0;
        v = v * 10 + (s[(*at)++] - '0');
    }
    *out = neg ? -v : v;
    return 1;
}

/* 1 and the command, or 0 for anything the core would not have written. */
static inline int amae_machine_command(const char *s, size_t n, AmaeMachineCommand *c) {
    size_t at = 0;
    c->op = 0;
    c->slot = c->gen = c->reset = c->index = 0;
    c->fields = NULL;
    c->nfields = 0;
    if (amae_mc_prefix(s, n, &at, "{\"do\":\"lineage\",\"index\":")) {
        if (!amae_mc_number(s, n, &at, &c->index)) return 0;
        c->op = AMAE_MC_LINEAGE;
    } else if (amae_mc_prefix(s, n, &at, "{\"do\":\"record\",")) {
        if (n < at + 1 || s[n - 1] != '}') return 0;
        c->fields = s + at;
        c->nfields = n - 1 - at;
        c->op = AMAE_MC_RECORD;
        return 1;
    } else if (amae_mc_prefix(s, n, &at, "{\"do\":\"stop\",\"slot\":")) {
        if (!amae_mc_number(s, n, &at, &c->slot)) return 0;
        if (amae_mc_prefix(s, n, &at, ",\"reset\":") && !amae_mc_number(s, n, &at, &c->reset)) return 0;
        c->op = AMAE_MC_STOP;
    } else if (amae_mc_prefix(s, n, &at, "{\"do\":\"start\",\"slot\":")) {
        if (!amae_mc_number(s, n, &at, &c->slot)) return 0;
        if (!amae_mc_prefix(s, n, &at, ",\"gen\":") || !amae_mc_number(s, n, &at, &c->gen)) return 0;
        c->op = AMAE_MC_START;
    }
    return c->op && at + 1 == n && s[at] == '}';
}
#endif
