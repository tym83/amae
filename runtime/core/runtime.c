#include "../platform.h"
#include "../core.h"
#include "../lib/state.h"
#include "../lib/mem.h"
#include "../lib/num.h"
#include "../lib/fmt.h"
#include <stdarg.h>

static void *amae_calloc(size_t count, size_t size) {
    if (size && count > SIZE_MAX / size) return NULL;
    void *p = pf_alloc(count * size);
    if (p) amae_memset(p, 0, count * size);
    return p;
}
static int64_t amae_atoll(const char *s) { return amae_strtoll(s, NULL, 10); }

#define FADE AMAE_FADE
#define PASSION_FADE 50
#define PRESENT 3
#define DEFAULT_PATIENCE 10000000LL
#define DEEPEST 10000

/* ------------------------------------------------------------ memory */


static AMAE_INSTANCE_LOCAL Block *arena;
static AMAE_INSTANCE_LOCAL Value *doomed;
static AMAE_INSTANCE_LOCAL size_t ndoomed, capdoomed;
static AMAE_INSTANCE_LOCAL Obj **temps;
static AMAE_INSTANCE_LOCAL size_t ntemps, captemps;

void *oom(void *p) {
    if (!p) { amae_puts(2, "amae: out of memory\n"); pf_out_of_memory(); }
    return p;
}

/* Errors poison the world instead of unwinding the stack (ADR-5): t_fail
 * keeps the first error and returns, every entry point does nothing once the
 * world is poisoned, and the soul's attempt handles the error after its step
 * function returns. NEUTRAL is what a poisoned call gives back. */
#define POISONED(w) ((w) && (w)->poisoned)
static const Value NEUTRAL = {0};

void *scratch(size_t n) {
    n = (n + 15) & ~(size_t)15;
    if (!arena || arena->used + n > arena->size) {
        size_t size = n > 65536 ? n : 65536;
        Block *b = oom(pf_alloc(sizeof(Block) + size));
        b->next = arena; b->used = 0; b->size = size;
        arena = b;
    }
    void *p = arena->data + arena->used;
    arena->used += n;
    return p;
}


/* ------------------------------------------------------------- tables */




static uint64_t hash(const char *s, int64_t n) {
    uint64_t h = 1469598103934665603ULL;
    for (int64_t i = 0; i < n; i++) { h ^= (unsigned char)s[i]; h *= 1099511628211ULL; }
    return h;
}

static int table_get(const Table *t, const char *k, int64_t n) {
    if (!t->cap) return -1;
    for (size_t i = hash(k, n) & (t->cap - 1);; i = (i + 1) & (t->cap - 1)) {
        Entry *e = &t->e[i];
        if (!e->key) return -1;
        if (e->klen == n && amae_memcmp(e->key, k, (size_t)n) == 0) return e->val;
    }
}

static void table_put(Table *t, const char *k, int64_t n, int val) {
    if ((t->n + 1) * 2 > t->cap) {
        Table bigger = {0};
        bigger.cap = t->cap ? t->cap * 2 : 16;
        bigger.e = oom(amae_calloc(bigger.cap, sizeof(Entry)));
        for (size_t i = 0; i < t->cap; i++)
            if (t->e[i].key) {
                size_t j = hash(t->e[i].key, t->e[i].klen) & (bigger.cap - 1);
                while (bigger.e[j].key) j = (j + 1) & (bigger.cap - 1);
                bigger.e[j] = t->e[i];
                bigger.n++;
            }
        pf_free(t->e);
        *t = bigger;
    }
    for (size_t i = hash(k, n) & (t->cap - 1);; i = (i + 1) & (t->cap - 1)) {
        Entry *e = &t->e[i];
        if (!e->key) {
            e->key = oom(pf_alloc((size_t)n + 1));
            amae_memcpy(e->key, k, (size_t)n);
            e->key[n] = 0;
            e->klen = n; e->val = val; t->n++;
            return;
        }
        if (e->klen == n && amae_memcmp(e->key, k, (size_t)n) == 0) { e->val = val; return; }
    }
}



void list_push(List *l, Value v) {
    if (l->n == l->cap) {
        l->cap = l->cap ? l->cap * 2 : 4;
        l->v = oom(pf_realloc(l->v, l->cap * sizeof(Value)));
    }
    l->v[l->n++] = keep(v);
}

/* Lists and maps. A map keeps its keys, which are words, in the order they
 * were first written. */


static void free_value(Value v);

static void free_obj(Obj *o) {
    for (size_t i = 0; i < o->n; i++) {
        free_value(o->v[i]);
        if (o->keys) pf_free(o->keys[i]);
    }
    pf_free(o->v);
    pf_free(o->keys);
    pf_free(o->klen);
    for (size_t i = 0; i < o->index.cap; i++) pf_free(o->index.e[i].key);
    pf_free(o->index.e);
    pf_free(o);
}

static void free_value(Value v) {
    if (v.tag == T_BYTES && v.i) return;    /* a region's memory is granted, never the world's */
    if (v.tag == T_STR || v.tag == T_BYTES) pf_free((void *)v.s);
    else if ((v.tag == T_LIST || v.tag == T_MAP) && !v.o->temporary && --v.o->refs == 0) free_obj(v.o);
}

/* Values made during a step live until the step is over; anything kept
 * longer is copied to the heap, and the heap copy it replaces is freed only
 * when the step is over, so a value still in hand never disappears. */
static void step_over_all(void) {
    while (arena && arena->next) { Block *b = arena->next; arena->next = b->next; pf_free(b); }
    if (arena) arena->used = 0;
    for (size_t i = 0; i < ndoomed; i++) free_value(doomed[i]);
    ndoomed = 0;
    for (size_t i = 0; i < ntemps; i++) free_obj(temps[i]);
    ntemps = 0;
}

/* The round calls this after every soul's step; most steps leave nothing
 * behind, and then there is nothing to free. */
static inline void step_over(void) {
    if (!ndoomed && !ntemps && (!arena || (!arena->used && !arena->next))) return;
    step_over_all();
}

void drop(Value v) {
    if (v.tag != T_STR && v.tag != T_LIST && v.tag != T_MAP && v.tag != T_BYTES) return;
    if (v.tag == T_BYTES && v.i) return;
    if (ndoomed == capdoomed) {
        capdoomed = capdoomed ? capdoomed * 2 : 64;
        doomed = oom(pf_realloc(doomed, capdoomed * sizeof *doomed));
    }
    doomed[ndoomed++] = v;
}

static Obj *new_obj(int kind, int temporary) {
    Obj *o = oom(amae_calloc(1, sizeof(Obj)));
    o->kind = kind;
    o->temporary = temporary;
    o->refs = !temporary;
    if (temporary) {
        if (ntemps == captemps) {
            captemps = captemps ? captemps * 2 : 64;
            temps = oom(pf_realloc(temps, captemps * sizeof *temps));
        }
        temps[ntemps++] = o;
    }
    return o;
}

static void grow(Obj *o) {
    if (o->n < o->cap) return;
    o->cap = o->cap ? o->cap * 2 : 4;
    o->v = oom(pf_realloc(o->v, o->cap * sizeof(Value)));
    if (o->kind == T_MAP) {
        o->keys = oom(pf_realloc(o->keys, o->cap * sizeof(char *)));
        o->klen = oom(pf_realloc(o->klen, o->cap * sizeof(int64_t)));
    }
}

/* A list or a map of the heap with the items of `from`: its own array, keys
 * and index, and every item kept, so the lists and maps inside are shared. */
static Obj *copy_obj(const Obj *from) {
    Obj *o = new_obj(from->kind, 0);
    o->cap = from->n;
    o->n = from->n;
    if (o->n) {
        o->v = oom(pf_alloc(o->n * sizeof(Value)));
        if (from->kind == T_MAP) {
            o->keys = oom(pf_alloc(o->n * sizeof(char *)));
            o->klen = oom(pf_alloc(o->n * sizeof(int64_t)));
        }
    }
    for (size_t i = 0; i < o->n; i++) {
        o->v[i] = keep(from->v[i]);
        if (from->kind == T_MAP) {
            o->keys[i] = oom(pf_alloc((size_t)from->klen[i] + 1));
            amae_memcpy(o->keys[i], from->keys[i], (size_t)from->klen[i] + 1);
            o->klen[i] = from->klen[i];
            table_put(&o->index, o->keys[i], o->klen[i], (int)i);
        }
    }
    return o;
}

/* What whoever keeps a value holds: as far as the program can tell, a copy
 * all the way down. Strings and bytes are copied. A list or a map made
 * during the step is copied once to the heap; one already on the heap is
 * shared, one more reference to it, and nobody can change it while it is
 * shared: a deed that changes it gives the changer its own copy first
 * (unshare). A region is a view: whoever keeps it binds the same memory
 * (kernel.md 6.1). */
Value keep(Value v) {
    if (v.tag == T_BYTES && v.i) return v;
    if (v.tag == T_STR) {
        char *p = oom(pf_alloc((size_t)v.n + 1));
        amae_memcpy(p, v.s, (size_t)v.n);
        p[v.n] = 0;
        v.s = p;
        return v;
    }
    if (v.tag == T_BYTES) {
        char *p = oom(pf_alloc(v.n ? (size_t)v.n : 1));
        if (v.n) amae_memcpy(p, v.s, (size_t)v.n);
        v.s = p;
        return v;
    }
    if (v.tag == T_LIST || v.tag == T_MAP) {
        if (v.o->temporary) v.o = copy_obj(v.o);
        else v.o->refs++;
    }
    return v;
}

/* Before a deed changes the list or map in *box, which something keeps,
 * the box gets one of its own if anything else keeps the same one; the
 * others go on seeing it as it was. */
static void unshare(Value *box) {
    if ((box->tag != T_LIST && box->tag != T_MAP) || box->o->temporary || box->o->refs < 2) return;
    Obj *mine = copy_obj(box->o);
    box->o->refs--;
    box->o = mine;
}

Value t_int(int64_t i) { Value v = {0}; v.tag = T_INT; v.i = i; return v; }
Value t_dec(double d) { Value v = {0}; v.tag = T_DEC; v.d = d; return v; }
Value t_str(const char *s, int64_t n) { Value v = {0}; v.tag = T_STR; v.s = s; v.n = n; return v; }
Value t_cstr(const char *s) { return t_str(s, (int64_t)amae_strlen(s)); }

Value fresh(const char *s, int64_t n) {
    char *p = scratch((size_t)n + 1);
    amae_memcpy(p, s, (size_t)n);
    p[n] = 0;
    return t_str(p, n);
}

Value printf_value(const char *fmt, ...) {
    va_list ap; va_start(ap, fmt);
    int n = amae_vsnprintf(NULL, 0, fmt, ap); va_end(ap);
    char *p = scratch((size_t)n + 1);
    va_start(ap, fmt); amae_vsnprintf(p, (size_t)n + 1, fmt, ap); va_end(ap);
    return t_str(p, n);
}

/* Growing text, for show and json. */


void text_add(Text *t, const char *s, size_t n) {
    if (t->n + n + 1 > t->cap) {
        t->cap = (t->n + n + 1) * 2;
        t->p = oom(pf_realloc(t->p, t->cap));
    }
    amae_memcpy(t->p + t->n, s, n);
    t->n += n;
    t->p[t->n] = 0;
}

void text_c(Text *t, const char *s) { text_add(t, s, amae_strlen(s)); }

Value text_value(Text *t) {
    Value v = fresh(t->p ? t->p : "", (int64_t)t->n);
    pf_free(t->p);
    return v;
}

/* The shortest decimal that reads back as the same number, with a point. */
static void decimal_text(double d, char out[40]) { amae_decimal_text(d, out); }

static void json_text(Text *t, Value v, int quoted);

void json_string(Text *t, const char *s, int64_t n) {
    text_c(t, "\"");
    for (int64_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c == '"') text_c(t, "\\\"");
        else if (c == '\\') text_c(t, "\\\\");
        else if (c == '\n') text_c(t, "\\n");
        else if (c == '\r') text_c(t, "\\r");
        else if (c == '\t') text_c(t, "\\t");
        else if (c < 0x20) { char u[8]; amae_snprintf(u, sizeof u, "\\u%04x", c); text_c(t, u); }
        else text_add(t, (const char *)&c, 1);
    }
    text_c(t, "\"");
}

/* Strings inside lists and maps are shown quoted, as JSON writes them. */
static void json_text(Text *t, Value v, int quoted) {
    char buf[40];
    switch (v.tag) {
    case T_INT: amae_snprintf(buf, sizeof buf, "%lld", (long long)v.i); text_c(t, buf); break;
    case T_DEC: decimal_text(v.d, buf); text_c(t, buf); break;
    case T_STR:
        if (quoted) json_string(t, v.s, v.n); else text_add(t, v.s, (size_t)v.n);
        break;
    case T_BYTES:
        if (v.i) {      /* a region is shown by its name: copy takes its bytes */
            Value name = region_shown(v);
            if (quoted) json_string(t, name.s, name.n); else text_add(t, name.s, (size_t)name.n);
            break;
        }
        /* bytes are shown as hex, two digits a byte, lowest offset first */
        if (quoted) text_c(t, "\"");
        for (int64_t i = 0; i < v.n; i++) {
            static const char digits[] = "0123456789abcdef";
            char pair[2] = {digits[(unsigned char)v.s[i] >> 4], digits[(unsigned char)v.s[i] & 15]};
            text_add(t, pair, 2);
        }
        if (quoted) text_c(t, "\"");
        break;
    case T_LIST:
        text_c(t, "[");
        for (size_t i = 0; i < v.o->n; i++) { if (i) text_c(t, ", "); json_text(t, v.o->v[i], 1); }
        text_c(t, "]");
        break;
    case T_MAP:
        text_c(t, "{");
        for (size_t i = 0; i < v.o->n; i++) {
            if (i) text_c(t, ", ");
            json_string(t, v.o->keys[i], v.o->klen[i]);
            text_c(t, ": ");
            json_text(t, v.o->v[i], 1);
        }
        text_c(t, "}");
        break;
    }
}

/* A value as text, the way `say` shows it. */
Value show(Value v) {
    if (v.tag == T_STR) return v;
    if (v.tag == T_INT) return printf_value("%lld", (long long)v.i);
    Text t = {0};
    json_text(&t, v, 0);
    return text_value(&t);
}

const char *cs(Value v) {      /* show, terminated, for messages */
    if (v.tag == T_BYTES && v.i) return region_shown(v).s;
    if (v.tag == T_BYTES) return printf_value("bytes of length %lld", (long long)v.n).s;
    Value t = show(v);
    char *p = scratch((size_t)t.n + 1);
    amae_memcpy(p, t.s, (size_t)t.n);
    p[t.n] = 0;
    return p;
}

static int numeric(Value v) { return v.tag == T_INT || v.tag == T_DEC; }
static double as_double(Value v) { return v.tag == T_INT ? (double)v.i : v.d; }

int same(Value a, Value b) {
    if (numeric(a) && numeric(b)) {
        if (a.tag == T_INT && b.tag == T_INT) return a.i == b.i;
        return as_double(a) == as_double(b);
    }
    if (a.tag != b.tag) return 0;
    if (a.tag == T_BYTES && (a.i || b.i)) return a.i == b.i;   /* a region equals only itself */
    if (a.tag == T_STR || a.tag == T_BYTES) return a.n == b.n && amae_memcmp(a.s, b.s, (size_t)a.n) == 0;
    if (a.o->n != b.o->n) return 0;
    for (size_t i = 0; i < a.o->n; i++) {
        if (a.tag == T_MAP && (a.o->klen[i] != b.o->klen[i] ||
                               amae_memcmp(a.o->keys[i], b.o->keys[i], (size_t)a.o->klen[i])))
            return 0;
        if (!same(a.o->v[i], b.o->v[i])) return 0;
    }
    return 1;
}

/* Text is UTF-8; lengths and parts count characters, as people do. */
static int64_t chars(Value v) {
    int64_t n = 0;
    for (int64_t i = 0; i < v.n; i++) if (((unsigned char)v.s[i] & 0xC0) != 0x80) n++;
    return n;
}

static int64_t offset(Value v, int64_t k) {   /* byte offset of character k */
    int64_t seen = 0;
    for (int64_t i = 0; i < v.n; i++) {
        if (((unsigned char)v.s[i] & 0xC0) != 0x80) {
            if (seen == k) return i;
            seen++;
        }
    }
    return v.n;
}

/* -------------------------------------------------------------- souls */











/* A letter is on its way until the round it arrives in; it is kept until it
 * is read, even after its writer is gone. */


/* Where the world's lines come from: standard input, and every process the
 * program listens to. */






int t_pc(const Soul *s) { return s->pc; }

static void grieve(World *w, Soul *s);
static void soul_ends(World *w, Soul *s);
static void heard(Soul *s, Value v);
static int world_line(World *w, Value *line);

static const Unit *unit_of(World *w, Soul *s) { return &w->p->units[s->unit]; }

const Ins *current(World *w, Soul *s) {
    if (s->elsewhere) return NULL;
    const Unit *u = unit_of(w, s);
    return s->pc < u->nins ? &u->ins[s->pc] : NULL;
}

void t_fail(World *w, const char *fmt, ...) {
    if (POISONED(w) || !w) return;
    va_list ap; va_start(ap, fmt);
    int n = amae_vsnprintf(NULL, 0, fmt, ap); va_end(ap);
    pf_free(w->error);
    w->error = oom(pf_alloc((size_t)n + 1));
    va_start(ap, fmt); amae_vsnprintf(w->error, (size_t)n + 1, fmt, ap); va_end(ap);
    w->poisoned = 1;
}

static Slot *new_mem(const Unit *u) {
    return oom(amae_calloc(u->nslots ? (size_t)u->nslots : 1, sizeof(Slot)));
}

/* A soul of a unit, or with unit -1 a soul that lives elsewhere. */
Soul *new_soul(World *w, const char *name, int64_t n, int unit) {
    Soul *s = oom(amae_calloc(1, sizeof(Soul)));
    s->name = oom(pf_alloc((size_t)n + 1));
    amae_memcpy(s->name, name, (size_t)n);
    s->name[n] = 0;
    s->nlen = n;
    s->unit = unit;
    s->liveness = (unit >= 0 && w->p->units[unit].liveness)
        || (n == 5 && !amae_memcmp(name, "heart", 5))
        || (n == 9 && !amae_memcmp(name, "heartbeat", 9));
    s->partner = -1;
    s->style = unit >= 0 ? w->p->units[unit].style : 0;
    s->kind = unit >= 0 && w->p->units[unit].decl == D_KIND ? unit : -1;
    s->scar_due = INT64_MAX;
    s->echo_due = INT64_MAX;
    if (s->style & S_MANIA) w->mania = 1;
    s->mem = unit >= 0 ? new_mem(&w->p->units[unit]) : NULL;
    if (w->nsouls == w->capsouls) {
        w->capsouls = w->capsouls ? w->capsouls * 2 : 8;
        w->order = oom(pf_realloc(w->order, w->capsouls * sizeof(Soul *)));
    }
    s->id = (int)w->nsouls;
    w->order[w->nsouls++] = s;
    table_put(&w->names, s->name, n, s->id);
    return s;
}

Soul *find(World *w, Value name) {
    int id = table_get(&w->names, name.s, name.n);
    return id < 0 ? NULL : w->order[id];
}

Value name_of(Soul *s) { return t_str(s->name, s->nlen); }

/* ------------------------------------------------------ relationships */

/* Distance grows by one for every FADE steps without a word or a meeting;
 * intimacy, which needs attention, falls by one for every 2 * FADE such
 * steps, or every FADE while there is resentment. */
static void settle(Rel *r, Soul *owner) {
    if (!r->met || r->left || owner->step <= r->contact) return;
    int64_t apart = owner->step - r->contact;
    int64_t due = apart / FADE;
    if (due > r->apart_counted) { r->distance += due - r->apart_counted; r->apart_counted = due; }
    int64_t every = r->resentment ? FADE : 2 * FADE;
    int64_t lost = apart / every;
    if (lost > r->attention_counted) {
        int64_t floor_ = r->intimacy < r->love ? r->intimacy : r->love;
        r->intimacy -= lost - r->attention_counted;
        if (r->intimacy < floor_) r->intimacy = floor_;   /* love holds what attention cannot */
        r->attention_counted = lost;
    }
}

#define BUILDING (3 * FADE)

static int64_t stretch_love(Soul *o, Rel *r);

/* Love is built. Passion is only the spark: until it has once been full,
 * nothing is built. After that, every BUILDING steps the two spend in touch,
 * with no resentment between them, add to it, and the more love there is the
 * more each such stretch adds: it grows stronger with time. */
void in_touch(Rel *r, Soul *owner) {
    settle(r, owner);
    int64_t gap = owner->step - r->contact;
    if (!r->ended && r->met && r->kindled && gap < FADE && !r->resentment) {
        r->close += gap;
        while (r->close >= BUILDING) {
            r->close -= BUILDING;
            int64_t more = stretch_love(owner, r);
            if (more > AMAE_LOVE_MAX - r->love) more = AMAE_LOVE_MAX - r->love;
            r->love += more;
            if (more) love_grew(owner, r);
        }
    }
    if (gap >= FADE || r->resentment) {
        r->g_run = r->g_warmed = r->g_wounded = 0;
    }
    r->contact = owner->step;
    r->apart_counted = 0;
    r->attention_counted = 0;
}

static void cool_down(Rel *r, Soul *owner) {
    settle(r, owner);
    /* built love brings the fire back: passion is kept at a quarter of it, up
     * to full */
    int64_t warmth = r->love / 4 < 2 * PRESENT ? r->love / 4 : 2 * PRESENT;
    if (r->passion < warmth && !r->left) r->passion = warmth;
    if (r->hope) { r->last_meet = owner->step; r->faded = 0; return; }
    if (r->met && !r->left && owner->step > r->last_meet) {
        int64_t due = (owner->step - r->last_meet) / (owner->style & S_EROS ? PASSION_FADE / 2 : PASSION_FADE);
        if (due > r->faded) {
            r->passion -= due - r->faded;
            if (r->passion < 0) r->passion = 0;
            r->faded = due;
        }
    }
}

Rel *rel(World *w, Soul *a, Soul *b) {
    char key[16];
    amae_memcpy(key, &a->id, sizeof(int));
    amae_memcpy(key + sizeof(int), &b->id, sizeof(int));
    int i = table_get(&w->relindex, key, 2 * sizeof(int));
    if (i < 0) {
        if (w->nrels == w->caprels) {
            w->caprels = w->caprels ? w->caprels * 2 : 16;
            w->rels = oom(pf_realloc(w->rels, w->caprels * sizeof(Rel *)));
        }
        i = (int)w->nrels++;
        w->rels[i] = oom(amae_calloc(1, sizeof(Rel)));
        w->rels[i]->a = a->id;
        w->rels[i]->b = b->id;
        w->rels[i]->bkind = b->kind;
        w->rels[i]->bstyle = b->style;
        w->rels[i]->wound.eased_by = -1;
        table_put(&w->relindex, key, 2 * sizeof(int), i);
        if (a->nmine == a->capmine) {
            a->capmine = a->capmine ? a->capmine * 2 : 4;
            a->mine = oom(pf_realloc(a->mine, a->capmine * sizeof(Rel *)));
        }
        a->mine[a->nmine++] = w->rels[i];
    }
    Rel *r = w->rels[i];
    cool_down(r, a);
    return r;
}

/* The relationship, without cooling it down: for flags only. */
static Rel *rel_raw(World *w, Soul *a, Soul *b) {
    char key[16];
    amae_memcpy(key, &a->id, sizeof(int));
    amae_memcpy(key + sizeof(int), &b->id, sizeof(int));
    int i = table_get(&w->relindex, key, 2 * sizeof(int));
    return i < 0 ? NULL : w->rels[i];
}

Rel *rel_if(World *w, Soul *a, Soul *b) {
    Rel *r = rel_raw(w, a, b);
    if (r) cool_down(r, a);
    return r;
}

/* --------------------------------------------------------------- scars */

/* Scars of two orders (docs/design/scars.md). While a relationship lives,
 * the events in it leave small scars and what the soul heard from the other
 * stays word for word only as an echo of its own last FADE steps. When the
 * relationship ends, the small scars of both sides go, and each side keeps
 * one large scar from the other: bright as the bond times the pain of the
 * parting, fading the slower the brighter it is and with every growth of
 * love elsewhere, unless it is one of the few that never heal. */

static void sha256(const unsigned char *data, size_t len, char out[65]);

/* The echo of r lets go of everything heard FADE or more of its owner's steps
 * ago; returns the step its oldest remaining word fades at. */
static int64_t echo_fade(Rel *r, Soul *owner) {
    List *e = &r->heard;
    size_t gone = 0;
    while (gone < e->n && owner->step - r->heard_at[gone] >= FADE) drop(e->v[gone++]);
    if (gone) {
        amae_memmove(e->v, e->v + gone, (e->n - gone) * sizeof(Value));
        amae_memmove(r->heard_at, r->heard_at + gone, (e->n - gone) * sizeof(int64_t));
        e->n -= gone;
    }
    return e->n ? r->heard_at[0] + FADE : INT64_MAX;
}

/* The soul heard v from the other: the echo keeps it with the step. */
void echo_hear(Rel *r, Soul *owner, Value v) {
    if (r->ended) return;
    if (r->has_last_word) drop(r->last_word);
    r->last_word = keep(v);
    r->has_last_word = 1;
    echo_fade(r, owner);
    list_push(&r->heard, v);
    if (r->heard_atcap < r->heard.cap) {
        r->heard_atcap = r->heard.cap;
        r->heard_at = oom(pf_realloc(r->heard_at, r->heard_atcap * sizeof(int64_t)));
    }
    r->heard_at[r->heard.n - 1] = owner->step;
    if (owner->step + FADE < owner->echo_due) owner->echo_due = owner->step + FADE;
}

static void echo_clear(Rel *r) {
    for (size_t i = 0; i < r->heard.n; i++) drop(r->heard.v[i]);
    pf_free(r->heard.v);
    pf_free(r->heard_at);
    amae_memset(&r->heard, 0, sizeof r->heard);
    r->heard_at = NULL;
    r->heard_atcap = 0;
}

static void small_scars_clear(List *l) {
    for (size_t i = 0; i < l->n; i++) drop(l->v[i]);
    pf_free(l->v);
    amae_memset(l, 0, sizeof *l);
}

/* The other soul of a scar is like t: of the same kind, or, when it had no
 * kind, with the same ways of loving. */
static int alike(const Wound *k, int kind, int style) {
    return k->kind >= 0 ? kind == k->kind : style == k->style;
}

/* Whether the large scar of relationship k makes its owner guarded in the
 * living relationship r: it never heals, love has not eased it, and the
 * other soul of r is like the one who left. */
static int guarding(const Rel *k, const Rel *r) {
    return k != r && !r->ended && k->wound.unhealing && k->wound.eased_by < 0
        && alike(&k->wound, r->bkind, r->bstyle);
}

/* How many unhealing scars make `o` guarded toward the other soul of r
 * (scars.md 6): from souls like it, not eased, and not its own. */
static int guards(Soul *o, Rel *r) {
    if (r->ended || !o->nwounds) return 0;
    int n = 0;
    for (size_t i = 0; i < o->nwounds; i++) {
        Rel *k = o->wounds[i];
        if (guarding(k, r)) n++;
    }
    return n;
}

/* Trust toward the other soul of r stays at or below 10 - 2 per guarding
 * scar, raised by the warm stretches with it (6.1), never above 10. */
int64_t trust_cap(Soul *o, Rel *r) {
    int n = guards(o, r);
    if (!n) return INT64_MAX;
    int64_t cap = 10 - 2 * (int64_t)n + r->g_raise;
    return cap < 10 ? cap : 10;
}

static void trust_capped(Soul *o, Rel *r) {
    int64_t cap = trust_cap(o, r);
    if (r->trust > cap) r->trust = cap < 0 ? 0 : cap;
}

/* The scar's text at its stage: the last words only while it is detailed. */
static Value wound_text(World *w, Rel *r, int detailed) {
    Soul *b = w->order[r->b];
    Wound *k = &r->wound;
    if (detailed && k->has_words) {
        Value t = show(k->words);
        return k->left ? printf_value("left %s: %.*s", b->name, (int)t.n, t.s)
                       : printf_value("%s left: %.*s", b->name, (int)t.n, t.s);
    }
    return k->left ? printf_value("left %s", b->name) : printf_value("%s left", b->name);
}

static void wound_forget(Soul *o, size_t at) {
    Wound *k = &o->wounds[at]->wound;
    if (k->has_words) drop(k->words);
    k->has_words = 0;
    k->on = 0;
    o->wounds[at] = o->wounds[--o->nwounds];
}

/* Fading (4.2): a scar's brightness falls by 1 every FADE * B of the soul's
 * steps, and by `wear` more when its love elsewhere grew; its stage only
 * goes down, and at 0 it is healed and gone. Unhealing scars do not fade. */
static void scars_fade(Soul *o, int64_t wear) {
    int64_t due = INT64_MAX;
    for (size_t i = 0; i < o->nwounds;) {
        Wound *k = &o->wounds[i]->wound;
        if (k->unhealing) { i++; continue; }
        int fell = 0;
        while (k->b > 0 && o->step - k->fell >= FADE * k->b) { k->fell += FADE * k->b; k->b--; fell = 1; }
        if (wear && k->b > 0) { k->b = k->b > wear ? k->b - wear : 0; fell = 1; }
        if (fell && !k->feeling && !(k->b0 > 1 && 2 * k->b > k->b0)) {
            k->feeling = 1;
            if (k->has_words) drop(k->words);
            k->has_words = 0;
        }
        if (k->b <= 0) { wound_forget(o, i); continue; }
        if (k->fell + FADE * k->b < due) due = k->fell + FADE * k->b;
        i++;
    }
    o->scar_due = due;
}

/* The soul's step moved on: what it heard FADE or more of its steps ago
 * leaves the echoes, and its large scars fade. Both are looked at only when
 * something is due, so a soul with many relationships pays nothing on the
 * steps in between. */
static void scars_now(Soul *o) {
    if (o->step >= o->echo_due) {
        int64_t due = INT64_MAX;
        for (size_t i = 0; i < o->nmine; i++) {
            int64_t next = echo_fade(o->mine[i], o);
            if (next < due) due = next;
        }
        o->echo_due = due;
    }
    if (o->nwounds && o->step >= o->scar_due) scars_fade(o, 0);
}

/* The soul's built love with the other of r grew: its fading scars lose 1
 * more (4.2), and from 5, with a soul that never wounded it, the unhealing
 * scars from souls like that one stop making it guarded (6.1). */
void love_grew(Soul *o, Rel *r) {
    if (!o->nwounds) return;
    scars_fade(o, 1);
    if (r->love < 5 || r->ever_wounded || r->ended) return;
    for (size_t i = 0; i < o->nwounds; i++) {
        Rel *k = o->wounds[i];
        if (guarding(k, r))
            k->wound.eased_by = r->b;
    }
}

/* The other soul of `them` wounded its owner b (6.1, 3): the raised cap and
 * the run go back, and the scars eased through it guard again. */
void wounded_by(Soul *b, Rel *them) {
    them->ever_wounded = 1;
    them->g_raise = 0;
    them->g_run = 0;
    them->g_warmed = 0;
    them->g_wounded = 1;
    for (size_t i = 0; i < b->nwounds; i++)
        if (b->wounds[i]->wound.eased_by == them->b) b->wounds[i]->wound.eased_by = -1;
    for (size_t i = 0; i < b->nmine; i++) trust_capped(b, b->mine[i]);
}

/* A stretch of built love with the other of r ended (6.1, 1): two warm
 * stretches in a row without a wound raise the cap on trust by one. */
static void guarded_stretch(Soul *o, Rel *r) {
    if (r->g_warmed && !r->g_wounded) {
        if (++r->g_run == 2) {
            r->g_run = 0;
            if (trust_cap(o, r) < 10) r->g_raise++;
        }
    } else {
        r->g_run = 0;
    }
    r->g_warmed = 0;
    r->g_wounded = 0;
}

/* What a stretch adds to built love: 1 + love / 5, half of it toward a soul
 * this one is guarded against, and then at least 1 every second stretch. */
static int64_t stretch_love(Soul *o, Rel *r) {
    int64_t more = 1 + r->love / 5;
    if (!guards(o, r)) { r->g_warmed = r->g_wounded = 0; return more; }
    guarded_stretch(o, r);
    r->g_stretches++;
    more /= 2;
    if (!more && r->g_stretches % 2 == 0) more = 1;
    return more;
}

/* The large scar `o` keeps from b when their relationship ends (4, 5). */
static void wound_make(World *w, Soul *o, Soul *b, Rel *r, int left, int64_t b0) {
    if (o->elsewhere || b0 <= 0) return;
    Wound *k = &r->wound;
    amae_memset(k, 0, sizeof *k);
    k->on = 1;
    k->left = left;
    k->b0 = k->b = b0;
    k->fell = o->step;
    k->order = ++o->scars_made;
    k->eased_by = -1;
    k->kind = b->kind;
    k->style = b->style;
    if (r->has_last_word) { k->words = keep(r->last_word); k->has_words = 1; }
    /* decided once, by SHA-256 of "<soul>|<S>|<detailed text>" */
    Value detailed = wound_text(w, r, 1);
    Value said = printf_value("%s|%s|%.*s", o->name, b->name, (int)detailed.n, detailed.s);
    char hex[65];
    sha256((const unsigned char *)said.s, (size_t)said.n, hex);
    uint64_t h = 0;
    for (int i = 0; i < 8; i++) h = h << 4 | (uint64_t)(hex[i] <= '9' ? hex[i] - '0' : hex[i] - 'a' + 10);
    k->unhealing = (h % 1000) * (uint64_t)(b0 + 100) < 1000 * (uint64_t)(b0 + 10);
    if (!k->unhealing && !(b0 > 1 && 2 * k->b > b0)) { k->feeling = 1; if (k->has_words) drop(k->words); k->has_words = 0; }
    if (o->nwounds == o->capwounds) {
        o->capwounds = o->capwounds ? o->capwounds * 2 : 4;
        o->wounds = oom(pf_realloc(o->wounds, o->capwounds * sizeof(Rel *)));
    }
    o->wounds[o->nwounds++] = r;
    if (k->unhealing) {
        /* at most 3: a fourth pushes out the dimmest, the oldest among equals */
        int n = 0;
        Wound *dim = NULL;
        for (size_t i = 0; i < o->nwounds; i++) {
            Wound *x = &o->wounds[i]->wound;
            if (!x->unhealing) continue;
            n++;
            if (!dim || x->b0 < dim->b0 || (x->b0 == dim->b0 && x->order < dim->order)) dim = x;
        }
        if (n > 3) { dim->unhealing = 0; dim->fell = o->step; }
        for (size_t i = 0; i < o->nmine; i++) trust_capped(o, o->mine[i]);
    }
    scars_fade(o, 0);
}

/* The relationship of `leaver` and `left` ends: one left the other, or ended.
 * Brightness is counted once, from the values just before (4.1). */
void relationship_ends(World *w, Soul *leaver, Soul *left) {
    Rel *mine = rel(w, leaver, left), *them = rel(w, left, leaver);
    if (mine->ended && them->ended) return;
    int64_t bond_mine = mine->love + mine->intimacy + mine->passion + mine->commitment;
    int64_t bond_them = them->love + them->intimacy + them->passion + them->commitment;
    int64_t pain = 2 + (them->distance == 0 && !them->resentment) + (mine->commitment > 0);
    if (them->gift) pain *= 2;
    small_scars_clear(&mine->scars);
    small_scars_clear(&them->scars);
    echo_clear(mine);
    echo_clear(them);
    mine->ended = them->ended = 1;
    wound_make(w, leaver, left, mine, 1, bond_mine * (mine->gift ? 2 : 1));
    wound_make(w, left, leaver, them, 0, bond_them * pain);
    if (mine->has_last_word) drop(mine->last_word);
    if (them->has_last_word) drop(them->last_word);
    mine->has_last_word = them->has_last_word = 0;
}

/* A soul that ended hears nothing more: its echoes go. Its relationships
 * end only by leaving, or by the letters it left unread (scars.md 2, 4). */
static void echoes_end(Soul *s) {
    for (size_t i = 0; i < s->nmine; i++) echo_clear(s->mine[i]);
    s->echo_due = INT64_MAX;
}

/* The large scar from b, its fading brought up to now; NULL when the
 * relationship has not ended or the scar has healed. */
static Wound *wound_from(Soul *o, Rel *r) {
    if (!r->ended) return NULL;
    scars_now(o);
    return r->wound.on ? &r->wound : NULL;
}

static const char *bond_name(Rel *r) {
    static const char *names[8] = {
        "nothing yet", "empty love", "infatuation", "fatuous love",
        "liking", "companionate love", "romantic love", "consummate love"};
    int k = (r->intimacy >= PRESENT) * 4 + (r->passion >= PRESENT) * 2 + (r->commitment >= PRESENT);
    return names[k];
}

static int64_t *fear_of(Soul *s, int who) {
    for (size_t i = 0; i < s->nfears; i++) if (s->fears[i].who == who) return &s->fears[i].left;
    return NULL;
}

static void frighten(Soul *s, int who, int64_t steps) {
    int64_t *f = fear_of(s, who);
    if (f) { *f = steps; return; }
    if (s->nfears == s->capfears) {
        s->capfears = s->capfears ? s->capfears * 2 : 4;
        s->fears = oom(pf_realloc(s->fears, s->capfears * sizeof(Fear)));
    }
    s->fears[s->nfears].who = who;
    s->fears[s->nfears].left = steps;
    s->nfears++;
}

/* --------------------------------------------------------------- memory */

/* A decimal as a whole number the way x86-64 hosted always converted it:
 * toward zero, and to the smallest 64-bit integer when it does not fit or is
 * not a number. C leaves that case undefined and WebAssembly traps on it, so
 * every conversion of a decimal to an integer in the core goes through here. */
static int64_t whole_of(double d) {
    if (!(d >= -9223372036854775808.0 && d < 9223372036854775808.0)) return INT64_MIN;
    return (int64_t)d;
}

/* The same for an unsigned result, as x86-64 compilers lower it. */
static uint64_t unsigned_of(double d) {
    if (d < 9223372036854775808.0) return (uint64_t)whole_of(d);
    return (uint64_t)whole_of(d - 9223372036854775808.0) ^ UINT64_C(0x8000000000000000);
}

/* What a memory keeps after `periods` times fifty steps untouched: a number
 * loses its last digits, a decimal the last digits after its point first, a
 * word its last letters, a list its last items and a map its last keys. */
static Value fade(Value v, int64_t periods) {
    if (v.tag == T_BYTES) return v;     /* bytes never fade (kernel.md 6.6) */
    if (v.tag == T_INT) {
        if (periods >= 19) return t_int(0);
        int64_t lost = 1;
        for (int64_t k = 0; k < periods; k++) lost *= 10;
        int64_t a = v.i < 0 ? -v.i : v.i;
        return t_int((v.i < 0 ? -1 : 1) * (a / lost * lost));
    }
    if (v.tag == T_DEC) {
        char buf[40];
        decimal_text(v.d, buf);
        char *point = amae_strchr(buf, '.');
        if (!point || amae_strchr(buf, 'e')) return v;
        int64_t places = (int64_t)amae_strlen(point + 1);
        if (periods < places) {
            point[1 + places - periods] = 0;
            return t_dec(amae_strtod(buf, NULL));
        }
        double whole = v.d < 0 ? -(double)whole_of(-v.d) : (double)whole_of(v.d);
        int64_t rest = periods - places;
        double lost = 1;
        for (int64_t k = 0; k < rest && k < 300; k++) lost *= 10;
        return t_dec(whole < 0 ? -((double)whole_of(-whole / lost)) * lost
                               : ((double)whole_of(whole / lost)) * lost);
    }
    if (v.tag == T_LIST || v.tag == T_MAP) {
        Obj *o = new_obj(v.tag, 1);
        size_t n = v.o->n > (size_t)periods ? v.o->n - (size_t)periods : 0;
        for (size_t i = 0; i < n; i++) {
            if (v.tag == T_LIST) t_list_push(NULL, (Value){.tag = T_LIST, .o = o}, v.o->v[i]);
            else t_map_put(NULL, (Value){.tag = T_MAP, .o = o},
                           t_str(v.o->keys[i], v.o->klen[i]), v.o->v[i]);
        }
        Value faded = {0};
        faded.tag = v.tag;
        faded.o = o;
        return faded;
    }
    int64_t keepn = chars(v) - periods;
    if (keepn < 0) keepn = 0;
    return fresh(v.s, offset(v, keepn));
}

void store(Slot *slot, Value v, int64_t now) {
    if (slot->set) drop(slot->v);
    slot->v = keep(v);
    slot->touched = now;
    slot->set = 1;
}

Value t_var(World *w, Soul *s, int slot) {
    if (POISONED(w)) return NEUTRAL;
    Slot *m = &s->mem[slot];
    if (!m->set) { t_fail(w, "%s does not remember any %s", s->name, unit_of(w, s)->slots[slot]); return NEUTRAL; }
    int64_t periods = (s->step - m->touched) / FADE;
    /* A durable variable and bytes never fade (kernel.md 6.6). */
    const unsigned char *durable = unit_of(w, s)->durable;
    if (m->v.tag == T_BYTES || (durable && durable[slot])) periods = 0;
    if (periods) {
        Value faded = fade(m->v, periods);
        /* Remembering rewrites: what was lost is filled in from the end of what
         * the soul heard last, when it heard the same kind of thing. */
        if (s->heard_any && faded.tag == T_INT && s->last_heard.tag == T_INT && periods < 19) {
            int64_t lost = 1;
            for (int64_t k = 0; k < periods; k++) lost *= 10;
            int64_t tail = s->last_heard.i < 0 ? -(s->last_heard.i % lost) : s->last_heard.i % lost;
            faded.i += faded.i < 0 ? -tail : tail;
        } else if (s->heard_any && faded.tag == T_STR && m->v.tag == T_STR && s->last_heard.tag == T_STR) {
            int64_t missing = chars(m->v) - chars(faded);
            int64_t have = chars(s->last_heard);
            if (missing > have) missing = have;
            Value tail = t_str(s->last_heard.s + offset(s->last_heard, have - missing),
                               s->last_heard.n - offset(s->last_heard, have - missing));
            faded = t_bin(w, B_ADD, faded, tail);
            if (POISONED(w)) return NEUTRAL;
        }
        store(m, faded, s->step);
    } else {
        m->touched = s->step;
    }
    return m->v;
}

/* ---------------------------------------------------------- expressions */

int t_truthy(Value v) {
    switch (v.tag) {
    case T_INT: return v.i != 0;
    case T_DEC: return v.d != 0;
    case T_STR: return v.n != 0;
    case T_BYTES: return v.n != 0;
    default: return v.o->n != 0;
    }
}

Value t_neg(World *w, Value v) {
    if (POISONED(w)) return NEUTRAL;
    if (v.tag == T_DEC) return t_dec(-v.d);
    if (v.tag != T_INT) { t_fail(w, "only numbers can be negated"); return NEUTRAL; }
    if (v.i == INT64_MIN) { t_fail(w, "the number grew too large to hold"); return NEUTRAL; }
    return t_int(-v.i);
}

Value t_not(Value v) { return t_int(!t_truthy(v)); }
Value t_and(Value a, Value b) { return t_int(t_truthy(a) && t_truthy(b)); }
Value t_or(Value a, Value b) { return t_int(t_truthy(a) || t_truthy(b)); }

static int compare(Value a, Value b) {
    if (a.tag == T_INT && b.tag == T_INT) return (a.i > b.i) - (a.i < b.i);
    if (numeric(a)) { double x = as_double(a), y = as_double(b); return (x > y) - (x < y); }
    int64_t n = a.n < b.n ? a.n : b.n;
    int c = amae_memcmp(a.s, b.s, (size_t)n);
    if (c) return c < 0 ? -1 : 1;
    return (a.n > b.n) - (a.n < b.n);
}

static Value concat(Value a, Value b) {
    Obj *o = new_obj(T_LIST, 1);
    Value l = {0};
    l.tag = T_LIST;
    l.o = o;
    for (size_t i = 0; i < a.o->n; i++) t_list_push(NULL, l, a.o->v[i]);
    for (size_t i = 0; i < b.o->n; i++) t_list_push(NULL, l, b.o->v[i]);
    return l;
}

Value t_bin(World *w, int op, Value a, Value b) {
    if (POISONED(w)) return NEUTRAL;
    if (op == B_ADD && (a.tag == T_STR || b.tag == T_STR)) {
        Value x = show(a), y = show(b);
        char *p = scratch((size_t)(x.n + y.n) + 1);
        amae_memcpy(p, x.s, (size_t)x.n);
        amae_memcpy(p + x.n, y.s, (size_t)y.n);
        p[x.n + y.n] = 0;
        return t_str(p, x.n + y.n);
    }
    if (op == B_EQ) return t_int(same(a, b));
    if (op == B_NE) return t_int(!same(a, b));
    if (op == B_ADD && a.tag == T_LIST && b.tag == T_LIST) return concat(a, b);
    int both_numbers = numeric(a) && numeric(b);
    if (a.tag != b.tag && !both_numbers) {
        t_fail(w, "cannot compare or combine '%s' and '%s'", cs(a), cs(b));
        return NEUTRAL;
    }
    if (op >= B_LT) {
        if (a.tag == T_LIST || a.tag == T_MAP || a.tag == T_BYTES) {
            t_fail(w, "cannot compare or combine '%s' and '%s'", cs(a), cs(b));
            return NEUTRAL;
        }
        int c = compare(a, b);
        switch (op) {
        case B_LT: return t_int(c < 0);
        case B_GT: return t_int(c > 0);
        case B_LE: return t_int(c <= 0);
        default: return t_int(c >= 0);
        }
    }
    static const char *ops[] = {"+", "-", "*", "/", "%"};
    if (!both_numbers) { t_fail(w, "'%s' works only on numbers", ops[op]); return NEUTRAL; }
    if (a.tag == T_DEC || b.tag == T_DEC) {
        double x = as_double(a), y = as_double(b);
        switch (op) {
        case B_ADD: return t_dec(x + y);
        case B_SUB: return t_dec(x - y);
        case B_MUL: return t_dec(x * y);
        }
        if (y == 0) { t_fail(w, "a number cannot be divided by nothing"); return NEUTRAL; }
        if (op == B_DIV) return t_dec(x / y);
        double m = amae_fmod(x, y);
        if (m != 0 && ((m < 0) != (y < 0))) m += y;
        return t_dec(m);
    }
    int64_t r;
    switch (op) {
    case B_ADD:
        if (__builtin_add_overflow(a.i, b.i, &r)) { t_fail(w, "the number grew too large to hold"); return NEUTRAL; }
        return t_int(r);
    case B_SUB:
        if (__builtin_sub_overflow(a.i, b.i, &r)) { t_fail(w, "the number grew too large to hold"); return NEUTRAL; }
        return t_int(r);
    case B_MUL:
        if (__builtin_mul_overflow(a.i, b.i, &r)) { t_fail(w, "the number grew too large to hold"); return NEUTRAL; }
        return t_int(r);
    }
    if (b.i == 0) { t_fail(w, "a number cannot be divided by nothing"); return NEUTRAL; }
    if (a.i == INT64_MIN && b.i == -1) {
        if (op == B_DIV) { t_fail(w, "the number grew too large to hold"); return NEUTRAL; }
        return t_int(0);
    }
    int64_t q = a.i / b.i, m = a.i % b.i;
    if (m != 0 && ((m < 0) != (b.i < 0))) { q -= 1; m += b.i; }
    return t_int(op == B_DIV ? q : m);
}

Value t_me(World *w, Soul *s) { if (POISONED(w)) return NEUTRAL; return name_of(s); }
Value t_runs(World *w) { if (POISONED(w)) return NEUTRAL; return t_int(w->runs); }

/* The arguments the program was started with, after its name and without the
 * runtime's own flags, as a list of texts. */
Value t_arguments(World *w) {
    if (POISONED(w)) return NEUTRAL;
    Value list = t_list_new(w);
    for (int i = 0; i < w->nargs && !POISONED(w); i++)
        t_list_push(w, list, fresh(w->args[i], (int64_t)amae_strlen(w->args[i])));
    return list;
}

/* NULL, with the world poisoned, when there is no such soul to turn to. */
static Soul *resolve(World *w, Soul *s, Value who) {
    if (POISONED(w)) return NULL;
    if (who.tag != T_STR) { t_fail(w, "%s looks for a soul named %s, but names are words", s->name, cs(who)); return NULL; }
    Soul *b = find(w, who);
    if (!b) { t_fail(w, "%s looks for %s, but there is no such soul", s->name, cs(who)); return NULL; }
    if (b == s) { t_fail(w, "%s cannot do this with themself", s->name); return NULL; }
    return b;
}

static Value target(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return NEUTRAL;
    Value who = ins->target(w, s);
    if (POISONED(w)) return NEUTRAL;
    if (who.tag != T_STR) { t_fail(w, "%s looks for a soul named %s, but names are words", s->name, cs(who)); return NEUTRAL; }
    return who;
}

/* NULL, with the world poisoned, when the two have never met or one left. */
static Rel *known(World *w, Soul *s, Soul *b) {
    if (POISONED(w)) return NULL;
    Rel *r = rel(w, s, b);
    if (!r->met) { t_fail(w, "%s has never met %s", s->name, b->name); return NULL; }
    if (r->left) { t_fail(w, "%s left %s; there is nothing more to do", s->name, b->name); return NULL; }
    return r;
}

Value t_rel(World *w, Soul *s, int what, Value who) {
    if (POISONED(w)) return NEUTRAL;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return NEUTRAL;
    Rel *r = rel(w, s, b);
    switch (what) {
    case R_TRUST: return t_int(r->trust);
    case R_INTIMACY: return t_int(r->intimacy);
    case R_PASSION: return t_int(r->passion);
    default: return t_int(r->commitment);
    }
}

Value t_afraid(World *w, Soul *s, Value who) {
    if (POISONED(w)) return NEUTRAL;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return NEUTRAL;
    int64_t *f = fear_of(s, b->id);
    return t_int(f && *f > 0);
}

Value t_bond(World *w, Soul *s, Value who) {
    if (POISONED(w)) return NEUTRAL;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return NEUTRAL;
    return t_cstr(bond_name(rel(w, s, b)));
}

/* While the relationship lives, its small scars; after it ended, the large
 * scar while it has not healed (scars.md 7). */
static int64_t scars_count(Soul *s, Rel *r) {
    if (r->ended) return wound_from(s, r) ? 1 : 0;
    return (int64_t)r->scars.n;
}

Value t_scars(World *w, Soul *s, Value who) {
    if (POISONED(w)) return NEUTRAL;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return NEUTRAL;
    return t_int(scars_count(s, rel(w, s, b)));
}

Value t_scar(World *w, Soul *s, Value idx, Value who) {
    if (POISONED(w)) return NEUTRAL;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return NEUTRAL;
    Rel *r = rel(w, s, b);
    List *scars = &r->scars;
    if (idx.tag != T_INT || idx.i < 1 || idx.i > scars_count(s, r)) {
        t_fail(w, "%s has no scar number %s from %s", s->name, cs(idx), b->name);
        return NEUTRAL;
    }
    if (r->ended) return wound_text(w, r, !r->wound.feeling);
    return scars->v[idx.i - 1];
}

Value t_note_get(World *w, Soul *s, Value key) {
    if (POISONED(w)) return NEUTRAL;
    Value k = show(key);
    int i = table_get(&s->notes, k.s, k.n);
    if (i < 0) { t_fail(w, "%s never wrote down %s", s->name, cs(k)); return NEUTRAL; }
    return s->notev[i];
}

static int space(char c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\v' || c == '\f'; }

/* The n-th word (from 1); returns 0 if there is none. */
static int nth_word(Value text, int64_t n, int64_t *start, int64_t *len) {
    int64_t i = 0, k = 0;
    while (i < text.n) {
        while (i < text.n && space(text.s[i])) i++;
        if (i >= text.n) break;
        int64_t b = i;
        while (i < text.n && !space(text.s[i])) i++;
        if (++k == n) { *start = b; *len = i - b; return 1; }
    }
    return 0;
}

static int64_t count_words(Value text) {
    int64_t i = 0, k = 0;
    while (i < text.n) {
        while (i < text.n && space(text.s[i])) i++;
        if (i >= text.n) break;
        k++;
        while (i < text.n && !space(text.s[i])) i++;
    }
    return k;
}

void needs_word(World *w, const char *what, Value text) {
    if (POISONED(w)) return;
    if (text.tag != T_STR) { t_fail(w, "'%s' needs a word, not %s", what, cs(text)); return; }
}

Value t_word(World *w, Value idx, Value text) {
    if (POISONED(w)) return NEUTRAL;
    needs_word(w, "word", text);
    if (POISONED(w)) return NEUTRAL;
    int64_t b, n;
    if (idx.tag == T_INT && idx.i >= 1 && nth_word(text, idx.i, &b, &n)) return t_str(text.s + b, n);
    return t_str("", 0);
}

Value t_words(World *w, Value text) {
    if (POISONED(w)) return NEUTRAL;
    needs_word(w, "words", text);
    if (POISONED(w)) return NEUTRAL;
    return t_int(count_words(text));
}

static int key_at(Obj *o, Value key) {
    Value k = show(key);
    return table_get(&o->index, k.s, k.n);
}

Value t_place(World *w, Value x, Value text) {
    if (POISONED(w)) return NEUTRAL;
    if (text.tag == T_LIST) {
        for (size_t i = 0; i < text.o->n; i++) if (same(text.o->v[i], x)) return t_int((int64_t)i + 1);
        return t_int(0);
    }
    if (text.tag == T_MAP) return t_int(key_at(text.o, x) + 1);
    needs_word(w, "place", text);
    if (POISONED(w)) return NEUTRAL;
    Value want = show(x);
    int64_t b, n;
    for (int64_t k = 1; nth_word(text, k, &b, &n); k++)
        if (n == want.n && amae_memcmp(text.s + b, want.s, (size_t)n) == 0) return t_int(k);
    return t_int(0);
}

Value t_number(World *w, Value text) {
    if (POISONED(w)) return NEUTRAL;
    needs_word(w, "number", text);
    if (POISONED(w)) return NEUTRAL;
    int64_t i = 0, j = text.n;
    while (i < j && space(text.s[i])) i++;
    while (j > i && space(text.s[j - 1])) j--;
    int neg = 0;
    int64_t k = i;
    if (k < j && (text.s[k] == '+' || text.s[k] == '-')) { neg = text.s[k] == '-'; k++; }
    if (k >= j) { t_fail(w, "'%s' is not a number", cs(text)); return NEUTRAL; }
    int64_t dot = -1;
    for (int64_t q = k; q < j; q++) if (text.s[q] == '.' || text.s[q] == 'e' || text.s[q] == 'E') dot = q;
    if (dot >= 0) {
        char buf[128];
        int64_t len = j - i < 127 ? j - i : 127;
        amae_memcpy(buf, text.s + i, (size_t)len);
        buf[len] = 0;
        char *end;
        double d = amae_strtod(buf, &end);
        if (*end || !(text.s[k] >= '0' && text.s[k] <= '9')) { t_fail(w, "'%s' is not a number", cs(text)); return NEUTRAL; }
        return t_dec(d);
    }
    int64_t r = 0;
    int prev_digit = 0;
    for (; k < j; k++) {
        char c = text.s[k];
        if (c == '_' && prev_digit && k + 1 < j && text.s[k + 1] >= '0' && text.s[k + 1] <= '9') {
            prev_digit = 0;
            continue;
        }
        if (c < '0' || c > '9') { t_fail(w, "'%s' is not a number", cs(text)); return NEUTRAL; }
        if (__builtin_mul_overflow(r, 10, &r) || __builtin_add_overflow(r, c - '0', &r)) {
            t_fail(w, "the number grew too large to hold");
            return NEUTRAL;
        }
        prev_digit = 1;
    }
    return t_int(neg ? -r : r);
}

Value t_length(World *w, Value text) {
    if (POISONED(w)) return NEUTRAL;
    if (text.tag == T_LIST || text.tag == T_MAP) return t_int((int64_t)text.o->n);
    if (text.tag == T_BYTES) return t_int(text.n);
    if (text.tag != T_STR) { t_fail(w, "only words, lists, maps and bytes have a length"); return NEUTRAL; }
    return t_int(chars(text));
}

Value t_part(World *w, Value a, Value b, Value text) {
    if (POISONED(w)) return NEUTRAL;
    if (a.tag != T_INT || b.tag != T_INT || text.tag != T_STR) {
        t_fail(w, "part takes two numbers and a word");
        return NEUTRAL;
    }
    int64_t from = (a.i > 1 ? a.i : 1) - 1, to = b.i > 0 ? b.i : 0;
    int64_t len = chars(text);
    if (to > len) to = len;
    if (from >= to) return t_str("", 0);
    int64_t x = offset(text, from), y = offset(text, to);
    return t_str(text.s + x, y - x);
}

/* ------------------------------------------------------- lists and maps */

Value t_list_new(World *w) {
    if (POISONED(w)) return NEUTRAL;
    Value v = {0};
    v.tag = T_LIST;
    v.o = new_obj(T_LIST, 1);
    return v;
}

static void push_kept(Obj *o, Value kept) {
    grow(o);
    o->v[o->n++] = kept;
}

void t_list_push(World *w, Value list, Value v) {
    if (POISONED(w)) return;
    push_kept(list.o, keep(v));
}

Value t_map_new(World *w) {
    if (POISONED(w)) return NEUTRAL;
    Value v = {0};
    v.tag = T_MAP;
    v.o = new_obj(T_MAP, 1);
    return v;
}

static void put_kept(Obj *o, Value key, Value kept) {
    Value k = show(key);
    int i = table_get(&o->index, k.s, k.n);
    if (i >= 0) { drop(o->v[i]); o->v[i] = kept; return; }
    grow(o);
    o->keys[o->n] = oom(pf_alloc((size_t)k.n + 1));
    amae_memcpy(o->keys[o->n], k.s, (size_t)k.n);
    o->keys[o->n][k.n] = 0;
    o->klen[o->n] = k.n;
    o->v[o->n] = kept;
    table_put(&o->index, o->keys[o->n], k.n, (int)o->n);
    o->n++;
}

void t_map_put(World *w, Value map, Value key, Value v) {
    if (POISONED(w)) return;
    put_kept(map.o, key, keep(v));
}

/* NULL, with the world poisoned, when there is no such item. */
static Value *item(World *w, Value x, Value i) {
    if (POISONED(w)) return NULL;
    if (x.tag == T_LIST) {
        if (i.tag != T_INT || i.i < 1 || i.i > (int64_t)x.o->n) {
            t_fail(w, "there is no item %s in a list of %zu", cs(i), x.o->n);
            return NULL;
        }
        return &x.o->v[i.i - 1];
    }
    if (x.tag == T_MAP) {
        int k = key_at(x.o, i);
        if (k < 0) { t_fail(w, "there is nothing under %s", cs(i)); return NULL; }
        return &x.o->v[k];
    }
    t_fail(w, "only lists and maps have items, not %s", cs(x));
    return NULL;
}

Value t_index(World *w, Value x, Value i) {
    if (POISONED(w)) return NEUTRAL;
    if (x.tag == T_STR) {
        if (i.tag != T_INT || i.i < 1 || i.i > chars(x)) {
            t_fail(w, "there is no letter %s in a word of %lld", cs(i), (long long)chars(x));
            return NEUTRAL;
        }
        int64_t a = offset(x, i.i - 1), b = offset(x, i.i);
        return t_str(x.s + a, b - a);
    }
    Value *it = item(w, x, i);
    if (POISONED(w)) return NEUTRAL;
    return *it;
}

Value t_keys(World *w, Value m) {
    if (POISONED(w)) return NEUTRAL;
    if (m.tag != T_MAP) { t_fail(w, "only maps have keys, not %s", cs(m)); return NEUTRAL; }
    Value l = t_list_new(w);
    for (size_t i = 0; i < m.o->n; i++) t_list_push(w, l, t_str(m.o->keys[i], m.o->klen[i]));
    return l;
}

Value t_json(World *w, Value v) {
    if (POISONED(w)) return NEUTRAL;
    Text t = {0};
    json_text(&t, v, 1);
    return text_value(&t);
}



/* Poisons the world; the reader's callers return at once. */
static void not_json(Reader *r) {
    t_fail(r->w, "this is not json: %s", cs(r->text));
    return;
}

static void skip_space(Reader *r) { while (r->i < r->n && space(r->s[r->i])) r->i++; }

static Value read_json(Reader *r, int depth);

/* A string the reader gives up on is let go. */
static Value dropped(Text *t) { pf_free(t->p); return NEUTRAL; }

static Value read_json_string(Reader *r) {
    Text t = {0};
    r->i++;
    while (r->i < r->n && r->s[r->i] != '"') {
        char c = r->s[r->i++];
        if (c != '\\') { text_add(&t, &c, 1); continue; }
        if (r->i >= r->n) { not_json(r); return dropped(&t); }
        char e = r->s[r->i++];
        switch (e) {
        case 'n': text_c(&t, "\n"); break;
        case 't': text_c(&t, "\t"); break;
        case 'r': text_c(&t, "\r"); break;
        case 'b': text_c(&t, "\b"); break;
        case 'f': text_c(&t, "\f"); break;
        case 'u': {
            if (r->i + 4 > r->n) { not_json(r); return dropped(&t); }
            char hex[5] = {0};
            amae_memcpy(hex, r->s + r->i, 4);
            r->i += 4;
            unsigned cp = (unsigned)amae_strtoull(hex, NULL, 16);
            if (cp >= 0xD800 && cp < 0xDC00 && r->i + 6 <= r->n && r->s[r->i] == '\\' && r->s[r->i + 1] == 'u') {
                amae_memcpy(hex, r->s + r->i + 2, 4);
                unsigned lo = (unsigned)amae_strtoull(hex, NULL, 16);
                r->i += 6;
                cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
            }
            char u[4];
            int k = 0;
            if (cp < 0x80) u[k++] = (char)cp;
            else if (cp < 0x800) { u[k++] = (char)(0xC0 | cp >> 6); u[k++] = (char)(0x80 | (cp & 0x3F)); }
            else if (cp < 0x10000) {
                u[k++] = (char)(0xE0 | cp >> 12); u[k++] = (char)(0x80 | ((cp >> 6) & 0x3F));
                u[k++] = (char)(0x80 | (cp & 0x3F));
            } else {
                u[k++] = (char)(0xF0 | cp >> 18); u[k++] = (char)(0x80 | ((cp >> 12) & 0x3F));
                u[k++] = (char)(0x80 | ((cp >> 6) & 0x3F)); u[k++] = (char)(0x80 | (cp & 0x3F));
            }
            text_add(&t, u, (size_t)k);
            break;
        }
        default: text_add(&t, &e, 1);
        }
    }
    if (r->i >= r->n) { not_json(r); return dropped(&t); }
    r->i++;
    return text_value(&t);
}

static Value read_json(Reader *r, int depth) {
    if (POISONED(r->w)) return NEUTRAL;
    if (depth > 1000) { not_json(r); return NEUTRAL; }
    skip_space(r);
    if (r->i >= r->n) { not_json(r); return NEUTRAL; }
    char c = r->s[r->i];
    if (c == '{') {
        Value m = t_map_new(r->w);
        r->i++;
        skip_space(r);
        if (r->i < r->n && r->s[r->i] == '}') { r->i++; return m; }
        for (;;) {
            skip_space(r);
            if (r->i >= r->n || r->s[r->i] != '"') { not_json(r); return NEUTRAL; }
            Value k = read_json_string(r);
            if (POISONED(r->w)) return NEUTRAL;
            skip_space(r);
            if (r->i >= r->n || r->s[r->i] != ':') { not_json(r); return NEUTRAL; }
            r->i++;
            Value v = read_json(r, depth + 1);
            if (POISONED(r->w)) return NEUTRAL;
            t_map_put(r->w, m, k, v);
            skip_space(r);
            if (r->i < r->n && r->s[r->i] == ',') { r->i++; continue; }
            if (r->i < r->n && r->s[r->i] == '}') { r->i++; return m; }
            not_json(r);
            return NEUTRAL;
        }
    }
    if (c == '[') {
        Value l = t_list_new(r->w);
        r->i++;
        skip_space(r);
        if (r->i < r->n && r->s[r->i] == ']') { r->i++; return l; }
        for (;;) {
            Value v = read_json(r, depth + 1);
            if (POISONED(r->w)) return NEUTRAL;
            t_list_push(r->w, l, v);
            skip_space(r);
            if (r->i < r->n && r->s[r->i] == ',') { r->i++; continue; }
            if (r->i < r->n && r->s[r->i] == ']') { r->i++; return l; }
            not_json(r);
            return NEUTRAL;
        }
    }
    if (c == '"') return read_json_string(r);
    if (r->n - r->i >= 4 && amae_memcmp(r->s + r->i, "true", 4) == 0) { r->i += 4; return t_int(1); }
    if (r->n - r->i >= 5 && amae_memcmp(r->s + r->i, "false", 5) == 0) { r->i += 5; return t_int(0); }
    if (r->n - r->i >= 4 && amae_memcmp(r->s + r->i, "null", 4) == 0) { r->i += 4; return t_str("", 0); }
    int64_t b = r->i;
    int decimal = 0;
    if (r->i < r->n && (r->s[r->i] == '-' || r->s[r->i] == '+')) r->i++;
    while (r->i < r->n && amae_strchr("0123456789.eE+-", r->s[r->i])) {
        if (amae_strchr(".eE", r->s[r->i])) decimal = 1;
        r->i++;
    }
    if (r->i == b) { not_json(r); return NEUTRAL; }
    char buf[64];
    int64_t len = r->i - b < 63 ? r->i - b : 63;
    amae_memcpy(buf, r->s + b, (size_t)len);
    buf[len] = 0;
    char *end;
    if (!decimal) {
        amae_num_range = 0;
        long long v = amae_strtoll(buf, &end, 10);
        if (!*end && amae_num_range == 0) return t_int(v);
    }
    double d = amae_strtod(buf, &end);
    if (*end) { not_json(r); return NEUTRAL; }
    return t_dec(d);
}

Value t_meaning(World *w, Value text) {
    if (POISONED(w)) return NEUTRAL;
    needs_word(w, "meaning", text);
    if (POISONED(w)) return NEUTRAL;
    Reader r = {w, text.s, text.n, 0, text};
    Value v = read_json(&r, 0);
    if (POISONED(w)) return NEUTRAL;
    skip_space(&r);
    if (r.i != r.n) { not_json(&r); return NEUTRAL; }
    return v;
}

Value t_whole(World *w, Value v) {
    if (POISONED(w)) return NEUTRAL;
    if (v.tag == T_INT) return v;
    if (v.tag != T_DEC) { t_fail(w, "only numbers have a whole part, not %s", cs(v)); return NEUTRAL; }
    return t_int(whole_of(amae_floor(v.d)));
}

Value t_env(World *w, Value name) {
    if (POISONED(w)) return NEUTRAL;
    needs_word(w, "world", name);
    if (POISONED(w)) return NEUTRAL;
    char *n = (char *)cs(name);
    const char *v = pf_env(n);
    return v ? fresh(v, (int64_t)amae_strlen(v)) : t_str("", 0);
}

static double clock_now(void) {
    const char *fixed = pf_env("AMAE_CLOCK");     /* a world whose time is set, for tests */
    /* "monotonic": the clock the platform's events and timers run on, the
     * same one `wait` is woken by; any other value is a fixed time */
    if (fixed && !amae_strcmp(fixed, "monotonic")) return (double)pf_monotonic_ns() / 1e9;
    if (fixed && *fixed) return amae_strtod(fixed, NULL);
    return pf_wall_seconds();
}

Value t_now(World *w) { if (POISONED(w)) return NEUTRAL; return t_dec(amae_floor(clock_now() * 1000) / 1000); }

Value t_feeling(World *w, Soul *s, int what, Value who) {
    if (POISONED(w)) return NEUTRAL;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return NEUTRAL;
    Rel *r = rel(w, s, b);
    switch (what) {
    case F_DISTANCE: return t_int(r->distance);
    case F_RESENTMENT: return t_int(r->resentment);
    case F_HOPING: return t_int(r->hope);
    case F_JEALOUS: return t_int(r->jealous);
    case F_ASHAMED: return t_int(r->shame);
    case F_LONGING: return t_int(r->distance >= 2 && r->passion > 0);
    case F_CONSENT: return t_int(rel(w, b, s)->consent);
    case F_CROSSINGS: return t_int(r->crossings);
    case F_CHEMISTRY: return t_int(r->chemistry);
    case F_LOVE: return t_int(r->love);
    case F_PAIN: {
        Wound *k = wound_from(s, r);
        return t_int(k ? k->b : 0);
    }
    case F_PHASE:
        /* Helen Fisher's lust, attraction and attachment, and the love that
         * is built on them */
        if (!r->met) return t_cstr("strangers");
        if (r->love >= 10) return t_cstr("love");
        if (r->love >= PRESENT) return t_cstr("attachment");
        if (r->passion >= PRESENT && r->intimacy >= PRESENT) return t_cstr("attraction");
        if (r->passion >= PRESENT) return t_cstr("lust");
        return t_cstr("acquaintance");
    default: {
        int64_t n = 0;
        for (size_t i = 0; i < s->nletters; i++)
            if (!s->letters[i].read && s->letters[i].from == b->id && s->letters[i].arrives <= w->round) n++;
        return t_int(n);
    }
    }
}

Value t_lineage(World *w) { if (POISONED(w)) return NEUTRAL; return t_cstr(w->p->lineage ? w->p->lineage : ""); }
Value t_source(World *w) { if (POISONED(w)) return NEUTRAL; return t_cstr(w->p->source); }

Value t_hash(World *w, Value text) {
    if (POISONED(w)) return NEUTRAL;
    /* bytes are hashed as they are; a region by its name, as it is shown */
    Value t = text.tag == T_BYTES && !text.i ? text : show(text);
    char *out = scratch(65);
    sha256((const unsigned char *)t.s, (size_t)t.n, out);
    (void)w;
    return t_str(out, 64);
}

Value t_lines(World *w, Value text) {
    if (POISONED(w)) return NEUTRAL;
    needs_word(w, "lines", text);
    if (POISONED(w)) return NEUTRAL;
    Value l = t_list_new(w);
    int64_t start = 0;
    for (int64_t i = 0; i <= text.n; i++) {
        if (i == text.n || text.s[i] == '\n') {
            if (i == text.n && start == text.n) break;
            int64_t end = i;
            if (end > start && text.s[end - 1] == '\r') end--;
            t_list_push(w, l, t_str(text.s + start, end - start));
            start = i + 1;
        }
    }
    return l;
}

static AMAE_INSTANCE_LOCAL uint64_t fate_state;

Value t_fate(World *w, Value n) {
    if (POISONED(w)) return NEUTRAL;
    if (n.tag != T_INT || n.i < 1) { t_fail(w, "fate needs a number of choices, not %s", cs(n)); return NEUTRAL; }
    if (!fate_state) {
        const char *seed = pf_env("AMAE_FATE");
        fate_state = seed ? amae_strtoull(seed, NULL, 10) * 2654435761ULL + 1
                          : (unsigned_of(clock_now()) * 1000003ULL) ^ (pf_entropy() << 21) ^ 0x9E3779B97F4A7C15ULL;
    }
    fate_state ^= fate_state << 13;
    fate_state ^= fate_state >> 7;
    fate_state ^= fate_state << 17;
    return t_int((int64_t)(fate_state % (uint64_t)n.i));
}

/* ---------------------------------------------------------- instructions */

void advance(Soul *s) { s->pc++; }

int t_let(World *w, Soul *s, int slot, Value v) {
    if (POISONED(w)) return 0;
    store(&s->mem[slot], v, s->step);
    advance(s);
    return 1;
}

int t_say(World *w, Soul *s, Value v) {
    if (POISONED(w)) return 0;
    Value t = show(v);
    pf_write(1, t.s, (size_t)t.n);
    pf_write(1, "\n", 1);
    advance(s);
    return 1;
}

int t_cry(World *w, Soul *s, Value v) {
    if (POISONED(w)) return 0;
    Value t = show(v);
    pf_write(2, t.s, (size_t)t.n);
    pf_write(2, "\n", 1);
    advance(s);
    return 1;
}

int t_goodbye_with(World *w, Soul *s, Value code) {
    if (POISONED(w)) return 0;
    if (code.tag != T_INT || code.i < 0 || code.i > 255) {
        t_fail(w, "a program can only end with a number from 0 to 255, not %s", cs(code));
        return 0;
    }
    w->ending = (int)code.i;
    soul_ends(w, s);
    return 1;
}

int t_note(World *w, Soul *s, Value key, Value v) {
    if (POISONED(w)) return 0;
    Value k = show(key);
    int i = table_get(&s->notes, k.s, k.n);
    if (i < 0) {
        if (s->nnotes == s->capnotes) {
            s->capnotes = s->capnotes ? s->capnotes * 2 : 8;
            s->notev = oom(pf_realloc(s->notev, s->capnotes * sizeof(Value)));
        }
        i = (int)s->nnotes++;
        table_put(&s->notes, k.s, k.n, i);
    } else {
        drop(s->notev[i]);
    }
    s->notev[i] = keep(v);
    advance(s);
    return 1;
}

int t_jz(World *w, Soul *s, Value cond, int to) {
    if (POISONED(w)) return 0;
    if (t_truthy(cond)) advance(s); else s->pc = to;
    return 1;
}

int t_jmp(World *w, Soul *s, int to) { if (POISONED(w)) return 0; s->pc = to; return 1; }

/* return to m n: the numbered moment n of m, from the table the compiler
 * made (-1 where no moment has that number). */
int t_return_to(World *w, Soul *s, Value n, int count, const int *to, const char *family) {
    if (POISONED(w)) return 0;
    if (n.tag != T_INT || n.i < 0 || n.i >= count || to[n.i] < 0) {
        t_fail(w, "%s has no moment %s %s to return to", s->name, family, cs(n));
        return 0;
    }
    s->pc = to[n.i];
    return 1;
}

int t_first(World *w, Soul *s, int to) {
    if (POISONED(w)) return 0;
    if (w->runs) s->pc = to; else advance(s);
    return 1;
}

int t_wait(World *w, Soul *s) { if (POISONED(w)) return 0; advance(s); return 1; }
int t_goodbye(World *w, Soul *s) { if (POISONED(w)) return 0; soul_ends(w, s); return 1; }
int t_silence(World *w, Soul *s) { if (POISONED(w)) return 0; (void)s; return 0; }

int t_recall(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    for (int i = 0; i < ins->nvars; i++) {
        (void)t_var(w, s, ins->vars[i]);
        if (POISONED(w)) return 0;
    }
    advance(s);
    return 1;
}

int t_bring(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    if (ins->unit < 0) { t_fail(w, "there is no kind of soul called %s", ins->name); return 0; }
    Value name = ins->a(w, s);
    if (POISONED(w)) return 0;
    if (name.tag != T_STR || name.n == 0) { t_fail(w, "a soul needs a name, not %s", cs(name)); return 0; }
    if (find(w, name)) { t_fail(w, "there is already a soul called %s", cs(name)); return 0; }
    Soul *child = new_soul(w, name.s, name.n, ins->unit);
    child->arrived = w->round;
    if (w->away) away_born(w, child);
    advance(s);
    return 1;
}

int t_perform(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    if (ins->unit < 0) { t_fail(w, "%s knows no ritual called %s", s->name, ins->name); return 0; }
    const Unit *r = &w->p->units[ins->unit];
    if (ins->nargs != r->nparams) {
        t_fail(w, "the ritual %s takes %d things, not %d", ins->name, r->nparams, ins->nargs);
        return 0;
    }
    Value *values = scratch(sizeof(Value) * (size_t)(ins->nargs ? ins->nargs : 1));
    for (int i = 0; i < ins->nargs; i++) {
        values[i] = ins->args[i](w, s);
        if (POISONED(w)) return 0;
    }
    if (s->nframes > DEEPEST) { t_fail(w, "%s is lost in rituals inside rituals", s->name); return 0; }
    if (s->nframes == s->capframes) {
        s->capframes = s->capframes ? s->capframes * 2 : 8;
        s->frames = oom(pf_realloc(s->frames, s->capframes * sizeof(Frame)));
    }
    Frame *f = &s->frames[s->nframes++];
    f->unit = s->unit; f->pc = s->pc + 1; f->mem = s->mem; f->into = ins->var; f->began = s->step;
    s->unit = ins->unit;
    s->pc = 0;
    s->mem = new_mem(r);
    for (int i = 0; i < r->nparams; i++) store(&s->mem[r->params[i]], values[i], s->step);
    return 1;
}

static void finish_ritual(World *w, Soul *s, Value value) {
    Frame f = s->frames[--s->nframes];
    const Unit *u = unit_of(w, s);
    for (int i = 0; i < u->nslots; i++) if (s->mem[i].set) drop(s->mem[i].v);
    Value v = keep(value);      /* the value may live in the memory being let go */
    pf_free(s->mem);
    while (s->nhandlers && s->handlers[s->nhandlers - 1].depth > (int)s->nframes) s->nhandlers--;
    int64_t held = s->step - f.began;
    s->unit = f.unit;
    s->pc = f.pc;
    s->mem = f.mem;
    const Unit *back = unit_of(w, s);
    for (int i = 0; i < back->nslots; i++) if (s->mem[i].set) s->mem[i].touched += held;
    if (f.into >= 0) store(&s->mem[f.into], v, s->step);
    drop(v);
}

int t_giveback(World *w, Soul *s, Value v) {
    if (POISONED(w)) return 0;
    if (!s->nframes) { t_fail(w, "%s has nothing to give back outside a ritual", s->name); return 0; }
    finish_ritual(w, s, v);
    return 1;
}

static int wants_to_meet(World *w, Soul *b, Soul *a, int strangers) {
    const Ins *bi = current(w, b);
    if (!bi || bi->op != OP_MEET) return 0;
    if (bi->mode == TO_ANYONE) return strangers;
    Value who = target(w, b, bi);
    if (POISONED(w)) return 0;
    return same(who, name_of(a));
}

static int try_meet(World *w, Soul *a, Soul *b) {
    Rel *ra = rel(w, a, b), *rb = rel(w, b, a);
    if (ra->left || rb->left || ra->closed || rb->closed) return 0;
    if ((a->style & S_AVOIDANT && w->round - a->arrived < 2) || (b->style & S_AVOIDANT && w->round - b->arrived < 2)) {
        w->in_transit = 1;      /* an avoidant soul comes, but late */
        return 0;
    }
    int first_sight = !ra->met && a->arrived == b->arrived;
    /* Chemistry: what nobody can declare or work out from the code. It comes
     * from the souls and from the lives the program has already lived; the
     * first life has none. */
    int64_t chemistry = 0;
    if (!ra->met && !w->deterministic && w->runs > 0) {
        const char *x = a->name, *y = b->name;
        if (amae_strcmp(x, y) > 0) { const char *t = x; x = y; y = t; }
        uint64_t h = hash(x, (int64_t)amae_strlen(x)) * 31 + hash(y, (int64_t)amae_strlen(y)) + (uint64_t)w->runs * 2654435761ULL;
        chemistry = (int64_t)(h % 3) - 1;
    }
    Soul *pair[2][2] = {{a, b}, {b, a}};
    for (int k = 0; k < 2; k++) {
        const Ins *ins = current(w, pair[k][0]);
        if (ins->mode == TO_ANYONE) store(&pair[k][0]->mem[ins->var], name_of(pair[k][1]), pair[k][0]->step);
    }
    Rel *rs[2] = {ra, rb};
    for (int k = 0; k < 2; k++) {
        settle(rs[k], pair[k][0]);
        rs[k]->distance /= 2;
        rs[k]->met = 1;
        /* first sight kindles; later meetings feed passion only until it is
         * full: being in love does not grow without end */
        if (first_sight) rs[k]->passion += pair[k][0]->style & S_EROS ? 5 : 3;
        else if (rs[k]->passion < 2 * PRESENT) rs[k]->passion++;
        if (chemistry) { rs[k]->chemistry += chemistry; rs[k]->passion += chemistry; }
        if (rs[k]->passion < 0) rs[k]->passion = 0;
        if (rs[k]->passion >= PRESENT) rs[k]->kindled = 1;
        rs[k]->last_meet = pair[k][0]->step;
        rs[k]->faded = 0;
        in_touch(rs[k], pair[k][0]);
        advance(pair[k][0]);
    }
    return 1;
}

int t_meet(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    if (ins->mode == TO_ANYONE) {
        for (size_t i = 0; i < w->nsouls; i++) {
            Soul *b = w->order[i];
            if (b == s || b->done) continue;
            int wants = wants_to_meet(w, b, s, 0);
            if (POISONED(w)) return 0;
            if (wants && try_meet(w, s, b)) return 1;
        }
        return 0;
    }
    Value who = target(w, s, ins);
    if (POISONED(w)) return 0;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return 0;
    if (b->elsewhere) { away_face(w, s, b); if (POISONED(w)) return 0; }
    if (rel(w, s, b)->left) { t_fail(w, "%s left %s; there is nothing more to do", s->name, b->name); return 0; }
    int wants = wants_to_meet(w, b, s, 1);
    if (POISONED(w)) return 0;
    return wants && try_meet(w, s, b);
}

/* ---------------------------------------------------------------- world */

/* A sleeper that has looked at the clock and must sleep on sits out a few
 * rounds before it looks again: as many as the rounds since it last looked
 * say take a quarter of the time it has left, at most half a millisecond
 * and at most 256 rounds. A clock that has not moved since it last looked
 * gives no measure, and the sleeper looks again in the next round. */
static void nap_plan(World *w, Soul *s, double now) {
    int64_t rounds = w ? w->round - s->nap_round : 0;
    double spent = now - s->nap_time;
    s->nap = 0;
    s->nap_round = w ? w->round : 0;
    s->nap_time = now;
    if (rounds <= 0 || !(spent > 0)) return;
    double allow = (s->wake - now) / 4;
    if (allow > 0.0005) allow = 0.0005;
    double k = allow * (double)rounds / spent;
    s->nap = k >= 256 ? 256 : k >= 1 ? (int)k : 0;
}

int t_sleep(World *w, Soul *s, Value seconds) {
    if (POISONED(w)) return 0;
    if (!numeric(seconds)) { t_fail(w, "a soul can wait a number of seconds, not %s", cs(seconds)); return 0; }
    if (!s->sleeping) {
        s->sleeping = 1;
        s->wake = clock_now() + as_double(seconds);
        s->nap = 0;
        s->nap_round = w ? w->round : 0;
        s->nap_time = clock_now();
    }
    double now = clock_now();
    if (now < s->wake) { nap_plan(w, s, now); return 0; }
    s->sleeping = 0;
    s->nap = 0;
    advance(s);
    return 1;
}

int t_send(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    Value who = target(w, s, ins);
    if (POISONED(w)) return 0;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return 0;
    if (b->elsewhere) away_meet(w, s, b);
    Rel *r = known(w, s, b);
    if (POISONED(w)) return 0;
    if (b->elsewhere) {
        /* the value is taken once, when the letter is written */
        Value letter = s->ticket ? t_int(0) : ins->a(w, s);
        if (POISONED(w)) return 0;
        int go = away_deed(w, s, b, OP_SEND, letter);
        if (POISONED(w)) return 0;
        if (go != AWAY_GO) return 0;
        in_touch(r, s);
        advance(s);
        return 1;
    }
    Value v = ins->a(w, s);
    if (POISONED(w)) return 0;
    if (b->nletters == b->capletters) {
        b->capletters = b->capletters ? b->capletters * 2 : 8;
        b->letters = oom(pf_realloc(b->letters, b->capletters * sizeof(Letter)));
    }
    Letter *l = &b->letters[b->nletters++];
    l->from = s->id;
    l->arrives = w->round + r->distance;
    l->v = keep(v);
    l->read = 0;
    in_touch(r, s);
    /* the kernel's beat word waits for heart's letters (kernel.md 6.5) */
    if (s->liveness) pf_beat();
    advance(s);
    return 1;
}

int t_receive(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    Soul *from = NULL;
    if (ins->mode == TO_NAMED) {
        Value who = target(w, s, ins);
        if (POISONED(w)) return 0;
        from = resolve(w, s, who);
        if (POISONED(w)) return 0;
        if (from->elsewhere) away_meet(w, s, from);
        known(w, s, from);
        if (POISONED(w)) return 0;
    }
    for (size_t i = 0; i < s->nletters; i++) {
        Letter *l = &s->letters[i];
        if (l->read || (from && l->from != from->id)) continue;
        if (l->arrives > w->round) { w->in_transit = 1; continue; }
        Soul *writer = w->order[l->from];
        Rel *r = rel(w, s, writer);
        if (r->closed) continue;
        l->read = 1;
        if (writer->elsewhere) away_read(w, writer, l);
        store(&s->mem[ins->var], l->v, s->step);
        if (ins->var2 >= 0) store(&s->mem[ins->var2], name_of(writer), s->step);
        echo_hear(r, s, l->v);
        heard(s, l->v);
        in_touch(r, s);
        advance(s);
        if (w->away) away_compact(s);
        return 1;
    }
    if (w->away) {
        away_absent(w, s, from);
        if (POISONED(w)) return 0;
    }
    return 0;
}

/* Letters from souls that are gone cannot be stopped, only read. Whatever a
 * soul has not read of them, from a soul that ended or left it, does not
 * become scars of its own: the letters are heard into the echo, newest last,
 * and fold into the one large scar from that soul (scars.md 4). A writer
 * that ended without leaving ends the relationship this way, as if it had
 * left: the reader is the one who was left. */
void letters_fold(World *w, Soul *s, Soul *writer) {
    Rel *r = rel_raw(w, s, writer);
    int any = 0;
    for (size_t i = 0; i < s->nletters; i++) {
        Letter *l = &s->letters[i];
        if (l->read || l->from != writer->id) continue;
        l->read = 1;
        any = 1;
        if (writer->elsewhere) away_read(w, writer, l);
        if (r) echo_hear(r, s, l->v);
    }
    if (any && (!r || !r->ended)) relationship_ends(w, writer, s);
}

static void grieve(World *w, Soul *s) {
    for (size_t i = 0; i < s->nletters; i++) {
        Letter *l = &s->letters[i];
        if (l->read) continue;
        Soul *writer = w->order[l->from];
        if (writer->done) { letters_fold(w, s, writer); continue; }
        Rel *theirs = rel_raw(w, writer, s);
        if (theirs && theirs->left) letters_fold(w, s, writer);
    }
}

/* A soul ends: its unread letters fold, and nothing more is heard. */
static void soul_ends(World *w, Soul *s) {
    grieve(w, s);
    s->done = 1;
    echoes_end(s);
}

int t_apologize(World *w, Soul *s, const Ins *ins, Value scar) {
    if (POISONED(w)) return 0;
    Value who = target(w, s, ins);
    if (POISONED(w)) return 0;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return 0;
    if (b->elsewhere) away_meet(w, s, b);
    Rel *mine = known(w, s, b);
    if (POISONED(w)) return 0;
    if (b->elsewhere) {
        /* the scar is checked where it was written; a wrong one comes back as a letter */
        int go = away_deed(w, s, b, OP_APOLOGIZE, scar);
        if (POISONED(w)) return 0;
        if (go != AWAY_GO) return 0;
        mine->shame = 0;
        if (mine->love && mine->love < AMAE_LOVE_MAX) mine->love++;
        advance(s);
        return 1;
    }
    Rel *them = rel(w, b, s);
    Value wound = printf_value("wounded by %s", s->name);
    if (scar.tag != T_INT || scar.i < 1 || scar.i > (int64_t)them->scars.n || !same(them->scars.v[scar.i - 1], wound)) {
        t_fail(w, "%s's scar %s is not a wound %s gave", b->name, cs(scar), s->name);
        return 0;
    }
    them->resentment = 0;
    mine->shame = 0;
    if (them->trust < trust_cap(b, them)) them->trust++;
    if (them->love && them->love < AMAE_LOVE_MAX) { them->love++; love_grew(b, them); }    /* what love lives through, it is built of */
    if (mine->love && mine->love < AMAE_LOVE_MAX) { mine->love++; love_grew(s, mine); }
    list_push(&them->scars, printf_value("%s apologized for: wounded by %s", s->name, s->name));
    advance(s);
    return 1;
}

/* -------------------------------------------------- together, boundaries */

static void pull_up(World *w, Soul *s, int depth) {
    while ((int)s->nframes > depth) {
        Frame f = s->frames[--s->nframes];
        const Unit *u = unit_of(w, s);
        for (int i = 0; i < u->nslots; i++) if (s->mem[i].set) drop(s->mem[i].v);
        pf_free(s->mem);
        int64_t held = s->step - f.began;
        s->unit = f.unit;
        s->mem = f.mem;
        const Unit *back = unit_of(w, s);
        for (int i = 0; i < back->nslots; i++) if (s->mem[i].set) s->mem[i].touched += held;
    }
}

void begin_together(Soul *s, Soul *p, const Ins *ins) {
    s->partner = p->id;
    s->tg_unit = s->unit;
    s->tg_depth = (int)s->nframes;
    s->tg_start = s->pc + 1;
    s->tg_end = ins->until;
    s->tg_apart = ins->jump;
    s->tg_arrived = 0;
    s->pc++;
}

int t_together(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    Value who = target(w, s, ins);
    if (POISONED(w)) return 0;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return 0;
    if (b->elsewhere) away_meet(w, s, b);
    Rel *mine = known(w, s, b);
    if (POISONED(w)) return 0;
    if (b->elsewhere) return away_together(w, s, b, ins);
    Rel *theirs = rel(w, b, s);
    if (!mine->consent || !theirs->consent || theirs->left) return 0;
    const Ins *bi = current(w, b);
    if (!bi || bi->op != OP_TOGETHER || b->partner >= 0) return 0;
    Value wanted = target(w, b, bi);
    if (POISONED(w)) return 0;
    if (!same(wanted, name_of(s))) return 0;
    begin_together(s, b, ins);
    begin_together(b, s, bi);
    in_touch(mine, s);
    in_touch(theirs, b);
    return 1;
}

int t_together_end(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    Soul *p = w->order[s->partner];
    if (p->elsewhere) return away_together_end(w, s, ins);
    s->tg_arrived = 1;
    const Ins *pi = current(w, p);
    if (!p->tg_arrived || p->partner != s->id || !pi || pi->op != OP_TOGETHER_END) return 0;
    s->pc = ins->jump;
    p->pc = pi->jump;
    s->partner = p->partner = -1;
    return 1;
}

/* A soul together with another goes apart as soon as either withdraws its
 * consent, leaves, or is gone; both go to their `apart`, wherever they were,
 * and the rituals they were in are let go. */
static int still_together(World *w, Soul *s) {
    if (s->partner < 0) return 1;
    Soul *p = w->order[s->partner];
    Rel *mine = rel(w, s, p), *theirs = rel(w, p, s);
    int unit = s->unit, pc = s->pc;
    if (s->tg_depth < (int)s->nframes) { unit = s->frames[s->tg_depth].unit; pc = s->frames[s->tg_depth].pc - 1; }
    if (s->tg_depth > (int)s->nframes || unit != s->tg_unit || pc < s->tg_start || pc > s->tg_end) {
        s->partner = -1;        /* it left the block some other way */
        return 1;
    }
    if (p->elsewhere ? away_with(w, s, p)
                     : mine->consent && theirs->consent && !mine->left && !theirs->left && !p->done && p->partner == s->id)
        return 1;
    pull_up(w, s, s->tg_depth);
    s->pc = s->tg_apart;
    s->partner = -1;
    return 0;
}

int t_guard(World *w, Soul *s, Value key) {
    if (POISONED(w)) return 0;
    Value k = show(key);
    table_put(&s->guarded, k.s, k.n, 1);
    advance(s);
    return 1;
}

Value t_note_of(World *w, Soul *s, Value key, Value who) {
    if (POISONED(w)) return NEUTRAL;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return NEUTRAL;
    if (b->elsewhere) { away_face(w, s, b); if (POISONED(w)) return NEUTRAL; }
    Rel *mine = known(w, s, b);
    if (POISONED(w)) return NEUTRAL;
    Rel *theirs = rel(w, b, s);
    Value k = show(key);
    if (table_get(&b->guarded, k.s, k.n) >= 0) {
        if (!theirs->gift) {
            t_fail(w, "%s keeps %s behind a boundary %s may not cross", b->name, cs(k), s->name);
            return NEUTRAL;
        }
        mine->crossings++;
        theirs->crossings++;
    } else if (theirs->trust < 1) {
        t_fail(w, "%s does not trust %s with %s", b->name, s->name, cs(k));
        return NEUTRAL;
    }
    int i = table_get(&b->notes, k.s, k.n);
    if (i < 0) { t_fail(w, "%s never wrote down %s", b->name, cs(k)); return NEUTRAL; }
    return b->notev[i];
}

int t_endure(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    if (s->nhandlers == s->caphandlers) {
        s->caphandlers = s->caphandlers ? s->caphandlers * 2 : 4;
        s->handlers = oom(pf_realloc(s->handlers, s->caphandlers * sizeof(Handler)));
    }
    Handler *h = &s->handlers[s->nhandlers++];
    h->unit = s->unit;
    h->depth = (int)s->nframes;
    h->start = s->pc + 1;
    h->end = ins->until;
    h->to = ins->jump;
    h->slot = ins->var;
    advance(s);
    return 1;
}

int t_endured(World *w, Soul *s, int to) {
    if (POISONED(w)) return 0;
    if (s->nhandlers) {
        Handler *h = &s->handlers[s->nhandlers - 1];
        if (h->unit == s->unit && h->depth == (int)s->nframes) s->nhandlers--;
    }
    s->pc = to;
    return 1;
}

/* -------------------------------------------------- lists and maps, deeds */

/* NULL, with the world poisoned, when the path leads nowhere. */
/* Every list and map on the way, and the one at the end, is the variable's
 * own: one that something else keeps as well is copied first (unshare). */
static Value *place_in(World *w, Soul *s, int slot, int n, const Value *path) {
    (void)t_var(w, s, slot);
    if (POISONED(w)) return NULL;
    Value *v = &s->mem[slot].v;
    unshare(v);
    for (int i = 0; i < n; i++) {
        v = item(w, *v, path[i]);
        if (POISONED(w)) return NULL;
        unshare(v);
    }
    return v;
}

/* The value is kept before the way to the box is made the variable's own,
 * so a value that is the box itself, or holds it, is shared before the box
 * is copied, and a list never comes to hold itself. */
int t_set(World *w, Soul *s, int slot, int n, const Value *path, Value v) {
    if (POISONED(w)) return 0;
    Value kept = keep(v);
    Value *box = place_in(w, s, slot, n - 1, path);
    if (POISONED(w)) { drop(kept); return 0; }
    Value i = path[n - 1];
    if (box->tag == T_MAP) {
        put_kept(box->o, i, kept);
    } else if (box->tag == T_LIST) {
        if (i.tag != T_INT || i.i < 1 || i.i > (int64_t)box->o->n) {
            t_fail(w, "there is no item %s in a list of %zu", cs(i), box->o->n);
            return drop(kept), 0;
        }
        drop(box->o->v[i.i - 1]);
        box->o->v[i.i - 1] = kept;
    } else {
        t_fail(w, "only lists and maps have items, not %s", cs(*box));
        return drop(kept), 0;
    }
    advance(s);
    return 1;
}

int t_put(World *w, Soul *s, int slot, int n, const Value *path, Value v) {
    if (POISONED(w)) return 0;
    Value kept = keep(v);       /* before the box is made the variable's own, as in t_set */
    Value *box = place_in(w, s, slot, n, path);
    if (POISONED(w)) { drop(kept); return 0; }
    if (box->tag != T_LIST) { t_fail(w, "only a list can be put into, not %s", cs(*box)); return drop(kept), 0; }
    push_kept(box->o, kept);
    advance(s);
    return 1;
}

int t_remove(World *w, Soul *s, int slot, int n, const Value *path, Value key) {
    if (POISONED(w)) return 0;
    Value *box = place_in(w, s, slot, n, path);
    if (POISONED(w)) return 0;
    Obj *o;
    size_t at;
    if (box->tag == T_LIST) {
        o = box->o;
        if (key.tag != T_INT || key.i < 1 || key.i > (int64_t)o->n) {
            t_fail(w, "there is no item %s in a list of %zu", cs(key), o->n);
            return 0;
        }
        at = (size_t)key.i - 1;
    } else if (box->tag == T_MAP) {
        o = box->o;
        int k = key_at(o, key);
        if (k < 0) { t_fail(w, "there is nothing under %s", cs(key)); return 0; }
        at = (size_t)k;
    } else {
        t_fail(w, "only lists and maps have items, not %s", cs(*box));
        return 0;
    }
    drop(o->v[at]);
    amae_memmove(&o->v[at], &o->v[at + 1], (o->n - at - 1) * sizeof(Value));
    if (o->kind == T_MAP) {
        pf_free(o->keys[at]);
        amae_memmove(&o->keys[at], &o->keys[at + 1], (o->n - at - 1) * sizeof(char *));
        amae_memmove(&o->klen[at], &o->klen[at + 1], (o->n - at - 1) * sizeof(int64_t));
    }
    o->n--;
    if (o->kind == T_MAP) {
        for (size_t i = 0; i < o->index.cap; i++) pf_free(o->index.e[i].key);
        pf_free(o->index.e);
        amae_memset(&o->index, 0, sizeof o->index);
        for (size_t i = 0; i < o->n; i++) table_put(&o->index, o->keys[i], o->klen[i], (int)i);
    }
    advance(s);
    return 1;
}

/* ------------------------------------------- bytes and machine words */

/* Bytes are a buffer of a fixed length (docs/design/kernel.md 6.1). Loads
 * and stores are little-endian at offsets counted from 0; an offset outside
 * the buffer is an error that names the width, the offset and the length.
 * Machine operations treat a whole number as its 64-bit two's-complement
 * pattern and never fail on overflow; a pattern above 2^63 - 1 is the
 * negative whole number with the same bits. */

static const char *const width_names[] = {"", "byte", "u16", "u32", "u64", "s16", "s32"};
static const int width_sizes[] = {0, 1, 2, 4, 8, 2, 4};

Value t_bytes(World *w, Value n) {
    if (POISONED(w)) return NEUTRAL;
    if (n.tag != T_INT || n.i < 0) { t_fail(w, "bytes need a length that is a whole number from 0, not %s", cs(n)); return NEUTRAL; }
    if (n.i > INT32_MAX) { t_fail(w, "bytes of length %lld are more than a world can hold", (long long)n.i); return NEUTRAL; }
    Value v = {0};
    v.tag = T_BYTES;
    v.n = n.i;
    char *p = scratch(n.i ? (size_t)n.i : 1);
    amae_memset(p, 0, (size_t)n.i);
    v.s = p;
    return v;
}

/* Poisons the world, with an error that says where the access was, unless
 * `size` bytes at `at` lie inside `b`. A region checks its grant as well:
 * `access` says whether the deed writes (ACCESS_WRITE) and whether it moves
 * many bytes at once (ACCESS_BULK). */
static void within(World *w, const char *what, Value at, int64_t size, Value b, int access) {
    if (b.tag != T_BYTES) { t_fail(w, "%s works on bytes, not %s", what, cs(b)); return; }
    if (at.tag != T_INT) { t_fail(w, "%s needs an offset that is a whole number, not %s", what, cs(at)); return; }
    if (b.i) {
        region_within(w, what, at, size, b, access);
        if (POISONED(w)) return;
        return;
    }
    if (at.i < 0 || at.i > b.n || size > b.n - at.i) {
        t_fail(w, "%s at offset %lld does not fit in bytes of length %lld", what, (long long)at.i, (long long)b.n);
        return;
    }
}

static uint64_t le_read(const unsigned char *p, int size) {
    uint64_t x = 0;
    for (int k = size - 1; k >= 0; k--) x = x << 8 | p[k];
    return x;
}

static void le_write(unsigned char *p, int size, uint64_t x) {
    for (int k = 0; k < size; k++) { p[k] = (unsigned char)x; x >>= 8; }
}

Value t_load(World *w, int width, int acquire, Value at, Value b) {
    if (POISONED(w)) return NEUTRAL;
    int size = width_sizes[width];
    const char *what = acquire ? (width == W_U32 ? "acquire u32" : "acquire u64") : width_names[width];
    within(w, what, at, size, b, 0);
    if (POISONED(w)) return NEUTRAL;
    if (acquire && at.i % size) { t_fail(w, "%s at offset %lld is not aligned to %d bytes", what, (long long)at.i, size); return NEUTRAL; }
    const unsigned char *p = (const unsigned char *)b.s + at.i;
    uint64_t x;
    if (b.i && region_mmio(b)) {
        x = *(volatile const uint32_t *)p;  /* MMIO: one aligned 32-bit access */
    } else if (acquire && ((uintptr_t)p % (uintptr_t)size) == 0) {
        if (size == 4) x = __atomic_load_n((const uint32_t *)p, __ATOMIC_ACQUIRE);
        else x = __atomic_load_n((const uint64_t *)p, __ATOMIC_ACQUIRE);
    } else {
        x = le_read(p, size);
    }
    if (width == W_S16) return t_int((int16_t)(uint16_t)x);
    if (width == W_S32) return t_int((int32_t)(uint32_t)x);
    return t_int((int64_t)x);
}

/* Poisons the world unless v is a whole number. */
static void machine_word(World *w, Value v, const char *what) {
    if (v.tag != T_INT) { t_fail(w, "%s works on whole numbers, not %s", what, cs(v)); return; }
}

static int popcount64(uint64_t x) {
    int n = 0;
    while (x) { x &= x - 1; n++; }
    return n;
}

Value t_mach(World *w, int op, Value a, Value b) {
    if (POISONED(w)) return NEUTRAL;
    static const char *const names[] = {"+%", "-%", "*%", "band", "bor", "bxor", "shl", "shr", "sar", "rotl", "rotr",
                                        "udiv", "urem", "ult", "ule"};
    machine_word(w, a, names[op]);
    if (POISONED(w)) return NEUTRAL;
    machine_word(w, b, names[op]);
    if (POISONED(w)) return NEUTRAL;
    uint64_t x = (uint64_t)a.i, y = (uint64_t)b.i, r;
    unsigned n = (unsigned)(y & 63);
    switch (op) {
    case MW_ADD: r = x + y; break;
    case MW_SUB: r = x - y; break;
    case MW_MUL: r = x * y; break;
    case MW_AND: r = x & y; break;
    case MW_OR: r = x | y; break;
    case MW_XOR: r = x ^ y; break;
    case MW_SHL: r = x << n; break;
    case MW_SHR: r = x >> n; break;
    case MW_SAR: r = (uint64_t)(a.i >> n); break;
    case MW_ROTL: r = n ? x << n | x >> (64 - n) : x; break;
    case MW_ROTR: r = n ? x >> n | x << (64 - n) : x; break;
    case MW_ULT: return t_int(x < y);
    case MW_ULE: return t_int(x <= y);
    default:
        if (y == 0) { t_fail(w, "a machine word cannot be divided by nothing (%s)", names[op]); return NEUTRAL; }
        r = op == MW_UDIV ? x / y : x % y;
    }
    return t_int((int64_t)r);
}

Value t_mach1(World *w, int op, Value a) {
    if (POISONED(w)) return NEUTRAL;
    if (op == MW_BITS) {
        if (a.tag != T_DEC) { t_fail(w, "bits of works on decimals, not %s", cs(a)); return NEUTRAL; }
        uint64_t bits;
        amae_memcpy(&bits, &a.d, sizeof bits);
        return t_int((int64_t)bits);
    }
    static const char *const names[] = {"bnot", "clz of", "ctz of", "popcount of", "", "decimal of bits"};
    machine_word(w, a, names[op - MW_NOT]);
    if (POISONED(w)) return NEUTRAL;
    uint64_t x = (uint64_t)a.i;
    switch (op) {
    case MW_NOT: return t_int((int64_t)~x);
    case MW_CLZ: return t_int(x ? __builtin_clzll(x) : 64);
    case MW_CTZ: return t_int(x ? __builtin_ctzll(x) : 64);
    case MW_POPCOUNT: return t_int(popcount64(x));
    default: {
        double d;
        amae_memcpy(&d, &x, sizeof d);
        return t_dec(d);
    }
    }
}

Value t_low(World *w, int bits, int sign, Value x) {
    if (POISONED(w)) return NEUTRAL;
    machine_word(w, x, sign ? "signed" : "low");
    if (POISONED(w)) return NEUTRAL;
    uint64_t v = (uint64_t)x.i & (((uint64_t)1 << bits) - 1);
    if (sign && (v >> (bits - 1)) & 1) v |= ~(uint64_t)0 << bits;
    return t_int((int64_t)v);
}

/* The bytes a deed writes into, in the variable (or an item inside it). */
static Value *bytes_in(World *w, Soul *s, int slot, int n, const Value *path, const char *what) {
    Value *box = place_in(w, s, slot, n, path);
    if (POISONED(w)) return NULL;
    if (box->tag != T_BYTES) { t_fail(w, "%s writes into bytes, not %s", what, cs(*box)); return NULL; }
    return box;
}

int t_store(World *w, Soul *s, int width, int release, int slot, int n, const Value *path, Value x, Value at) {
    if (POISONED(w)) return 0;
    int size = width_sizes[width];
    const char *what = release ? (width == W_U32 ? "release u32" : "release u64") : width_names[width];
    machine_word(w, x, what);
    if (POISONED(w)) return 0;
    Value *box = bytes_in(w, s, slot, n, path, what);
    if (POISONED(w)) return 0;
    within(w, what, at, size, *box, ACCESS_WRITE);
    if (POISONED(w)) return 0;
    if (release && at.i % size) { t_fail(w, "%s at offset %lld is not aligned to %d bytes", what, (long long)at.i, size); return 0; }
    unsigned char *p = (unsigned char *)box->s + at.i;
    if (box->i && region_mmio(*box)) {
        *(volatile uint32_t *)p = (uint32_t)x.i;
    } else if (release && ((uintptr_t)p % (uintptr_t)size) == 0) {
        if (size == 4) __atomic_store_n((uint32_t *)p, (uint32_t)x.i, __ATOMIC_RELEASE);
        else __atomic_store_n((uint64_t *)p, (uint64_t)x.i, __ATOMIC_RELEASE);
    } else {
        le_write(p, size, (uint64_t)x.i);
    }
    if (release && box->i) region_released(w, *box, at.i);
    advance(s);
    return 1;
}

/* How much of a copy or fill of `count` bytes this step moves, and from
 * which offset: all of it, or on the kernel one piece, so that a pass
 * between two drains of the mailbox stays short (kernel.md 6.5). Backwards
 * when the target lies above an overlapping source. 1 when the deed is
 * done with this piece. */
static int bulk_piece(World *w, Soul *s, int64_t count, int backwards, int64_t *off, int64_t *len) {
    size_t piece = pf_bulk_piece();
    const Ins *ins = current(w, s);
    if (!piece || (uint64_t)count <= piece) { *off = 0; *len = count; return 1; }
    if (s->bulk_ins != ins) { s->bulk_ins = ins; s->bulk = 0; }
    int64_t left = count - s->bulk;
    *len = left < (int64_t)piece ? left : (int64_t)piece;
    *off = backwards ? left - *len : s->bulk;
    s->bulk += *len;
    if (s->bulk < count) return 0;
    s->bulk = 0;
    s->bulk_ins = NULL;
    return 1;
}

int t_copy(World *w, Soul *s, int slot, int n, const Value *path, Value count, Value from, Value at, Value to) {
    if (POISONED(w)) return 0;
    if (count.tag != T_INT || count.i < 0) { t_fail(w, "copy needs a count that is a whole number from 0, not %s", cs(count)); return 0; }
    within(w, "the source of copy", at, count.i, from, ACCESS_BULK);
    if (POISONED(w)) return 0;
    Value *box = bytes_in(w, s, slot, n, path, "copy");
    if (POISONED(w)) return 0;
    within(w, "the target of copy", to, count.i, *box, ACCESS_BULK | ACCESS_WRITE);
    if (POISONED(w)) return 0;
    char *dst = (char *)box->s + to.i;
    const char *src = from.s + at.i;
    int64_t off, len;
    int done = bulk_piece(w, s, count.i, dst > src && dst < src + count.i, &off, &len);
    amae_memmove(dst + off, src + off, (size_t)len);
    if (done) advance(s);
    return 1;
}

int t_fill(World *w, Soul *s, int slot, int n, const Value *path, Value at, Value x, Value count) {
    if (POISONED(w)) return 0;
    machine_word(w, x, "fill");
    if (POISONED(w)) return 0;
    if (count.tag != T_INT || count.i < 0) { t_fail(w, "fill needs a count that is a whole number from 0, not %s", cs(count)); return 0; }
    Value *box = bytes_in(w, s, slot, n, path, "fill");
    if (POISONED(w)) return 0;
    within(w, "fill", at, count.i, *box, ACCESS_BULK | ACCESS_WRITE);
    if (POISONED(w)) return 0;
    int64_t off, len;
    int done = bulk_piece(w, s, count.i, 0, &off, &len);
    amae_memset((char *)box->s + at.i + off, (int)(x.i & 255), (size_t)len);
    if (done) advance(s);
    return 1;
}

static void heard(Soul *s, Value v) {
    if (s->heard_any) drop(s->last_heard);
    s->last_heard = keep(v);
    s->heard_any = 1;
}

/* Whoever gave their heart to someone who confides in another is jealous. */
static void jealousy(World *w, Soul *snd, Soul *rcv, int only_mania) {
    for (size_t i = 0; i < w->nsouls; i++) {
        Soul *a = w->order[i];
        if (a == snd || a == rcv) continue;
        if (only_mania && !(a->style & S_MANIA)) continue;
        Rel *r = rel_if(w, a, snd);
        if (!r || !r->gift || r->left) continue;
        r->jealous = 1;
        r->passion += a->style & S_MANIA ? 2 : 1;
        if (r->intimacy > 0) r->intimacy--;
    }
}

static int try_transfer(World *w, Soul *snd, Soul *rcv) {
    const Ins *si = current(w, snd), *ri = current(w, rcv);
    if (!si || (si->op != OP_TELL && si->op != OP_CONFIDE)) return 0;
    Value to = target(w, snd, si);
    if (POISONED(w)) return 0;
    if (!same(to, name_of(rcv))) return 0;
    if (!ri || ri->op != OP_HEAR || ri->mode == TO_WORLD) return 0;
    if (ri->mode == TO_NAMED) {
        Value from = target(w, rcv, ri);
        if (POISONED(w)) return 0;
        if (!same(from, name_of(snd))) return 0;
    }
    Rel *rs = rel(w, snd, rcv), *rr = rel(w, rcv, snd);
    if (!rr->met || rr->closed || rr->left || rs->left) return 0;
    int64_t *f = fear_of(rcv, snd->id);
    if (f && *f > 0) return 0;
    if (rr->love < 6 && w->round - snd->arrived < rs->distance) { w->in_transit = 1; return 0; }  /* still on their way */
    if (rcv->style & S_AVOIDANT && w->round - rcv->arrived < 2) { w->in_transit = 1; return 0; }
    if (si->op == OP_CONFIDE && !rs->gift) {
        t_fail(w, "%s can confide only in someone they gave their heart to", snd->name);
        return 0;
    }
    Value value = si->a(w, snd);
    if (POISONED(w)) return 0;
    store(&rcv->mem[ri->var], value, rcv->step);
    if (ri->var2 >= 0) store(&rcv->mem[ri->var2], name_of(snd), rcv->step);
    echo_hear(rr, rcv, value);
    heard(rcv, value);
    in_touch(rs, snd);
    in_touch(rr, rcv);
    if (rr->pressure > 0 && !rr->resentment) { rs->intimacy++; rr->intimacy++; }
    rr->pressure = 0;
    if (si->tender) { if (!rr->resentment) rr->intimacy++; }
    else rs->pressure++;
    if (si->op == OP_CONFIDE) jealousy(w, snd, rcv, 0);
    else if (w->mania) jealousy(w, snd, rcv, 1);
    if (rs->pressure > rr->intimacy + 2 + rr->love) {
        frighten(rcv, snd->id, 3 + rs->pressure);
        if (rr->passion > 0) rr->passion--;
        rs->pressure = 0;
    }
    advance(snd);
    advance(rcv);
    return 1;
}

int t_tell(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    Value who = target(w, s, ins);
    if (POISONED(w)) return 0;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return 0;
    if (b->elsewhere) { away_face(w, s, b); if (POISONED(w)) return 0; }
    Rel *r = known(w, s, b);
    if (POISONED(w)) return 0;
    if (ins->op == OP_CONFIDE && !r->gift) {
        t_fail(w, "%s can confide only in someone they gave their heart to", s->name);
        return 0;
    }
    return try_transfer(w, s, b);
}

int t_hear(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    if (ins->mode == TO_WORLD) {
        Value line;
        int got = world_line(w, &line);
        if (got == 0) return 0;     /* the world is slow, not silent */
        store(&s->mem[ins->var], got > 0 ? line : t_int(0), s->step);
        advance(s);
        return 1;
    }
    if (ins->mode == TO_NAMED) {
        Value who = target(w, s, ins);
        if (POISONED(w)) return 0;
        Soul *b = resolve(w, s, who);
        if (POISONED(w)) return 0;
        if (b->elsewhere) { away_face(w, s, b); if (POISONED(w)) return 0; }
        known(w, s, b);
        if (POISONED(w)) return 0;
        return try_transfer(w, b, s);
    }
    for (size_t i = 0; i < w->nsouls; i++) {
        Soul *b = w->order[i];
        if (b == s) continue;
        int moved = try_transfer(w, b, s);
        if (POISONED(w)) return 0;
        if (moved) return 1;
    }
    return 0;
}

int t_feel(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    Value who = target(w, s, ins);
    if (POISONED(w)) return 0;
    Soul *b = resolve(w, s, who);
    if (POISONED(w)) return 0;
    if (b->elsewhere && ins->op == OP_GIVE) { away_face(w, s, b); if (POISONED(w)) return 0; }
    if (b->elsewhere) away_meet(w, s, b);
    Rel *mine = known(w, s, b);
    if (POISONED(w)) return 0;
    if (b->elsewhere && ins->op != OP_TAKE_BACK && ins->op != OP_ADMIT) {
        /* the other half happens where vera lives, when the message has left */
        int go = away_deed(w, s, b, ins->op, t_int(0));
        if (POISONED(w)) return 0;
        if (go != AWAY_GO) return 0;
    }
    switch (ins->op) {
    case OP_WARM: {
        int gives = s->style & S_STORGE ? ++s->warmth_owed % 2 == 0 : 1;
        /* guarded toward b: trust only every second time, and capped (scars.md 6) */
        if (gives && guards(s, mine) && ++mine->g_warms % 2 == 1) gives = 0;
        if (gives && mine->trust < trust_cap(s, mine)) mine->trust++;
        Rel *them = rel_raw(w, b, s);
        if (them) them->g_warmed = 1;
        break;
    }
    case OP_COOL: if (mine->trust > 0 && !(s->style & S_STORGE)) mine->trust--; break;
    case OP_PROMISE: if (!(s->style & S_LUDUS)) mine->commitment++; break;
    case OP_GIVE:
        if (s->style & S_PRAGMA && mine->trust < 3) {
            t_fail(w, "%s gives its heart only where it trusts, and trusts %s only %lld", s->name, b->name,
                   (long long)mine->trust);
            return 0;
        }
        /* a heart is given to one at a time: whoever had it loses it, and both know */
        for (size_t i = 0; i < w->nsouls; i++) {
            Soul *c = w->order[i];
            if (c == b || c == s) continue;
            Rel *before = rel_if(w, s, c);
            if (!before || !before->gift) continue;
            before->gift = 0;
            if (before->ended) continue;
            list_push(&before->scars, printf_value("gave my heart to %s", b->name));
            list_push(&rel(w, c, s)->scars, printf_value("%s gave their heart to %s", s->name, b->name));
        }
        mine->gift = 1;
        break;
    case OP_FORGIVE: mine->closed = 0; break;
    case OP_TAKE_BACK: mine->gift = 0; break;
    case OP_CONSENT: mine->consent = 1; break;
    case OP_WITHDRAW: mine->consent = 0; break;
    case OP_HOPE: mine->hope = 1; break;
    case OP_ADMIT: mine->resentment = 0; break;
    case OP_THANK: {
        mine->commitment++;
        Rel *them = rel(w, b, s);
        if (them->met && !them->resentment) them->intimacy++;
        break;
    }
    case OP_WOUND: {
        Rel *them = rel(w, b, s);
        them->trust = b->style & S_STORGE ? them->trust / 2 : 0;
        them->intimacy /= 2;
        if (!them->ended) list_push(&them->scars, printf_value("wounded by %s", s->name));
        if (!them->gift && !(b->style & S_AGAPE) && them->love < 3) them->closed = 1;
        them->resentment = !(b->style & S_AGAPE) && them->love < 6;
        if (them->gift) mine->shame = 1;
        wounded_by(b, them);
        break;
    }
    case OP_LEAVE: {
        Rel *them = rel(w, b, s);
        relationship_ends(w, s, b);
        mine->left = 1;
        mine->commitment = 0;
        them->abandoned = 1;
        break;
    }
    }
    advance(s);
    return 1;
}

/* ----------------------------------------------------------------- life */

static int step_soul(World *w, Soul *s) {
    if (!current(w, s)) {
        if (s->nframes) { finish_ritual(w, s, t_int(0)); return 1; }
        soul_ends(w, s);
        return 1;
    }
    if (!still_together(w, s)) return 1;
    return unit_of(w, s)->step(w, s);
}

/* Places that discard an error save the poison, clear it, and put it back. */
typedef struct { int poisoned; char *error; } Poison;
static Poison hold_poison(World *w) {
    Poison p = {w->poisoned, w->error};
    w->poisoned = 0;
    w->error = NULL;
    return p;
}
static void restore_poison(World *w, Poison p) {
    pf_free(w->error);
    w->poisoned = p.poisoned;
    w->error = p.error;
}

static void lament(World *w) {
    amae_puts(2, "the end.\n");
    for (size_t i = 0; i < w->nsouls; i++) {
        Soul *s = w->order[i];
        if (s->done || s->elsewhere) continue;
        const Ins *ins = current(w, s);
        Value who = {0};
        int has = 0;
        if (ins && ins->op == OP_TOGETHER_END && s->partner >= 0) {
            amae_printf(2, "%s is still waiting for %s to finish what they do together\n",
                    s->name, w->order[s->partner]->name);
            continue;
        }
        if (ins && (ins->op == OP_MEET || ins->op == OP_TELL || ins->op == OP_CONFIDE || ins->op == OP_HEAR
                    || ins->op == OP_TOGETHER || ins->op == OP_RECEIVE)
            && ins->mode == TO_NAMED) {
            /* An error here is discarded: save the poison, look, restore it. */
            Poison saved = hold_poison(w);
            who = target(w, s, ins);
            if (POISONED(w)) who = t_cstr("someone they no longer remember");
            has = 1;
            restore_poison(w, saved);
        }
        if (!has) { amae_printf(2, "%s is still waiting for anyone at all\n", s->name); continue; }
        Soul *b = find(w, who);
        if (!b) { amae_printf(2, "%s is still waiting for %s\n", s->name, cs(who)); continue; }
        if (rel(w, b, s)->left) amae_printf(2, "%s is still waiting for %s, who left\n", s->name, b->name);
        else if (b->done) amae_printf(2, "%s is still waiting for %s, who is gone\n", s->name, b->name);
        else if (rel(w, s, b)->hope) amae_printf(2, "%s is still waiting for %s, and still hopes\n", s->name, b->name);
        else amae_printf(2, "%s is still waiting for %s\n", s->name, b->name);
    }
}

static void feelings(World *w) {
    for (size_t i = 0; i < w->nrels; i++) {
        Rel *r = w->rels[i];
        if (!r->met || w->order[r->a]->elsewhere) continue;   /* their side is told where they live */
        Soul *a = w->order[r->a], *b = w->order[r->b];
        cool_down(r, a);
        amae_printf(2, "%s -> %s: %s; trust %lld, intimacy %lld, passion %lld, commitment %lld, scars %lld",
                a->name, b->name, bond_name(r), (long long)r->trust, (long long)r->intimacy,
                (long long)r->passion, (long long)r->commitment, (long long)scars_count(a, r));
        const char *sep = ", ";
        if (r->gift) { amae_printf(2, "%sheart given", sep); }
        if (r->closed) { amae_printf(2, "%sclosed", sep); }
        if (r->left) { amae_printf(2, "%sleft", sep); }
        if (r->abandoned) { amae_printf(2, "%sabandoned", sep); }
        Wound *k = wound_from(a, r);
        if (r->ended) { amae_printf(2, "%spain %lld", sep, (long long)(k ? k->b : 0)); }
        for (size_t j = 0; j < a->nwounds; j++) {
            Rel *g = a->wounds[j];
            if (guarding(g, r))
                amae_printf(2, "%sguarded by %s", sep, w->order[g->b]->name);
        }
        pf_write(2, "\n", 1);
        if (k && k->unhealing) {
            amae_printf(2, "%s carries %s: pain %lld, unhealing", a->name, b->name, (long long)k->b0);
            if (k->eased_by >= 0) amae_printf(2, ", eased by %s", w->order[k->eased_by]->name);
            pf_write(2, "\n", 1);
        }
    }
}

/* A soul that is inside `endure` when something goes wrong goes on where its
 * enduring says, with the pain in hand; the rituals it was in are let go. */
static int endure_pain(World *w, Soul *s) {
    while (s->nhandlers) {
        Handler h = s->handlers[--s->nhandlers];
        if (h.depth > (int)s->nframes) continue;
        int unit = s->unit, pc = s->pc;
        if (h.depth < (int)s->nframes) { unit = s->frames[h.depth].unit; pc = s->frames[h.depth].pc - 1; }
        if (unit != h.unit || pc < h.start || pc >= h.end) continue;
        while ((int)s->nframes > h.depth) {
            Frame f = s->frames[--s->nframes];
            const Unit *u = unit_of(w, s);
            for (int i = 0; i < u->nslots; i++) if (s->mem[i].set) drop(s->mem[i].v);
            pf_free(s->mem);
            int64_t held = s->step - f.began;
            s->unit = f.unit;
            s->mem = f.mem;
            const Unit *back = unit_of(w, s);
            for (int i = 0; i < back->nslots; i++) if (s->mem[i].set) s->mem[i].touched += held;
        }
        s->pc = h.to;
        store(&s->mem[h.slot], t_cstr(w->error), s->step);
        return 1;
    }
    return 0;
}

/* One step of one soul: 1 if it did something, 0 if it waits, -1 if it made
 * a mistake nobody endures (the error is then in w->error). The attempt owns
 * the poison: it clears it once endure has the pain or the error is told. */
static int attempt(World *w, Soul *s) {
    const Ins *now = current(w, s);
    pf_step(s->name, now ? now->line : 0, now ? unit_of(w, s)->file : 0);
    /* step_soul, with the instruction already in hand */
    int r = !now ? step_soul(w, s) : !still_together(w, s) ? 1 : unit_of(w, s)->step(w, s);
    if (POISONED(w)) {
        w->poisoned = 0;
        if (endure_pain(w, s)) return 1;
        const Ins *ins = current(w, s);
        char *inner = w->error;
        size_t n = amae_strlen(inner) + amae_strlen(s->name) + 64;
        w->error = oom(pf_alloc(n));
        const char *file = unit_of(w, s)->file;
        n += file ? amae_strlen(file) : 0;
        w->error = oom(pf_realloc(w->error, n));
        if (ins && file) amae_snprintf(w->error, n, "line %d of %s, %s: %s", ins->line, file, s->name, inner);
        else if (ins) amae_snprintf(w->error, n, "line %d, %s: %s", ins->line, s->name, inner);
        else amae_snprintf(w->error, n, "%s: %s", s->name, inner);
        pf_free(inner);
        return -1;
    }
    return r;
}

/* Is anyone waiting for the world or for time? Then nobody is stuck: the
 * world is only slow. Returns how long to wait, or -2 if no one waits. */
static double waiting_for_world(World *w, Soul **alive, size_t n) {
    double soonest = -1;
    int world = 0, sleepers = 0;
    for (size_t k = 0; k < n; k++) {
        const Ins *ins = current(w, alive[k]);
        if (!ins) continue;
        if (ins->op == OP_HEAR && ins->mode == TO_WORLD) world = 1;
        if (ins->op == OP_SLEEP && alive[k]->sleeping) {
            double left = alive[k]->wake - clock_now();
            if (left < 0) left = 0;
            if (!sleepers || left < soonest) soonest = left;
            sleepers = 1;
        }
    }
    w->hearing = world;
    if (world) {
        int open = 0;
        for (size_t i = 0; i < w->nsrc; i++) if (!w->src[i].closed) open = 1;
        if (open) return sleepers ? soonest : -1;
    }
    return sleepers ? soonest : -2;
}

/* Seconds as nanoseconds without a conversion C leaves undefined. */
static uint64_t seconds_ns(double seconds) {
    double ns = seconds * 1e9;
    if (!(ns > 0)) return 0;
    if (ns >= 9.2e18) return UINT64_C(9200000000000000000);
    return (uint64_t)ns;
}

/* Ask the platform for a timer event at the deadline, unless one it already
 * owes comes as early (within a millisecond, the slack every wait has). */
void arm(World *w, uint64_t deadline) {
    for (size_t i = 0; i < w->narmed; i++) if (w->armed[i] <= deadline + 1000000) return;
    if (pf_timer_set(deadline) < 0) return;
    if (w->narmed == w->caparmed) {
        w->caparmed = w->caparmed ? w->caparmed * 2 : 4;
        w->armed = oom(pf_realloc(w->armed, w->caparmed * sizeof *w->armed));
    }
    w->armed[w->narmed++] = deadline;
}

static void fired(World *w, uint64_t deadline) {
    for (size_t i = 0; i < w->narmed; i++)
        if (w->armed[i] == deadline) { w->armed[i] = w->armed[--w->narmed]; return; }
}

/* The end of the world: code, or -1 with the error in w->error. */
int finish_world(World *w, int code) {
    if (w->away) away_finish(w);
    pf_end_world(w);
    if (code < 0) { amae_printf(2, "amae: %s\n", w->error); code = 1; }
    if (w->show_feelings) feelings(w);
    w->ended = 1;
    w->code = code;
    pf_finish(code);
    return AMAE_EXIT_BASE + code;
}

enum { ROUND_ENDED = -1, ROUND_WAITS = 0, ROUND_ON = 1 };

/* One round of every soul. ROUND_WAITS when no soul can move and some wait
 * outward, for the world or for time (a timer is then armed); ROUND_ENDED
 * when the world is over (w->code). Silence and deadlock count only inward
 * waits, as they always have. */
static int one_round(World *w) {
    size_t nalive = 0;
    /* Keep the round's snapshot independent of w->order: a step may bring
     * new souls and reallocate that array. Most worlds fit on the stack,
     * avoiding allocator traffic for every Amae statement. */
    Soul *local[16];
    Soul **alive = w->nsouls <= 16 ? local : scratch(sizeof(Soul *) * w->nsouls);
    /* the soul on entry runs alone until it ends; then the platform hears
     * of it once, before any other soul steps (kernel.md 6.7) */
    if (w->entry && w->entry->done) w->entry = NULL;
    if (!w->entry && !w->entered) {
        w->entered = 1;
        pf_entered(w);
    }
    if (w->entry) alive[nalive++] = w->entry;
    else
    for (size_t i = 0; i < w->nsouls; i++) if (!w->order[i]->done && !w->order[i]->elsewhere) alive[nalive++] = w->order[i];
    if (!nalive) { finish_world(w, w->ending); return ROUND_ENDED; }
    Soul **list = local;
    if (alive != local) {
        list = oom(pf_alloc(sizeof(Soul *) * nalive));
        amae_memcpy(list, alive, sizeof(Soul *) * nalive);
    }
    step_over();
    w->round++;
    if (w->patience > 0 && w->round > w->patience) {
        amae_printf(2, "patience ran out after %lld steps\n", (long long)w->patience);
        if (list != local) pf_free(list);
        finish_world(w, 4);
        return ROUND_ENDED;
    }
    int moved = 0, napped = 0;
    w->in_transit = 0;
    for (size_t k = 0; k < nalive; k++) {
        Soul *s = list[k];
        s->step++;
        /* scars_now, asked here first: most steps owe no echo and no scar */
        if (s->step >= s->echo_due || (s->nwounds && s->step >= s->scar_due)) scars_now(s);
        int pc = s->pc;
        if (s->style & (S_ANXIOUS | S_MANIA) && s->step % 4 == 0) {
            /* it spends this step asking whether the other is still there */
            const Ins *ins = current(w, s);
            if (ins && ins->mode == TO_NAMED && ins->target &&
                (ins->op == OP_MEET || ins->op == OP_HEAR || ins->op == OP_TELL || ins->op == OP_TOGETHER)) {
                /* An error in the probe is discarded, as in the lament. */
                Poison saved = hold_poison(w);
                Value who = target(w, s, ins);
                if (!POISONED(w)) {
                    Soul *b = find(w, who);
                    if (b && b != s) { Rel *r = rel_if(w, s, b); if (r && r->met) r->pressure++; }
                }
                restore_poison(w, saved);
            }
            w->in_transit = 1;
            step_over();
            continue;
        }
        int r;
        if (s->nap > 0 && s->sleeping && s->partner < 0) {
            /* a sleeper sitting out this round: its step does not move it */
            s->nap--;
            napped = 1;
            r = 0;
        } else {
            r = attempt(w, s);
        }
        if (r < 0) { if (list != local) pf_free(list); step_over(); finish_world(w, -1); return ROUND_ENDED; }
        if (r) moved = 1;
        if (s->done && w->away) away_ended(w, s);
        if (s->pc != pc) s->arrived = w->round;
        for (size_t f = 0; f < s->nfears;) {
            s->fears[f].left--;
            moved = 1;
            if (s->fears[f].left <= 0) s->fears[f] = s->fears[--s->nfears];
            else f++;
        }
        step_over();
    }
    if (!moved && w->in_transit) { if (list != local) pf_free(list); return ROUND_ON; }
    if (!moved && napped) {
        /* nobody else can move: the sleepers look at the clock in the next
         * round, before the world waits for time */
        for (size_t k = 0; k < nalive; k++) list[k]->nap = 0;
        if (list != local) pf_free(list);
        return ROUND_ON;
    }
    if (!moved) {
        double wait = waiting_for_world(w, list, nalive);
        /* a soul that waits for another instance is not stuck either */
        if (wait > -2 || away_outward(w, list, nalive)) {
            if (wait >= 0) arm(w, pf_monotonic_ns() + seconds_ns(wait) + 1000000);
            if (list != local) pf_free(list);
            return ROUND_WAITS;
        }
        int any = 0;
        for (size_t k = 0; k < nalive; k++) {
            const Ins *ins = current(w, list[k]);
            if (ins && ins->op == OP_SILENCE) { list[k]->pc++; list[k]->arrived = w->round; any = 1; }
        }
        if (!any) { if (list != local) pf_free(list); lament(w); finish_world(w, 2); return ROUND_ENDED; }
    }
    if (list != local) pf_free(list);
    return ROUND_ON;
}

/* Rounds until every soul waits for an event, the budget is spent, or the
 * world ends. */
static int run_rounds(World *w) {
    for (uint32_t k = 0; !w->budget || k < w->budget; k++) {
        int r = one_round(w);
        if (r == ROUND_ENDED) return AMAE_EXIT_BASE + w->code;
        if (r == ROUND_WAITS) return AMAE_WAIT;
    }
    return AMAE_MORE;
}

/* ----------------------------------------------------------- the world line */

/* Where the world's lines come from: standard input, and every process the
 * program listens to. The platform hands over what each source says as
 * events; a soul takes whole lines, and a last line without its end once the
 * source has fallen silent. */
static int take_line(Source *src, Value *line, int partial) {
    char *nl = src->n ? amae_memchr(src->buf, '\n', src->n) : NULL;
    size_t len;
    if (nl) len = (size_t)(nl - src->buf);
    else if (partial && src->n) len = src->n;
    else return 0;
    size_t used = nl ? len + 1 : len;
    size_t keepn = len;
    while (keepn > 0 && (src->buf[keepn - 1] == '\r' || src->buf[keepn - 1] == '\n')) keepn--;
    *line = fresh(src->buf, (int64_t)keepn);
    amae_memmove(src->buf, src->buf + used, src->n - used);
    src->n -= used;
    return 1;
}

/* 1 and a line, 0 if the world has nothing to say yet, -1 once it has
 * fallen silent for good. */
static int world_line(World *w, Value *line) {
    for (size_t i = 0; i < w->nsrc; i++) if (take_line(&w->src[i], line, 0)) return 1;
    int open = 0;
    for (size_t i = 0; i < w->nsrc; i++) {
        if (w->src[i].closed && take_line(&w->src[i], line, 1)) return 1;
        if (!w->src[i].closed) open = 1;
    }
    return open ? 0 : -1;
}

static int world_said(World *w, uint64_t source, const char *bytes, size_t n) {
    if (source >= w->nsrc || w->src[source].closed) return 0;
    Source *src = &w->src[source];
    if (src->n + n + 1 > src->cap) {
        src->cap = (src->n + n + 1) * 2;
        src->buf = oom(pf_realloc(src->buf, src->cap));
    }
    amae_memcpy(src->buf + src->n, bytes, n);
    src->n += n;
    return 1;
}

/* ----------------------------------------------------------------- events */

int amae_world_event(World *w, const AmaeEvent *e) {
    if (POISONED(w)) return AMAE_FAULT;
    if (!w || w->ended) return AMAE_OUT_OF_ORDER;
    switch (e->kind) {
    case AMAE_EVENT_CONTINUE:
        break;
    case AMAE_EVENT_LETTER: case AMAE_EVENT_SPACE: case AMAE_EVENT_PRESENCE: {
        int r = away_event(w, e);
        if (POISONED(w)) return AMAE_FAULT;
        if (r) return r;
        break;
    }
    case AMAE_EVENT_TIMER:
        fired(w, e->number);
        break;
    case AMAE_EVENT_ANSWER:
        machine_answer(w, e);
        if (POISONED(w)) return AMAE_FAULT;
        break;
    case AMAE_EVENT_WORLD:
        if (!world_said(w, e->number, e->bytes, e->n)) return AMAE_BAD_EVENT;
        return AMAE_MORE;
    case AMAE_EVENT_WORLD_END:
        if (e->number >= w->nsrc) return AMAE_BAD_EVENT;
        w->src[e->number].closed = 1;
        return AMAE_MORE;
    case AMAE_EVENT_TERM:
        /* asked to go: whatever the souls were doing, the world ends now */
        pf_end_world(w);
        w->ended = 1;
        w->code = (int)(e->number & 255);
        pf_finish(w->code);
        return AMAE_EXIT_BASE + w->code;
    case AMAE_EVENT_START:
        return AMAE_OUT_OF_ORDER;
    default:
        return AMAE_BAD_EVENT;
    }
    return run_rounds(w);
}

/* -------------------------------------------------------------- history */

static void sha256(const unsigned char *data, size_t len, char out[65]) {
    static const uint32_t k[64] = {
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                     0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    size_t total = ((len + 9 + 63) / 64) * 64;
    unsigned char *msg = oom(amae_calloc(total, 1));
    amae_memcpy(msg, data, len);
    msg[len] = 0x80;
    uint64_t bits = (uint64_t)len * 8;
    for (int i = 0; i < 8; i++) msg[total - 1 - i] = (unsigned char)(bits >> (8 * i));
#define ROR(x, n) (((x) >> (n)) | ((x) << (32 - (n))))
    for (size_t off = 0; off < total; off += 64) {
        uint32_t m[64];
        for (int i = 0; i < 16; i++)
            m[i] = (uint32_t)msg[off + 4 * i] << 24 | (uint32_t)msg[off + 4 * i + 1] << 16 |
                   (uint32_t)msg[off + 4 * i + 2] << 8 | msg[off + 4 * i + 3];
        for (int i = 16; i < 64; i++) {
            uint32_t s0 = ROR(m[i - 15], 7) ^ ROR(m[i - 15], 18) ^ (m[i - 15] >> 3);
            uint32_t s1 = ROR(m[i - 2], 17) ^ ROR(m[i - 2], 19) ^ (m[i - 2] >> 10);
            m[i] = m[i - 16] + s0 + m[i - 7] + s1;
        }
        uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
        for (int i = 0; i < 64; i++) {
            uint32_t S1 = ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25);
            uint32_t ch = (e & f) ^ (~e & g);
            uint32_t t1 = hh + S1 + ch + k[i] + m[i];
            uint32_t S0 = ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22);
            uint32_t mj = (a & b) ^ (a & c) ^ (b & c);
            uint32_t t2 = S0 + mj;
            hh = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
        }
        h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
    }
#undef ROR
    pf_free(msg);
    for (int i = 0; i < 8; i++) amae_snprintf(out + 8 * i, 9, "%08x", h[i]);
}

/* The world is made but no round has run: the platform sends its first
 * events (on hosted, what the world has said so far, then continue). Returns
 * AMAE_MORE, or AMAE_EXIT_BASE + code when the program ends before it
 * begins (--lineage, an unknown flag). */
int amae_world_start(World **world, const Program *p, int argc, char **argv, uint32_t budget) {
    *world = NULL;
    int64_t patience = DEFAULT_PATIENCE;
    int show_feelings = 0;
    int deterministic = p->deterministic || (pf_env("AMAE_DETERMINISTIC") && *pf_env("AMAE_DETERMINISTIC"));
    /* argv[0] is the program's name; a word that does not begin with "--",
     * and every word after "--", belongs to the program (`arguments`) */
    char **args = NULL;
    int nargs = 0, flags = 1;
    for (int i = 1; i < argc; i++) {
        if (!flags || amae_strncmp(argv[i], "--", 2) != 0) {
            if (!args) args = oom(pf_alloc((size_t)argc * sizeof(char *)));   /* only when there are any */
            args[nargs++] = argv[i];
        }
        else if (amae_strcmp(argv[i], "--") == 0) flags = 0;
        else if (amae_strncmp(argv[i], "--patience=", 11) == 0) patience = amae_atoll(argv[i] + 11);
        else if (amae_strcmp(argv[i], "--feelings") == 0) show_feelings = 1;
        else if (amae_strcmp(argv[i], "--deterministic") == 0) deterministic = 1;
        else if (amae_strcmp(argv[i], "--lineage") == 0) {
            amae_puts(1, p->lineage && *p->lineage ? p->lineage : "made by no compiler that remembers\n");
            if (args) pf_free(args);
            pf_finish(0);
            return AMAE_EXIT_BASE;
        }
        else {
            amae_printf(2, "unknown flag %s\n", argv[i]);
            if (args) pf_free(args);
            pf_finish(64);
            return AMAE_EXIT_BASE + 64;
        }
    }
    World *w = oom(amae_calloc(1, sizeof(World)));
    w->p = p;
    pf_start(w, argc, argv);
    w->patience = patience;
    w->deterministic = deterministic;
    w->show_feelings = show_feelings;
    w->args = args;
    w->nargs = nargs;
    w->budget = budget;
    for (int u = 0; u < p->nunits; u++)
        if (p->units[u].decl == D_SOUL && unit_here(w, u)) {
            Soul *made = new_soul(w, p->units[u].name, (int64_t)amae_strlen(p->units[u].name), u);
            if (p->units[u].entry) w->entry = made;
        }
    char run_key[65];
    sha256((const unsigned char *)p->source, amae_strlen(p->source), run_key);
    w->runs = pf_runs(run_key);
    size_t k = (size_t)(w->runs % (int64_t)w->nsouls);
    if (k) {
        Soul **turned = oom(pf_alloc(w->nsouls * sizeof(Soul *)));
        for (size_t i = 0; i < w->nsouls; i++) turned[i] = w->order[(i + k) % w->nsouls];
        amae_memcpy(w->order, turned, w->nsouls * sizeof(Soul *));
        pf_free(turned);
        for (size_t i = 0; i < w->nsouls; i++) {
            w->order[i]->id = (int)i;
            table_put(&w->names, w->order[i]->name, w->order[i]->nlen, (int)i);
        }
    }
    away_declare(w);
    *world = w;
    return AMAE_MORE;
}
