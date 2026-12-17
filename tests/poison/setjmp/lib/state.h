#ifndef AMAE_STATE_H
#define AMAE_STATE_H
#include "../amae.h"
#include <stddef.h>
#include "jmp.h"
typedef struct Block { struct Block *next; size_t used, size; char data[]; } Block;

typedef struct { char *key; int64_t klen; int val; } Entry;

typedef struct { Entry *e; size_t cap, n; } Table;

typedef struct { Value *v; size_t n, cap; } List;

struct Obj {
    int kind;
    Value *v;
    char **keys;
    int64_t *klen;
    size_t n, cap;
    Table index;
};

typedef struct { char *p; size_t n, cap; } Text;

typedef struct { Value v; int64_t touched; int set; } Slot;

typedef struct {
    int unit, pc;
    Slot *mem;
    int into;
    int64_t began;
} Frame;

typedef struct { int who; int64_t left; } Fear;

struct Soul {
    int id;
    char *name;
    int64_t nlen;
    int unit, pc;
    Slot *mem;
    Table notes;
    Value *notev;
    size_t nnotes, capnotes;
    Frame *frames;
    size_t nframes, capframes;
    int64_t step, arrived;
    int done;
    Fear *fears;
    size_t nfears, capfears;
    int sleeping;
    double wake;
    Value last_heard;   /* what the soul heard last, which rewrites what it forgets */
    int heard_any;
    struct Letter *letters;
    size_t nletters, capletters;
    int style;          /* S_ flags: how this soul loves */
    int64_t warmth_owed;   /* storge: half a warmth not yet given */
    int partner;        /* the soul it is together with, or -1 */
    int tg_unit, tg_depth, tg_start, tg_end, tg_apart, tg_arrived;
    Table guarded;      /* notes behind this soul's boundary */
    struct Handler *handlers;   /* the enduring this soul is inside of */
    size_t nhandlers, caphandlers;
    /* Scars (docs/design/scars.md), as in runtime/lib/state.h. */
    int kind;
    struct Rel **mine;
    size_t nmine, capmine;
    struct Rel **wounds;
    size_t nwounds, capwounds;
    int64_t scar_due, scars_made;
    int64_t echo_due;
};

typedef struct Handler { int unit, depth, start, end, to, slot; } Handler;

typedef struct Letter { int from; int64_t arrives; Value v; int read; } Letter;

typedef struct { int fd; char *buf; size_t n, cap; int closed; int pid; } Source;

/* The large scar a relationship leaves when it ends (scars.md 4-6): its
 * brightness when it was made (b0) and now (b), the step it last faded at,
 * whether it was the one who left, its stage, whether it never heals, and
 * the soul through whose love it no longer makes this one guarded (-1). The
 * other soul's kind and ways of loving decide whom it guards against. */
typedef struct {
    int on, left, feeling, unhealing, eased_by, kind, style;
    int64_t b0, b, fell, order;
    Value words;
    int has_words;
} Wound;

typedef struct Rel {
    int a, b;
    int met, gift, closed, left, abandoned;
    int64_t trust, intimacy, passion, commitment, pressure, last_meet, faded;
    int64_t distance, contact, apart_counted, attention_counted;
    int resentment, shame, hope, jealous;
    int consent;
    int64_t crossings, chemistry;
    int64_t love, close;   /* the love built so far, and the closeness not yet counted into it */
    int kindled;           /* passion has once been full: building can begin */
    List heard;
    int64_t *heard_at;
    size_t heard_atcap;
    List scars;
    Value last_word;
    int has_last_word;
    int ended;
    Wound wound;
    int bkind, bstyle;
    int64_t g_warms, g_stretches, g_run, g_raise;
    int g_warmed, g_wounded, ever_wounded;
} Rel;

struct World {
    const Program *p;
    Soul **order;
    size_t nsouls, capsouls;
    Table names;
    Rel **rels;         /* each on its own, so a pointer to one outlives new ones */
    size_t nrels, caprels;
    Table relindex;
    int64_t runs, round, patience;
    int ending;
    char *error;
    amae_jmp_buf *trap;
    Source *src;
    size_t nsrc, capsrc;
    int in_transit;     /* words or letters are on their way: time passes, nobody is stuck */
    int hearing;        /* someone waits to hear the world, not only for time to pass */
    int mania;          /* someone here loves like mania */
    int deterministic;  /* no chemistry */
};

typedef struct { World *w; const char *s; int64_t n, i; Value text; } Reader;
void *oom(void *);
void *scratch(size_t);
Value fresh(const char *, int64_t);
Value show(Value);
const char *cs(Value);
void text_add(Text *, const char *, size_t);
Value text_value(Text *);
void needs_word(World *, const char *, Value);
void store(Slot *, Value, int64_t);
void advance(Soul *);

/* Scars (docs/design/scars.md), as in runtime/lib/state.h. */
void echo_hear(Rel *, Soul *owner, Value);
void relationship_ends(World *, Soul *leaver, Soul *left);
void letters_fold(World *, Soul *reader, Soul *writer);
void love_grew(Soul *owner, Rel *);
void wounded_by(Soul *owner, Rel *);
int64_t trust_cap(Soul *owner, Rel *);
#endif
