/* Test-only injection for ADR-5, included at the end of an instrumented
 * unity build (tests/poison/inject.py). Every t_fail site of the core is
 * numbered; AMAE_FAIL_AT=n[:k] makes the k-th visit (default the first) of
 * site n fail whatever its condition says. After the turn in which the forced
 * failure happened, the digest of the whole world is written to
 * AMAE_DIGEST_FILE. AMAE_FAIL_TRACE=file records how often each site ran.
 * The same file is compiled into the reference build of the setjmp runtime,
 * so it touches only the fields both runtimes share. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define AMAE_SITES 1024
static long amae_hits[AMAE_SITES];
static int amae_target = -1;
static long amae_target_visit = 1;
static int amae_forced, amae_digested, amae_inited;
static World *amae_seen;

static void amae_digest_now(World *w);

static void amae_inject_exit(void) {
    const char *trace = getenv("AMAE_FAIL_TRACE");
    if (trace) {
        FILE *f = fopen(trace, "w");
        if (f) {
            for (int i = 0; i < AMAE_SITES; i++) if (amae_hits[i]) fprintf(f, "%d %ld\n", i, amae_hits[i]);
            fclose(f);
        }
    }
    if (amae_forced && !amae_digested && amae_seen) amae_digest_now(amae_seen);
}

static void amae_inject_init(void) {
    if (amae_inited) return;
    amae_inited = 1;
    const char *at = getenv("AMAE_FAIL_AT");
    if (at && *at) {
        amae_target = atoi(at);
        const char *visit = strchr(at, ':');
        if (visit) amae_target_visit = atol(visit + 1);
    }
    atexit(amae_inject_exit);
}

int amae_force(int site) {
    amae_inject_init();
    if (site < 0 || site >= AMAE_SITES) abort();
    long visit = ++amae_hits[site];
    if (site == amae_target && visit == amae_target_visit) { amae_forced = 1; return 1; }
    return 0;
}

typedef struct { uint64_t h; } Digest;
static void dg_bytes(Digest *d, const void *p, size_t n) {
    const unsigned char *b = p;
    for (size_t i = 0; i < n; i++) { d->h ^= b[i]; d->h *= 1099511628211ULL; }
}
static void dg_int(Digest *d, int64_t v) { dg_bytes(d, &v, sizeof v); }
static void dg_dbl(Digest *d, double v) { dg_bytes(d, &v, sizeof v); }
static void dg_str(Digest *d, const char *s, int64_t n) { dg_int(d, n); if (n > 0) dg_bytes(d, s, (size_t)n); }
static void dg_value(Digest *d, Value v) {
    dg_int(d, v.tag);
    switch (v.tag) {
    case T_INT: dg_int(d, v.i); break;
    case T_DEC: dg_dbl(d, v.d); break;
    case T_STR: dg_str(d, v.s, v.n); break;
    case T_BYTES: dg_str(d, v.s, v.n); break;
    default:
        dg_int(d, (int64_t)v.o->n);
        for (size_t i = 0; i < v.o->n; i++) {
            if (v.tag == T_MAP) dg_str(d, v.o->keys[i], v.o->klen[i]);
            dg_value(d, v.o->v[i]);
        }
    }
}
static void dg_slots(Digest *d, const Slot *mem, int n) {
    dg_int(d, n);
    for (int i = 0; i < n; i++) {
        dg_int(d, mem[i].set);
        if (mem[i].set) { dg_int(d, mem[i].touched); dg_value(d, mem[i].v); }
    }
}
static void dg_table(Digest *d, const Table *t) {
    dg_int(d, (int64_t)t->n);
    for (size_t i = 0; i < t->cap; i++)
        if (t->e[i].key) { dg_str(d, t->e[i].key, t->e[i].klen); dg_int(d, t->e[i].val); }
}
static void dg_list(Digest *d, const List *l) {
    dg_int(d, (int64_t)l->n);
    for (size_t i = 0; i < l->n; i++) dg_value(d, l->v[i]);
}

static void amae_digest_now(World *w) {
    amae_digested = 1;
    Digest d = {1469598103934665603ULL};
    dg_int(&d, w->round); dg_int(&d, w->ending); dg_int(&d, w->runs);
    dg_int(&d, (int64_t)w->nsouls);
    for (size_t i = 0; i < w->nsouls; i++) {
        Soul *s = w->order[i];
        dg_int(&d, s->id); dg_str(&d, s->name, s->nlen);
        dg_int(&d, s->unit); dg_int(&d, s->pc);
        dg_slots(&d, s->mem, w->p->units[s->unit].nslots);
        dg_table(&d, &s->notes);
        dg_int(&d, (int64_t)s->nnotes);
        for (size_t k = 0; k < s->nnotes; k++) dg_value(&d, s->notev[k]);
        dg_int(&d, (int64_t)s->nframes);
        for (size_t k = 0; k < s->nframes; k++) {
            Frame *f = &s->frames[k];
            dg_int(&d, f->unit); dg_int(&d, f->pc); dg_int(&d, f->into); dg_int(&d, f->began);
            dg_slots(&d, f->mem, w->p->units[f->unit].nslots);
        }
        dg_int(&d, s->step); dg_int(&d, s->arrived); dg_int(&d, s->done);
        dg_int(&d, (int64_t)s->nfears);
        for (size_t k = 0; k < s->nfears; k++) { dg_int(&d, s->fears[k].who); dg_int(&d, s->fears[k].left); }
        dg_int(&d, s->sleeping); dg_dbl(&d, s->sleeping ? s->wake : 0);
        dg_int(&d, s->heard_any);
        if (s->heard_any) dg_value(&d, s->last_heard);
        dg_int(&d, (int64_t)s->nletters);
        for (size_t k = 0; k < s->nletters; k++) {
            Letter *l = &s->letters[k];
            dg_int(&d, l->from); dg_int(&d, l->arrives); dg_int(&d, l->read); dg_value(&d, l->v);
        }
        dg_int(&d, s->style); dg_int(&d, s->warmth_owed); dg_int(&d, s->partner);
        dg_int(&d, s->tg_unit); dg_int(&d, s->tg_depth); dg_int(&d, s->tg_start);
        dg_int(&d, s->tg_end); dg_int(&d, s->tg_apart); dg_int(&d, s->tg_arrived);
        dg_table(&d, &s->guarded);
        dg_int(&d, (int64_t)s->nhandlers);
        for (size_t k = 0; k < s->nhandlers; k++) {
            Handler *h = &s->handlers[k];
            dg_int(&d, h->unit); dg_int(&d, h->depth); dg_int(&d, h->start);
            dg_int(&d, h->end); dg_int(&d, h->to); dg_int(&d, h->slot);
        }
    }
    dg_int(&d, (int64_t)w->nrels);
    for (size_t i = 0; i < w->nrels; i++) {
        Rel *r = w->rels[i];
        int64_t fields[] = {r->a, r->b, r->met, r->gift, r->closed, r->left, r->abandoned, r->trust,
                            r->intimacy, r->passion, r->commitment, r->pressure, r->last_meet, r->faded,
                            r->distance, r->contact, r->apart_counted, r->attention_counted, r->resentment,
                            r->shame, r->hope, r->jealous, r->consent, r->crossings, r->chemistry, r->love,
                            r->close, r->kindled};
        for (size_t k = 0; k < sizeof fields / sizeof *fields; k++) dg_int(&d, fields[k]);
        dg_list(&d, &r->heard);
        dg_list(&d, &r->scars);
    }
    const char *path = getenv("AMAE_DIGEST_FILE");
    if (!path) return;
    FILE *f = fopen(path, "a");
    if (!f) return;
    fprintf(f, "round %lld digest %016llx\n", (long long)w->round, (unsigned long long)d.h);
    fclose(f);
}

void amae_inject_turn(World *w) {
    amae_inject_init();
    amae_seen = w;
    if (amae_forced && !amae_digested) amae_digest_now(w);
}
