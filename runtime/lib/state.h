#ifndef AMAE_STATE_H
#define AMAE_STATE_H
#include "../amae.h"
#include "local.h"
#include <stddef.h>
struct AmaeEvent;

typedef struct Block { struct Block *next; size_t used, size; char data[]; } Block;

typedef struct { char *key; int64_t klen; int val; } Entry;

typedef struct { Entry *e; size_t cap, n; } Table;

typedef struct { Value *v; size_t n, cap; } List;

/* A list or a map. One made during a step (temporary) lives in the step's
 * list of temporaries and is freed when the step is over. One that is kept
 * (in a variable, a note, an item, a letter) is shared by everything that
 * keeps it: refs counts them, and a deed that changes it first gives the
 * changer a copy of its own when refs is above 1 (docs/design/no-copy.md). */
struct Obj {
    int kind;
    int temporary;
    int64_t refs;
    Value *v;
    char **keys;
    int64_t *klen;
    size_t n, cap;
    Table index;
};

typedef struct { char *p; size_t n, cap; } Text;

/* A variable fades by one period every AMAE_FADE steps (runtime.c, fast.h). */
#define AMAE_FADE 50
/* Love grows by 1 + love / 5 a stretch, so a pair that stays close keeps
 * multiplying it; it stops at a thousand million million, below which the
 * brightness of a scar made from it, and the steps that brightness takes to
 * fade, still fit in 64 bits. */
#define AMAE_LOVE_MAX 1000000000000000LL

typedef struct { Value v; int64_t touched; int set; } Slot;

typedef struct {
    int unit, pc;
    Slot *mem;
    int into;
    int64_t began;
} Frame;

typedef struct { int who; int64_t left; } Fear;

struct Soul {
    int liveness;              /* fixed at creation, including while performing rituals */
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
    int nap;            /* rounds a sleeper sits out before it looks at the clock again */
    int64_t nap_round;  /* the round and the time it last looked */
    double nap_time;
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
    /* Elsewhere souls (design 6.4): a soul of another instance, known here by
     * its name, the instance that registered it and that instance's epoch. */
    int elsewhere;
    int64_t instance;   /* -1 while nobody has registered the name */
    uint64_t epoch;
    int64_t unread;     /* its letters here nobody has read yet, and their bytes */
    int64_t unread_bytes;
    /* A local soul whose message to an elsewhere soul waits in the outbox. */
    int64_t ticket;     /* 0 when none */
    int64_t ticket_to;
    int gone_told;      /* its ending has been told to the other instances */
    uint32_t asking;    /* the machine request it waits for, 0 when none (design 6.5) */
    /* A copy or fill moved in pieces (kernel.md 6.5): the bytes done of it. */
    int64_t bulk;
    const Ins *bulk_ins;
    /* Scars (docs/design/scars.md): the kind it was brought from (-1 for a
     * soul of its own), the relationships it owns, the ones that left it a
     * large scar, the step the next of those fades at, and how many it has
     * been given, which orders them. */
    int kind;
    struct Rel **mine;
    size_t nmine, capmine;
    struct Rel **wounds;
    size_t nwounds, capwounds;
    int64_t scar_due, scars_made;
    int64_t echo_due;      /* the step the oldest word of an echo fades at */
};

typedef struct Handler { int unit, depth, start, end, to, slot; } Handler;

typedef struct Letter { int from; int64_t arrives; Value v; int read; int64_t size; } Letter;

/* A source of world lines. The core keeps what it said (buf) and whether it
 * fell silent; the platform keeps how to read it (fd, pid). */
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
    /* The echo (scars.md 3): what the soul heard from the other during its
     * own last FADE steps, word for word, oldest first, and the step each
     * was heard at. */
    List heard;
    int64_t *heard_at;
    size_t heard_atcap;
    List scars;            /* the small scars, while the relationship lives */
    Value last_word;       /* the last value heard from the other, at all */
    int has_last_word;
    int ended;             /* one of them left, or one of them ended */
    Wound wound;
    int bkind, bstyle;     /* the other soul's kind and ways of loving */
    /* Guardedness toward the other (scars.md 6, 6.1): warms and stretches
     * counted for the half speeds, the run of warm stretches, the cap raised
     * by it, whether the other was warm or wounded in this stretch, and
     * whether it ever wounded this soul. */
    int64_t g_warms, g_stretches, g_run, g_raise;
    int g_warmed, g_wounded, ever_wounded;
    /* together with an elsewhere soul: blocks counted per pair (design 6.4) */
    int64_t tg_block, tg_arrive_seen, tg_done_seen, tg_done_sent;
    int tg_waiting;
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
    int poisoned;       /* an error was recorded and nobody has handled it yet (ADR-5) */
    Source *src;
    size_t nsrc, capsrc;
    int in_transit;     /* words or letters are on their way: time passes, nobody is stuck */
    int hearing;        /* someone waits to hear the world, not only for time to pass */
    int mania;          /* someone here loves like mania */
    int deterministic;  /* no chemistry */
    int show_feelings;  /* --feelings: tell every relationship at the end */
    char **args;        /* the program's own arguments, without the runtime's flags */
    int nargs;
    uint32_t budget;    /* rounds per event, 0 for no limit */
    int ended, code;    /* the world is over, and the code it ended with */
    uint64_t *armed;    /* timers the platform owes, by deadline */
    size_t narmed, caparmed;
    int64_t dropped;    /* events nobody here could take: letters, answers */
    struct Away *away;  /* the other instances and their souls, once there are any */
    struct Asks *asks;  /* requests to the machine that wait for an answer, once there are any */
    Soul *entry;        /* the soul on entry while it lives: it runs alone (kernel.md 6.7) */
    int entered;        /* the platform has been told that the entry is over */
    int64_t irq_round;  /* a soul waited for an interrupt in this round */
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

/* Shared between the core's files (runtime.c and elsewhere.c). */
Value keep(Value);
void drop(Value);
void list_push(List *, Value);
Value printf_value(const char *, ...);
void text_c(Text *, const char *);
void json_string(Text *, const char *, int64_t);
int same(Value, Value);
Value name_of(Soul *);
void in_touch(Rel *, Soul *);
void begin_together(Soul *, Soul *, const Ins *);
void arm(World *, uint64_t);
int finish_world(World *, int);
Soul *find(World *, Value);
Rel *rel(World *, Soul *, Soul *);
Rel *rel_if(World *, Soul *, Soul *);
const Ins *current(World *, Soul *);
Soul *new_soul(World *, const char *, int64_t, int);
/* Scars (docs/design/scars.md), shared with elsewhere.c. */
void echo_hear(Rel *, Soul *owner, Value);
void relationship_ends(World *, Soul *leaver, Soul *left);
void letters_fold(World *, Soul *reader, Soul *writer);
void love_grew(Soul *owner, Rel *);
void wounded_by(Soul *owner, Rel *);
int64_t trust_cap(Soul *owner, Rel *);

/* Messages to elsewhere souls (runtime/core/elsewhere.c, design 6.4). */
enum { AWAY_GO = 1, AWAY_WAIT = 0, AWAY_DONE_BEFORE = 2 };
void away_begin(World *);
void away_declare(World *);
void away_meet(World *, Soul *, Soul *);
void away_face(World *, Soul *, Soul *);
int away_deed(World *, Soul *, Soul *, int op, Value arg);
int away_absent(World *, Soul *, Soul *);
int away_together(World *, Soul *, Soul *, const Ins *);
int away_together_end(World *, Soul *, const Ins *);
int away_with(World *, Soul *, Soul *);
void away_read(World *, Soul *, Letter *);
void away_ended(World *, Soul *);
void away_finish(World *);
void away_compact(Soul *);
void away_born(World *, Soul *);
int away_outward(World *, Soul **, size_t);
int unit_here(World *, int unit);   /* a soul of this unit lives in this world (kernel.md 6.7) */
void region_released(World *, Value region, int64_t at);
int away_event(World *, const struct AmaeEvent *);
/* Requests to the machine (design 6.5), in the same file. */
void machine_answer(World *, const struct AmaeEvent *);
int machine_outward(World *);
/* Regions (kernel.md 6.4), with the machine in the same file: the grant of
 * a region is checked on every access; `access` is ACCESS_WRITE for a deed
 * that writes and ACCESS_BULK for copy and fill. */
enum { ACCESS_WRITE = 1, ACCESS_BULK = 2 };
void region_within(World *, const char *what, Value at, int64_t size, Value region, int access);
int region_mmio(Value region);
Value region_shown(Value region);
#endif
