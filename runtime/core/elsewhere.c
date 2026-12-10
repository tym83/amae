/* Elsewhere souls: messages between instances (design 6.4).
 *
 * A soul declared `soul vera is elsewhere`, or registered by another
 * instance, lives in another instance of the program. The runtime never
 * touches a ring: it hands every message to pf_letter_send and takes the
 * messages, space and presence of its neighbours as events. Each message
 * makes the receiver do on its side what the statement does on the other
 * side of the pair in one program.
 *
 * A message is a header followed by the names and a body, at most 4 KiB:
 *
 *   0  u8   version (1)          8  u64  the sender's epoch
 *   1  u8   kind                16  u64  sequence number, from 1 per receiver
 *   2  u8   length of the sender soul's name
 *   3  u8   length of the receiver soul's name
 *   4  u32  argument: the letter's distance, the feeling, the block
 *  24  the sender's name, the receiver's name, the body
 *
 * Integers are little-endian. HELLO registers the sender's souls (its body
 * is a list of names, each a length byte and the bytes), LETTER carries a
 * value as JSON with decimals tagged by their bits, FEEL carries the
 * statement (and the scar of an apology in its body), ARRIVE and DONE the
 * `together` block, CLASH tells the later of two instances that the name it
 * registered already lives elsewhere.
 *
 * The end of the file is the machine: requests to the kernel (design 6.5),
 * and the regions, ports and C functions of docs/design/kernel.md 6.3-6.4. */
#include "../platform.h"
#include "../core.h"
#include "../lib/state.h"
#include "../lib/mem.h"
#include "../lib/fmt.h"
#include "../lib/num.h"

#define POISONED(w) ((w) && (w)->poisoned)
#define AW_VERSION 1
#define AW_HEADER 24
#define MESSAGE_MAX 4096
#define UNREAD_LETTERS 1024
#define UNREAD_BYTES (1 << 20)
#define AW_DEPTH 64
#define AW_SECOND 1000000000ULL

static const PfGrant *grant_named(const char *s, int64_t n, unsigned ports, int *at);
static Value region_view(const PfGrant *g, int at);
static Value region_name(Value region);

enum { M_HELLO = 1, M_LETTER, M_CONSENT, M_WITHDRAW, M_FEEL, M_ARRIVE, M_DONE, M_GONE, M_CLASH, M_LAST = M_CLASH };
enum { THERE = 1, NOT_YET = 0, ABSENT = -1 };

typedef struct Away Away;
typedef struct { int64_t ticket; unsigned char *bytes; size_t n; } Out;

typedef struct {
    uint32_t id;
    int present;                /* 1 present, 0 absent, -1 nothing heard yet */
    int rx_known;               /* an epoch of it has been registered */
    uint64_t rx_epoch, last_seq;
    uint64_t next_seq;          /* of our messages to it */
    int answered;               /* our hello has answered its current epoch */
    uint64_t answered_epoch;
    int full;                   /* letter_send said the ring is full; space will come */
    uint64_t full_since;
    int64_t refused_ticket;     /* the last message the platform refused outright */
    int refused_code;
    Out *q;
    size_t nq, capq;
    int64_t dropped, unreported;
    uint64_t reported;
    int ever_reported;
} Peer;

struct Away {
    Peer *peers;
    size_t npeers, cappeers;
    int64_t tickets;
    uint64_t epoch, absence, began;
    int64_t outward_round;      /* a soul waited outward in this round */
};

static void *aw_zeroed(size_t n) {
    void *p = oom(pf_alloc(n ? n : 1));
    amae_memset(p, 0, n ? n : 1);
    return p;
}

void away_begin(World *w) {
    if (w->away) return;
    Away *a = aw_zeroed(sizeof *a);
    a->epoch = pf_epoch();
    a->absence = pf_absence_ns();
    if (!a->absence) a->absence = 2 * AW_SECOND;
    a->began = pf_monotonic_ns();
    a->outward_round = -1;
    w->away = a;
}

static Peer *aw_peer_of(World *w, uint32_t id) {
    Away *a = w->away;
    for (size_t i = 0; i < a->npeers; i++) if (a->peers[i].id == id) return &a->peers[i];
    if (a->npeers == a->cappeers) {
        a->cappeers = a->cappeers ? a->cappeers * 2 : 4;
        a->peers = oom(pf_realloc(a->peers, a->cappeers * sizeof(Peer)));
    }
    Peer *p = &a->peers[a->npeers++];
    amae_memset(p, 0, sizeof *p);
    p->id = id;
    p->present = -1;
    p->next_seq = 1;
    return p;
}

/* The souls the program declares elsewhere, made at the start after the
 * local souls have taken their turns, so a program's own order is as it
 * always was. */
void away_declare(World *w) {
    for (int u = 0; u < w->p->nunits; u++) {
        int placed = w->p->units[u].decl == D_SOUL && !unit_here(w, u);
        if (w->p->units[u].decl != D_ELSEWHERE && !placed) continue;
        away_begin(w);
        Soul *e = new_soul(w, w->p->units[u].name, (int64_t)amae_strlen(w->p->units[u].name), -1);
        e->elsewhere = 1;
        e->instance = -1;
    }
}

static Soul *aw_registered(World *w, const char *name, int64_t n, uint32_t instance, uint64_t epoch) {
    Soul *e = new_soul(w, name, n, -1);
    e->elsewhere = 1;
    e->instance = instance;
    e->epoch = epoch;
    return e;
}

/* ------------------------------------------------------------ where they are */

static void aw_outward(World *w) { w->away->outward_round = w->round; }

static int aw_where(World *w, Soul *b) {
    Away *a = w->away;
    if (b->instance < 0) {
        if (pf_monotonic_ns() >= a->began + a->absence) return ABSENT;
        arm(w, a->began + a->absence);
        return NOT_YET;
    }
    Peer *p = aw_peer_of(w, (uint32_t)b->instance);
    return p->present == 0 ? ABSENT : THERE;
}

int away_outward(World *w, Soul **alive, size_t n) {
    (void)alive; (void)n;
    return (w->away && w->away->outward_round == w->round) || machine_outward(w) || w->irq_round == w->round;
}

/* A soul placed on a processor lives in that processor's world; every other
 * world knows it as a soul elsewhere (kernel.md 6.7). */
int unit_here(World *w, int unit) {
    int place = w->p->units[unit].place;
    return (place ? place - 1 : 0) == pf_cpu();
}

/* An elsewhere soul is an acquaintance from the start: nobody can meet it. */
void away_meet(World *w, Soul *s, Soul *b) {
    if (!b->elsewhere && !s->elsewhere) return;
    Rel *mine = rel(w, s, b), *theirs = rel(w, b, s);
    if (!mine->met) { mine->met = 1; mine->contact = s->step; mine->last_meet = s->step; }
    theirs->met = 1;
}

void away_face(World *w, Soul *s, Soul *b) {
    (void)s;
    t_fail(w, "%s lives elsewhere; letters and consent reach her, words told face to face do not", b->name);
    return;
}

/* --------------------------------------------------------------- the outbox */

static void aw_put32(unsigned char *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (unsigned char)(v >> (8 * i)); }
static void aw_put64(unsigned char *p, uint64_t v) { for (int i = 0; i < 8; i++) p[i] = (unsigned char)(v >> (8 * i)); }
static uint32_t aw_get32(const unsigned char *p) { uint32_t v = 0; for (int i = 3; i >= 0; i--) v = v << 8 | p[i]; return v; }
static uint64_t aw_get64(const unsigned char *p) { uint64_t v = 0; for (int i = 7; i >= 0; i--) v = v << 8 | p[i]; return v; }

static Out *aw_queued(Peer *p, int64_t ticket) {
    for (size_t i = 0; i < p->nq; i++) if (p->q[i].ticket == ticket) return &p->q[i];
    return NULL;
}

static void aw_unqueue(Peer *p, int64_t ticket) {
    for (size_t i = 0; i < p->nq; i++) {
        if (p->q[i].ticket != ticket) continue;
        pf_free(p->q[i].bytes);
        amae_memmove(&p->q[i], &p->q[i + 1], (p->nq - i - 1) * sizeof(Out));
        p->nq--;
        return;
    }
}

/* Hand the platform what waits for this instance, in order, until its ring
 * is full. Sequence numbers are given when a message leaves. */
static void aw_flush(World *w, Peer *p) {
    while (p->nq && !p->full) {
        Out *o = &p->q[0];
        aw_put64(o->bytes + 16, p->next_seq);
        int r = pf_letter_send((int)p->id, o->bytes, o->n);
        if (r == 0) { p->full = 1; p->full_since = pf_monotonic_ns(); return; }
        if (r > 0) p->next_seq++;
        else { p->refused_ticket = o->ticket; p->refused_code = r; }
        aw_unqueue(p, o->ticket);
    }
    (void)w;
}

/* A message for the outbox of the instance; its ticket. */
static int64_t aw_post(World *w, Peer *p, int kind, uint32_t arg, const char *from, size_t fn,
                    const char *to, size_t tn, const void *body, size_t bn) {
    size_t n = AW_HEADER + fn + tn + bn;
    unsigned char *m = oom(pf_alloc(n));
    m[0] = AW_VERSION; m[1] = (unsigned char)kind; m[2] = (unsigned char)fn; m[3] = (unsigned char)tn;
    aw_put32(m + 4, arg);
    aw_put64(m + 8, w->away->epoch);
    aw_put64(m + 16, 0);
    amae_memcpy(m + AW_HEADER, from, fn);
    amae_memcpy(m + AW_HEADER + fn, to, tn);
    if (bn) amae_memcpy(m + AW_HEADER + fn + tn, body, bn);
    if (p->nq == p->capq) {
        p->capq = p->capq ? p->capq * 2 : 8;
        p->q = oom(pf_realloc(p->q, p->capq * sizeof(Out)));
    }
    int64_t ticket = ++w->away->tickets;
    p->q[p->nq].ticket = ticket;
    p->q[p->nq].bytes = m;
    p->q[p->nq].n = n;
    p->nq++;
    aw_flush(w, p);
    return ticket;
}

/* Every soul of this instance that lives, in as many hellos as it takes. */
static void aw_hello(World *w, Peer *p, Soul *only) {
    unsigned char body[MESSAGE_MAX - AW_HEADER];
    size_t n = 0;
    for (size_t i = 0; i < w->nsouls; i++) {
        Soul *s = only ? only : w->order[i];
        if (!s->elsewhere && !s->done && s->nlen <= 255) {
            if (n + 1 + (size_t)s->nlen > sizeof body) { aw_post(w, p, M_HELLO, 0, "", 0, "", 0, body, n); n = 0; }
            body[n++] = (unsigned char)s->nlen;
            amae_memcpy(body + n, s->name, (size_t)s->nlen);
            n += (size_t)s->nlen;
        }
        if (only) break;
    }
    aw_post(w, p, M_HELLO, 0, "", 0, "", 0, body, n);
}

void away_born(World *w, Soul *child) {
    for (size_t i = 0; i < w->away->npeers; i++)
        if (w->away->peers[i].present != 0) aw_hello(w, &w->away->peers[i], child);
}

void away_ended(World *w, Soul *s) {
    if (s->elsewhere || s->gone_told) return;
    s->gone_told = 1;
    for (size_t i = 0; i < w->away->npeers; i++)
        if (w->away->peers[i].present != 0 && w->away->peers[i].rx_known)
            aw_post(w, &w->away->peers[i], M_GONE, 0, s->name, (size_t)s->nlen, "", 0, NULL, 0);
}

/* --------------------------------------------------------- values as letters */

static void aw_hex64(Text *t, uint64_t v) {
    char buf[24];
    amae_snprintf(buf, sizeof buf, "%016llx", (unsigned long long)v);
    text_c(t, buf);
}

/* JSON, with a decimal written as {"amae:decimal": "<its 64 bits>"} so that
 * it arrives exactly as it left. */
static void aw_encode(Text *t, Value v) {
    char buf[32];
    switch (v.tag) {
    case T_INT: amae_snprintf(buf, sizeof buf, "%lld", (long long)v.i); text_c(t, buf); break;
    case T_DEC: {
        uint64_t bits;
        amae_memcpy(&bits, &v.d, sizeof bits);
        text_c(t, "{\"amae:decimal\": \"");
        aw_hex64(t, bits);
        text_c(t, "\"}");
        break;
    }
    case T_STR: json_string(t, v.s, v.n); break;
    case T_BYTES:
        if (v.i) {
            /* a region as {"amae:region": "<name>"}: the receiver binds the
             * region of that name granted to it, the same memory where the
             * two instances share a grant */
            Value name = region_name(v);
            text_c(t, "{\"amae:region\": ");
            json_string(t, name.s, name.n);
            text_c(t, "}");
            break;
        }
        /* bytes as {"amae:bytes": "<hex>"}, so they arrive as bytes */
        text_c(t, "{\"amae:bytes\": \"");
        for (int64_t i = 0; i < v.n; i++) {
            amae_snprintf(buf, sizeof buf, "%02x", (unsigned)(unsigned char)v.s[i]);
            text_c(t, buf);
        }
        text_c(t, "\"}");
        break;
    case T_LIST:
        text_c(t, "[");
        for (size_t i = 0; i < v.o->n; i++) { if (i) text_c(t, ","); aw_encode(t, v.o->v[i]); }
        text_c(t, "]");
        break;
    case T_MAP:
        text_c(t, "{");
        for (size_t i = 0; i < v.o->n; i++) {
            if (i) text_c(t, ",");
            json_string(t, v.o->keys[i], v.o->klen[i]);
            text_c(t, ":");
            aw_encode(t, v.o->v[i]);
        }
        text_c(t, "}");
        break;
    }
}

typedef struct { World *w; const unsigned char *s; size_t n, i; } AwIn;

static void aw_blank(AwIn *r) { while (r->i < r->n && (r->s[r->i] == ' ' || r->s[r->i] == '\n' || r->s[r->i] == '\t' || r->s[r->i] == '\r')) r->i++; }

static int aw_hexval(unsigned char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int aw_utf8(Text *t, uint32_t cp) {
    char u[4];
    int k = 0;
    if (cp < 0x80) u[k++] = (char)cp;
    else if (cp < 0x800) { u[k++] = (char)(0xC0 | cp >> 6); u[k++] = (char)(0x80 | (cp & 0x3F)); }
    else if (cp < 0x10000) { u[k++] = (char)(0xE0 | cp >> 12); u[k++] = (char)(0x80 | ((cp >> 6) & 0x3F)); u[k++] = (char)(0x80 | (cp & 0x3F)); }
    else if (cp < 0x110000) {
        u[k++] = (char)(0xF0 | cp >> 18); u[k++] = (char)(0x80 | ((cp >> 12) & 0x3F));
        u[k++] = (char)(0x80 | ((cp >> 6) & 0x3F)); u[k++] = (char)(0x80 | (cp & 0x3F));
    } else return 0;
    text_add(t, u, (size_t)k);
    return 1;
}

static int aw_unicode(AwIn *r, uint32_t *cp) {
    if (r->i + 4 > r->n) return 0;
    uint32_t v = 0;
    for (int k = 0; k < 4; k++) { int h = aw_hexval(r->s[r->i + (size_t)k]); if (h < 0) return 0; v = v << 4 | (uint32_t)h; }
    r->i += 4;
    *cp = v;
    return 1;
}

/* 1 and the string on the arena, or 0. */
static int aw_string(AwIn *r, Value *out) {
    Text t = {0};
    r->i++;
    while (r->i < r->n && r->s[r->i] != '"') {
        unsigned char c = r->s[r->i++];
        if (c < 0x20) { pf_free(t.p); return 0; }
        if (c != '\\') { text_add(&t, (const char *)&c, 1); continue; }
        if (r->i >= r->n) { pf_free(t.p); return 0; }
        unsigned char e = r->s[r->i++];
        uint32_t cp;
        switch (e) {
        case '"': case '\\': case '/': text_add(&t, (const char *)&e, 1); break;
        case 'n': text_c(&t, "\n"); break;
        case 't': text_c(&t, "\t"); break;
        case 'r': text_c(&t, "\r"); break;
        case 'b': text_c(&t, "\b"); break;
        case 'f': text_c(&t, "\f"); break;
        case 'u':
            if (!aw_unicode(r, &cp)) { pf_free(t.p); return 0; }
            if (cp >= 0xD800 && cp < 0xDC00) {
                uint32_t lo;
                if (r->i + 2 > r->n || r->s[r->i] != '\\' || r->s[r->i + 1] != 'u') { pf_free(t.p); return 0; }
                r->i += 2;
                if (!aw_unicode(r, &lo) || lo < 0xDC00 || lo >= 0xE000) { pf_free(t.p); return 0; }
                cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
            }
            if (!aw_utf8(&t, cp)) { pf_free(t.p); return 0; }
            break;
        default: pf_free(t.p); return 0;
        }
    }
    if (r->i >= r->n) { pf_free(t.p); return 0; }
    r->i++;
    Value v = fresh(t.p ? t.p : "", (int64_t)t.n);
    pf_free(t.p);
    *out = v;
    return 1;
}

/* A letter's value, at most AW_DEPTH deep; 0 when it is not one. Lists and maps
 * are temporary until the caller keeps the value. */
static int aw_decode(AwIn *r, int depth, Value *out) {
    if (depth > AW_DEPTH) return 0;
    aw_blank(r);
    if (r->i >= r->n) return 0;
    unsigned char c = r->s[r->i];
    if (c == '"') return aw_string(r, out);
    if (c == '[') {
        Value l = t_list_new(r->w);
        r->i++;
        aw_blank(r);
        if (r->i < r->n && r->s[r->i] == ']') { r->i++; *out = l; return 1; }
        for (;;) {
            Value v;
            if (!aw_decode(r, depth + 1, &v)) return 0;
            t_list_push(r->w, l, v);
            aw_blank(r);
            if (r->i < r->n && r->s[r->i] == ',') { r->i++; continue; }
            if (r->i < r->n && r->s[r->i] == ']') { r->i++; *out = l; return 1; }
            return 0;
        }
    }
    if (c == '{') {
        Value m = t_map_new(r->w);
        r->i++;
        aw_blank(r);
        if (r->i < r->n && r->s[r->i] == '}') { r->i++; *out = m; return 1; }
        for (;;) {
            aw_blank(r);
            Value k, v;
            if (r->i >= r->n || r->s[r->i] != '"' || !aw_string(r, &k)) return 0;
            aw_blank(r);
            if (r->i >= r->n || r->s[r->i] != ':') return 0;
            r->i++;
            if (!aw_decode(r, depth + 1, &v)) return 0;
            t_map_put(r->w, m, k, v);
            aw_blank(r);
            if (r->i < r->n && r->s[r->i] == ',') { r->i++; continue; }
            if (r->i < r->n && r->s[r->i] == '}') { r->i++; break; }
            return 0;
        }
        /* a decimal, carried by its bits */
        if (m.o->n == 1 && m.o->klen[0] == 12 && !amae_memcmp(m.o->keys[0], "amae:decimal", 12)) {
            Value bits = m.o->v[0];
            if (bits.tag != T_STR || bits.n != 16) return 0;
            uint64_t b = 0;
            for (int i = 0; i < 16; i++) { int h = aw_hexval((unsigned char)bits.s[i]); if (h < 0) return 0; b = b << 4 | (uint64_t)h; }
            double d;
            amae_memcpy(&d, &b, sizeof d);
            *out = t_dec(d);
            return 1;
        }
        if (m.o->n == 1 && m.o->klen[0] == 11 && !amae_memcmp(m.o->keys[0], "amae:region", 11)) {
            Value name = m.o->v[0];
            int at = 0;
            if (name.tag != T_STR) return 0;
            const PfGrant *g = grant_named(name.s, name.n, 0, &at);
            if (!g) return 0;
            *out = region_view(g, at);
            return 1;
        }
        if (m.o->n == 1 && m.o->klen[0] == 10 && !amae_memcmp(m.o->keys[0], "amae:bytes", 10)) {
            Value hex = m.o->v[0];
            if (hex.tag != T_STR || hex.n % 2) return 0;
            Value b = fresh(hex.s, hex.n / 2);
            b.tag = T_BYTES;
            for (int64_t i = 0; i < hex.n / 2; i++) {
                int hi = aw_hexval((unsigned char)hex.s[2 * i]), lo = aw_hexval((unsigned char)hex.s[2 * i + 1]);
                if (hi < 0 || lo < 0) return 0;
                ((unsigned char *)b.s)[i] = (unsigned char)(hi << 4 | lo);
            }
            *out = b;
            return 1;
        }
        *out = m;
        return 1;
    }
    int neg = 0;
    if (c == '-') { neg = 1; r->i++; }
    if (r->i >= r->n || r->s[r->i] < '0' || r->s[r->i] > '9') return 0;
    uint64_t v = 0;
    while (r->i < r->n && r->s[r->i] >= '0' && r->s[r->i] <= '9') {
        uint64_t digit = (uint64_t)(r->s[r->i++] - '0');
        if (v > (UINT64_C(9223372036854775808) - digit) / 10) return 0;
        v = v * 10 + digit;
    }
    if (!neg && v > UINT64_C(9223372036854775807)) return 0;
    *out = t_int(neg ? (int64_t)(0 - v) : (int64_t)v);
    return 1;
}

/* ---------------------------------------------------------------- statements */

static const char *aw_deed_name(int op) {
    switch (op) {
    case OP_WARM: return "warm"; case OP_COOL: return "cool"; case OP_PROMISE: return "promise";
    case OP_THANK: return "thank"; case OP_HOPE: return "hope"; case OP_WOUND: return "wound";
    case OP_FORGIVE: return "forgive"; case OP_APOLOGIZE: return "apologize"; case OP_LEAVE: return "leave";
    default: return "feel";
    }
}

/* The message of a statement toward an elsewhere soul. AWAY_GO when it has
 * left: the caller then does its own half, as in one program. AWAY_WAIT while
 * the soul waits for the neighbour to register or for room in its ring. */
int away_deed(World *w, Soul *s, Soul *b, int op, Value arg) {
    if (POISONED(w)) return AWAY_WAIT;
    Away *a = w->away;
    if (s->ticket) {
        Peer *p = aw_peer_of(w, (uint32_t)s->ticket_to);
        int64_t ticket = s->ticket;
        if (!aw_queued(p, ticket)) {
            s->ticket = 0;
            if (p->refused_ticket == ticket) {
                t_fail(w, "the letter to %s was refused by the platform (%d)", b->name, p->refused_code);
                return AWAY_WAIT;
            }
            return AWAY_GO;
        }
        if (p->present == 0) {
            aw_unqueue(p, ticket);
            s->ticket = 0;
            t_fail(w, "%s is absent", b->name);
            return AWAY_WAIT;
        }
        if (p->full && pf_monotonic_ns() >= p->full_since + a->absence) {
            aw_unqueue(p, ticket);
            s->ticket = 0;
            t_fail(w, "%s does not read", b->name);
            return AWAY_WAIT;
        }
        if (p->full) arm(w, p->full_since + a->absence);
        aw_outward(w);
        return AWAY_WAIT;
    }
    int at = aw_where(w, b);
    if (at == ABSENT) {
        t_fail(w, "%s is absent", b->name);
        return AWAY_WAIT;
    }
    if (at == NOT_YET) { aw_outward(w); return AWAY_WAIT; }
    Peer *p = aw_peer_of(w, (uint32_t)b->instance);
    int kind = M_FEEL;
    uint32_t number = (uint32_t)op;
    Text body = {0};
    unsigned char scar[8];
    if (op == OP_SEND) {
        kind = M_LETTER;
        int64_t distance = rel(w, s, b)->distance;
        number = distance < 0 ? 0 : distance > 0x7fffffff ? 0x7fffffff : (uint32_t)distance;
        aw_encode(&body, arg);
        if (body.n + AW_HEADER + (size_t)s->nlen + (size_t)b->nlen > MESSAGE_MAX) {
            size_t n = body.n;
            pf_free(body.p);
            t_fail(w, "the letter to %s is too long: %lld bytes, and a letter carries at most %d",
                   b->name, (long long)n, MESSAGE_MAX - AW_HEADER - (int)s->nlen - (int)b->nlen);
            return AWAY_WAIT;
        }
    } else if (op == OP_CONSENT || op == OP_WITHDRAW) {
        kind = op == OP_CONSENT ? M_CONSENT : M_WITHDRAW;
    } else if (op == OP_APOLOGIZE) {
        if (arg.tag != T_INT || arg.i < 1) {
            t_fail(w, "%s's scar %s is not a wound %s gave", b->name, cs(arg), s->name);
            return AWAY_WAIT;
        }
        aw_put64(scar, (uint64_t)arg.i);
        text_add(&body, (const char *)scar, sizeof scar);
    }
    if (s->nlen > 255 || b->nlen > 255) {
        pf_free(body.p);
        t_fail(w, "%s cannot %s %s: a name that travels has at most 255 bytes", s->name, aw_deed_name(op), b->name);
        return AWAY_WAIT;
    }
    int64_t ticket = aw_post(w, p, kind, number, s->name, (size_t)s->nlen, b->name, (size_t)b->nlen, body.p, body.n);
    pf_free(body.p);
    if (!aw_queued(p, ticket)) {
        if (p->refused_ticket == ticket) {
            t_fail(w, "the letter to %s was refused by the platform (%d)", b->name, p->refused_code);
            return AWAY_WAIT;
        }
        return AWAY_GO;
    }
    s->ticket = ticket;
    s->ticket_to = p->id;
    if (p->full) arm(w, p->full_since + a->absence);
    aw_outward(w);
    return AWAY_WAIT;
}

/* A soul found nothing to receive. From an absent soul that is an error;
 * from one that may still write, the soul waits outward. */
int away_absent(World *w, Soul *s, Soul *from) {
    if (POISONED(w)) return 0;
    (void)s;
    if (from) {
        if (!from->elsewhere || from->done) return 0;
        int at = aw_where(w, from);
        if (at == ABSENT) {
            t_fail(w, "%s is absent", from->name);
            return 0;
        }
        aw_outward(w);
        return 0;
    }
    for (size_t i = 0; i < w->nsouls; i++) {
        Soul *e = w->order[i];
        if (e->elsewhere && !e->done && aw_where(w, e) != ABSENT) { aw_outward(w); break; }
    }
    return 0;
}

/* `together with vera`: ARRIVE b once, then in when both consents hold and
 * vera's ARRIVE b has come. */
int away_together(World *w, Soul *s, Soul *b, const Ins *ins) {
    if (POISONED(w)) return 0;
    Rel *mine = rel(w, s, b), *theirs = rel(w, b, s);
    if (b->done) return 0;      /* gone: as in one program, nobody comes */
    int at = aw_where(w, b);
    if (at == ABSENT) {
        t_fail(w, "%s is absent", b->name);
        return 0;
    }
    if (at == NOT_YET) { aw_outward(w); return 0; }
    if (!mine->tg_waiting) {
        mine->tg_waiting = 1;
        mine->tg_block++;
        aw_post(w, aw_peer_of(w, (uint32_t)b->instance), M_ARRIVE, (uint32_t)mine->tg_block,
             s->name, (size_t)s->nlen, b->name, (size_t)b->nlen, NULL, 0);
    }
    if (mine->consent && theirs->consent && !theirs->left && mine->tg_arrive_seen >= mine->tg_block) {
        mine->tg_waiting = 0;
        begin_together(s, b, ins);
        in_touch(mine, s);
        return 1;
    }
    aw_outward(w);
    return 0;
}

int away_together_end(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    Soul *p = w->order[s->partner];
    Rel *mine = rel(w, s, p);
    s->tg_arrived = 1;
    if (mine->tg_done_sent < mine->tg_block) {
        mine->tg_done_sent = mine->tg_block;
        aw_post(w, aw_peer_of(w, (uint32_t)p->instance), M_DONE, (uint32_t)mine->tg_block,
             s->name, (size_t)s->nlen, p->name, (size_t)p->nlen, NULL, 0);
    }
    if (mine->tg_done_seen >= mine->tg_block) {
        s->pc = ins->jump;
        s->partner = -1;
        return 1;
    }
    aw_outward(w);
    return 0;
}

/* Still together with an elsewhere soul: both consents hold, nobody left,
 * and it is neither gone nor absent. */
int away_with(World *w, Soul *s, Soul *p) {
    Rel *mine = rel(w, s, p), *theirs = rel(w, p, s);
    return mine->consent && theirs->consent && !mine->left && !theirs->left && !p->done
        && p->instance >= 0 && aw_peer_of(w, (uint32_t)p->instance)->present != 0;
}

void away_read(World *w, Soul *writer, Letter *l) {
    (void)w;
    writer->unread--;
    writer->unread_bytes -= l->size;
}

int amae_world_takes(World *w, uint32_t instance) {
    if (POISONED(w)) return 0;
    if (!w->away) return 1;
    for (size_t i = 0; i < w->nsouls; i++) {
        Soul *e = w->order[i];
        if (e->elsewhere && !e->done && e->instance == (int64_t)instance
            && (e->unread >= UNREAD_LETTERS || e->unread_bytes >= UNREAD_BYTES)) return 0;
    }
    return 1;
}

/* ------------------------------------------------------------------ arrivals */

/* Dropped messages are told on the log stream at most once a second per
 * neighbour, with how many went untold since. */
static void aw_dropped(World *w, Peer *p, const char *why) {
    w->dropped++;
    p->dropped++;
    p->unreported++;
    uint64_t now = pf_monotonic_ns();
    if (p->ever_reported && now - p->reported < AW_SECOND) return;
    amae_printf(3, "amae: dropped %lld message(s) from instance %lld, the last because %s\n",
                (long long)p->unreported, (long long)p->id, why);
    p->unreported = 0;
    p->reported = now;
    p->ever_reported = 1;
}

/* A soul that reads letters from other instances may read many: the read
 * ones at the front of its list are let go, so its memory holds what it
 * heard and what is still unread, not every envelope. Their values stay
 * where reading put them. */
void away_compact(Soul *s) {
    size_t k = 0;
    while (k < s->nletters && s->letters[k].read) k++;
    if (k < 64 || k * 2 < s->nletters) return;
    amae_memmove(s->letters, s->letters + k, (s->nletters - k) * sizeof(Letter));
    s->nletters -= k;
}

/* At the end of the world, what was dropped and not yet told. */
void away_finish(World *w) {
    for (size_t i = 0; i < w->away->npeers; i++) {
        Peer *p = &w->away->peers[i];
        if (!p->unreported) continue;
        amae_printf(3, "amae: dropped %lld more message(s) from instance %lld\n",
                    (long long)p->unreported, (long long)p->id);
        p->unreported = 0;
    }
}

/* The souls of an old epoch are gone: their unread letters turn into scars,
 * and a soul of the new epoch with the same name is a new acquaintance. */
static void aw_forget(World *w, uint32_t instance) {
    for (size_t i = 0; i < w->nsouls; i++) {
        Soul *e = w->order[i];
        if (!e->elsewhere || e->done || e->instance != (int64_t)instance) continue;
        e->done = 1;
        for (size_t k = 0; k < w->nsouls; k++) {
            Soul *l = w->order[k];
            if (l->elsewhere) continue;
            for (size_t j = 0; j < l->nletters; j++) {
                Letter *x = &l->letters[j];
                if (x->read || x->from != e->id) continue;
                x->read = 1;
                away_read(w, e, x);
                list_push(&rel(w, l, e)->scars, x->v);
            }
        }
    }
}

static int aw_clash(World *w, const char *name, int64_t n, uint32_t instance) {
    char *message = oom(pf_alloc((size_t)n + 96));
    amae_snprintf(message, (size_t)n + 96, "a soul called %.*s already lives in instance %lld",
                  (int)n, name, (long long)instance);
    pf_free(w->error);
    w->error = message;
    return finish_world(w, -1);
}

static int aw_registration(World *w, Peer *p, const char *name, int64_t n) {
    Value key = t_str(name, n);
    Soul *e = find(w, key);
    if (e && !e->elsewhere) {
        if (e->done) return 0;
        if (p->rx_epoch > w->away->epoch) {
            aw_post(w, p, M_CLASH, 0, "", 0, "", 0, name, (size_t)n);
            aw_dropped(w, p, "it registered a soul that lives here");
            return 0;
        }
        return aw_clash(w, name, n, p->id);
    }
    if (e && e->instance >= 0 && e->instance != (int64_t)p->id && !e->done
        && aw_peer_of(w, (uint32_t)e->instance)->present != 0) {
        aw_dropped(w, p, "it registered a soul another instance registered first");
        return 0;
    }
    if (e && e->instance == (int64_t)p->id && e->epoch == p->rx_epoch && !e->done) return 0;
    if (e && e->instance < 0) { e->instance = p->id; e->epoch = p->rx_epoch; return 0; }
    Soul *fresh_soul = aw_registered(w, name, n, p->id, p->rx_epoch);
    if (e) {
        /* the same name again: a new acquaintance, but scars stay where they were written */
        for (size_t k = 0; k < w->nsouls; k++) {
            Soul *l = w->order[k];
            if (l->elsewhere) continue;
            Rel *old = rel_if(w, l, e);
            if (!old || !old->scars.n) continue;
            Rel *now = rel(w, l, fresh_soul);
            for (size_t j = 0; j < old->scars.n; j++) list_push(&now->scars, old->scars.v[j]);
        }
    }
    return 0;
}

static Soul *aw_named(World *w, const unsigned char *s, size_t n) {
    if (!n) return NULL;
    return find(w, t_str((const char *)s, (int64_t)n));
}

static void aw_feel(World *w, Peer *p, Soul *a, Soul *b, int op, const unsigned char *body, size_t bn) {
    Rel *them = rel(w, b, a), *mirror = rel(w, a, b);
    switch (op) {
    case OP_WARM: mirror->trust++; break;
    case OP_COOL: if (mirror->trust > 0) mirror->trust--; break;
    case OP_PROMISE: mirror->commitment++; break;
    case OP_HOPE: mirror->hope = 1; break;
    case OP_FORGIVE: mirror->closed = 0; break;
    case OP_THANK:
        mirror->commitment++;
        if (them->met && !them->resentment) them->intimacy++;
        break;
    case OP_WOUND:
        them->trust = b->style & S_STORGE ? them->trust / 2 : 0;
        them->intimacy /= 2;
        list_push(&them->scars, printf_value("wounded by %s", a->name));
        if (!them->gift && !(b->style & S_AGAPE) && them->love < 3) them->closed = 1;
        them->resentment = !(b->style & S_AGAPE) && them->love < 6;
        break;
    case OP_LEAVE:
        mirror->left = 1;
        mirror->commitment = 0;
        for (size_t i = 0; i < them->heard.n; i++) list_push(&them->scars, them->heard.v[i]);
        list_push(&them->scars, printf_value("%s left", a->name));
        them->abandoned = 1;
        break;
    case OP_APOLOGIZE: {
        if (bn != 8) { aw_dropped(w, p, "an apology came without its scar"); return; }
        uint64_t n = aw_get64(body);
        Value wound = printf_value("wounded by %s", a->name);
        if (n < 1 || n > (uint64_t)them->scars.n || !same(them->scars.v[n - 1], wound)) {
            /* reported back as an error letter from the one who was not wounded */
            Text t = {0};
            Value said = printf_value("%s's scar %lld is not a wound %s gave", b->name, (long long)n, a->name);
            aw_encode(&t, said);
            aw_post(w, p, M_LETTER, 0, b->name, (size_t)b->nlen, a->name, (size_t)a->nlen, t.p, t.n);
            pf_free(t.p);
            return;
        }
        them->resentment = 0;
        them->trust++;
        if (them->love) them->love++;
        list_push(&them->scars, printf_value("%s apologized for: wounded by %s", a->name, a->name));
        break;
    }
    default:
        aw_dropped(w, p, "it carried a feeling this runtime does not know");
    }
}

static int aw_letter(World *w, uint32_t instance, const unsigned char *m, size_t n) {
    Peer *p = aw_peer_of(w, instance);
    if (n < AW_HEADER) { aw_dropped(w, p, "it was shorter than its header"); return 0; }
    if (m[0] != AW_VERSION) { aw_dropped(w, p, "it speaks a version this runtime does not"); return 0; }
    int kind = m[1];
    size_t fn = m[2], tn = m[3];
    uint32_t arg = aw_get32(m + 4);
    uint64_t epoch = aw_get64(m + 8), seq = aw_get64(m + 16);
    if (kind < M_HELLO || kind > M_LAST) { aw_dropped(w, p, "its kind is unknown"); return 0; }
    if (AW_HEADER + fn + tn > n) { aw_dropped(w, p, "its names run past its end"); return 0; }
    const unsigned char *from = m + AW_HEADER, *to = from + fn, *body = to + tn;
    size_t bn = n - AW_HEADER - fn - tn;
    if (kind == M_HELLO && (!p->rx_known || epoch > p->rx_epoch)) {
        if (p->rx_known) aw_forget(w, instance);
        p->rx_known = 1;
        p->rx_epoch = epoch;
        p->last_seq = seq;
    } else if (!p->rx_known || epoch != p->rx_epoch) {
        aw_dropped(w, p, "it came from an epoch that is not the sender's current one");
        return 0;
    } else if (seq != p->last_seq + 1) {
        aw_dropped(w, p, "its sequence number was out of order");
        return 0;
    } else {
        p->last_seq = seq;
    }
    if (p->present < 0) p->present = 1;
    if (kind == M_HELLO) {
        for (size_t i = 0; i < bn;) {
            size_t k = body[i++];
            if (!k || i + k > bn) { aw_dropped(w, p, "a name in its hello ran past its end"); break; }
            int r = aw_registration(w, p, (const char *)body + i, (int64_t)k);
            if (r) return r;
            i += k;
        }
        if (!p->answered || p->answered_epoch != epoch) {
            p->answered = 1;
            p->answered_epoch = epoch;
            aw_hello(w, p, NULL);
        }
        return 0;
    }
    if (kind == M_CLASH) {
        Soul *mine = aw_named(w, body, bn);
        if (mine && !mine->elsewhere && !mine->done) return aw_clash(w, mine->name, mine->nlen, instance);
        return 0;
    }
    Soul *a = aw_named(w, from, fn);
    if (!a || !a->elsewhere || a->done || a->instance != (int64_t)instance || a->epoch != epoch) {
        aw_dropped(w, p, "its sender is not a soul that instance registered");
        return 0;
    }
    if (kind == M_GONE) { a->done = 1; return 0; }
    Soul *b = aw_named(w, to, tn);
    if (!b || b->elsewhere) { aw_dropped(w, p, "its receiver is not a soul of this instance"); return 0; }
    away_meet(w, b, a);
    switch (kind) {
    case M_LETTER: {
        if (a->unread >= UNREAD_LETTERS || a->unread_bytes + (int64_t)bn > UNREAD_BYTES) {
            aw_dropped(w, p, "its sender has left too many unread letters here");
            return 0;
        }
        AwIn r = {w, body, bn, 0};
        Value v;
        int ok = aw_decode(&r, 0, &v);
        if (ok) { aw_blank(&r); ok = r.i == r.n; }
        if (!ok) { aw_dropped(w, p, "its letter is not a value"); return 0; }
        if (b->nletters == b->capletters) {
            b->capletters = b->capletters ? b->capletters * 2 : 8;
            b->letters = oom(pf_realloc(b->letters, b->capletters * sizeof(Letter)));
        }
        Letter *l = &b->letters[b->nletters++];
        l->from = a->id;
        l->arrives = w->round + arg;
        l->v = keep(v);
        l->read = 0;
        l->size = (int64_t)bn;
        a->unread++;
        a->unread_bytes += (int64_t)bn;
        break;
    }
    case M_CONSENT: rel(w, a, b)->consent = 1; break;
    case M_WITHDRAW: rel(w, a, b)->consent = 0; break;
    case M_FEEL: aw_feel(w, p, a, b, (int)arg, body, bn); break;
    case M_ARRIVE: { Rel *r = rel(w, b, a); if ((int64_t)arg > r->tg_arrive_seen) r->tg_arrive_seen = arg; break; }
    case M_DONE: { Rel *r = rel(w, b, a); if ((int64_t)arg > r->tg_done_seen) r->tg_done_seen = arg; break; }
    }
    return 0;
}

/* Letters, space and presence from the platform. 0, or AMAE_EXIT_BASE + code
 * when the world ends because of what came. */
int away_event(World *w, const AmaeEvent *e) {
    if (POISONED(w)) return 0;
    away_begin(w);
    if (e->number > 0xffffffffu) return 0;
    Peer *p = aw_peer_of(w, (uint32_t)e->number);
    int r = 0;
    switch (e->kind) {
    case AMAE_EVENT_LETTER:
        if (e->state != 1) { aw_dropped(w, p, "it was not an Amae letter"); break; }
        r = aw_letter(w, (uint32_t)e->number, (const unsigned char *)e->bytes, e->n);
        break;
    case AMAE_EVENT_SPACE:
        p->full = 0;
        break;
    case AMAE_EVENT_PRESENCE:
        if (e->state) {
            int was = p->present;
            p->present = 1;
            if (was != 1) aw_hello(w, p, NULL);
        } else {
            p->present = 0;
        }
        break;
    }
    if (r) return r;
    for (size_t i = 0; i < w->away->npeers; i++) aw_flush(w, &w->away->peers[i]);
    return 0;
}

/* ------------------------------------------------------------- the machine */

/* `ask machine c into x` (design 6.5). The command is a map, or its JSON,
 * checked strictly here so that every platform hands its kernel the same
 * canonical JSON:
 *
 *   {"do":"lineage","index":i}            lineage record i (-1, LINEAGE_HEAD: the newest record)
 *   {"do":"record", field: value, ...}    append a lineage record; its fields are the kernel's
 *   {"do":"stop","slot":s}                stop a slot ("reset":1 asks for the machine rollback)
 *   {"do":"start","slot":s,"gen":g}       start generation g in slot s
 *
 * The platform hands the command to its kernel with pf_machine and the answer
 * comes back as an answer event with the same request: a little-endian i32
 * status, then for a lineage record its JSON, for a record written its u32
 * index, and for stop and start a u32 count of CPUs. The asking soul waits
 * outward until then, or until the deadline (AMAE_MACHINE_DEADLINE seconds,
 * 30 by default), after which the statement fails with an error that
 * `endure` can catch and a late answer is dropped. */
enum { MC_LINEAGE = 1, MC_RECORD, MC_STOP, MC_START };
enum { ASK_WAITS = 0, ASK_ANSWERED, ASK_FAILED };
#define MC_COMMAND_MAX 4000
#define MC_DEADLINE_S 30
#define MC_WHAT 96

typedef struct {
    uint32_t id;
    Soul *soul;
    const Ins *ins;         /* the statement that asked */
    int op, state;
    uint64_t deadline;
    char what[MC_WHAT];     /* what was asked, for errors */
    Value answer;
    char error[256];
} Ask;

struct Asks {
    Ask *a;
    size_t n, cap;
    uint32_t next;
    uint64_t wait_ns;
    int64_t outward_round;  /* a soul waited for the machine in this round */
};

static struct Asks *mc_asks(World *w) {
    if (w->asks) return w->asks;
    struct Asks *m = aw_zeroed(sizeof *m);
    const char *d = pf_env("AMAE_MACHINE_DEADLINE");
    double seconds = d && *d ? amae_strtod(d, NULL) : MC_DEADLINE_S;
    if (!(seconds > 0) || seconds > 1e6) seconds = MC_DEADLINE_S;
    m->wait_ns = (uint64_t)(seconds * 1e9);
    m->outward_round = -1;
    w->asks = m;
    return m;
}

int machine_outward(World *w) { return w->asks && w->asks->outward_round == w->round; }

static Ask *mc_find(struct Asks *m, uint32_t id) {
    for (size_t i = 0; i < m->n; i++) if (m->a[i].id == id) return &m->a[i];
    return NULL;
}

static void mc_forget(struct Asks *m, Ask *a) {
    if (a->state == ASK_ANSWERED) drop(a->answer);
    size_t i = (size_t)(a - m->a);
    amae_memmove(&m->a[i], &m->a[i + 1], (m->n - i - 1) * sizeof(Ask));
    m->n--;
}

static const char *mc_status(int32_t status) {
    switch (status) {
    case -1: return "it is not allowed";
    case -2: return "there is no such record";
    case -5: return "the lineage could not be read or written";
    case -11: return "it has too many requests at once";
    case -12: return "it is out of memory";
    case -17: return "another record came first";
    case -22: return "the request is malformed";
    case -38: return "there is no machine here to ask";
    case -74: return "the image does not match its record";
    default: return "it failed";
    }
}

static const Value *mc_field(Value m, const char *k) {
    size_t n = amae_strlen(k);
    for (size_t i = 0; i < m.o->n; i++)
        if ((size_t)m.o->klen[i] == n && !amae_memcmp(m.o->keys[i], k, n)) return &m.o->v[i];
    return NULL;
}

/* A whole number from lo to hi under the key, written into the command. */
static int64_t mc_number(World *w, Value m, const char *key, const char *op, int64_t lo, int64_t hi, Text *t) {
    const Value *v = mc_field(m, key);
    if (!v || v->tag != T_INT || v->i < lo || v->i > hi) {
        t_fail(w, "a command to %s the machine needs \"%s\": a whole number from %lld to %lld", op, key,
               (long long)lo, (long long)hi);
        return 0;
    }
    char buf[40];
    amae_snprintf(buf, sizeof buf, ",\"%s\":%lld", key, (long long)v->i);
    text_c(t, buf);
    return v->i;
}

static int mc_simple(const Value *v) { return v->tag == T_INT || v->tag == T_STR; }

/* The command as canonical JSON in t; its kind, and what it asks in words. */
static int mc_command(World *w, Value c, Text *t, char what[MC_WHAT]) {
    if (c.tag == T_STR) {
        AwIn in = {w, (const unsigned char *)c.s, (size_t)c.n, 0};
        Value parsed;
        int ok = aw_decode(&in, 0, &parsed);
        aw_blank(&in);
        if (!ok || in.i != in.n || parsed.tag != T_MAP) {
            t_fail(w, "a command to the machine must be a map or its JSON, and this is neither");
            return 0;
        }
        c = parsed;
    }
    if (c.tag != T_MAP || !c.o) {
        t_fail(w, "a command to the machine must be a map or its JSON");
        return 0;
    }
    const Value *d = mc_field(c, "do");
    static const char *const ops[] = {"", "lineage", "record", "stop", "start"};
    int op = 0;
    for (int k = 1; k <= 4 && d && d->tag == T_STR; k++)
        if ((size_t)d->n == amae_strlen(ops[k]) && !amae_memcmp(d->s, ops[k], (size_t)d->n)) op = k;
    if (!op) {
        t_fail(w, "a command to the machine needs \"do\": \"lineage\", \"record\", \"stop\" or \"start\"");
        return 0;
    }
    static const char *const allowed[][3] = {{0}, {"index", 0, 0}, {0}, {"slot", "reset", 0}, {"slot", "gen", 0}};
    text_c(t, "{\"do\":\"");
    text_c(t, ops[op]);
    text_c(t, "\"");
    for (size_t i = 0; i < c.o->n; i++) {
        const char *k = c.o->keys[i];
        size_t kn = (size_t)c.o->klen[i];
        if (kn == 2 && !amae_memcmp(k, "do", 2)) continue;
        if (op == MC_RECORD) {
            const Value *v = &c.o->v[i];
            int ok = mc_simple(v);
            if (v->tag == T_LIST) {
                ok = 1;
                for (size_t j = 0; j < v->o->n; j++) if (!mc_simple(&v->o->v[j])) ok = 0;
            }
            if (!ok) {
                t_fail(w, "the field \"%.*s\" of a lineage record must be a whole number, a text or a list of them",
                       (int)kn, k);
                return 0;
            }
            text_c(t, ",");
            json_string(t, k, (int64_t)kn);
            text_c(t, ":");
            aw_encode(t, *v);
            continue;
        }
        int known = 0;
        for (int j = 0; j < 3 && allowed[op][j]; j++)
            if (kn == amae_strlen(allowed[op][j]) && !amae_memcmp(k, allowed[op][j], kn)) known = 1;
        if (!known) {
            t_fail(w, "the machine does not know the field \"%.*s\" of \"%s\"", (int)kn, k, ops[op]);
            return 0;
        }
    }
    int64_t slot = 0, gen = 0;
    switch (op) {
    case MC_LINEAGE:
        gen = mc_number(w, c, "index", "read the lineage of", -1, 2147483647, t);
        if (POISONED(w)) return 0;
        if (gen < 0) amae_snprintf(what, MC_WHAT, "read the newest lineage record");
        else amae_snprintf(what, MC_WHAT, "read lineage record %lld", (long long)gen);
        break;
    case MC_RECORD:
        if (c.o->n < 2) {
            t_fail(w, "a lineage record needs at least one field besides \"do\"");
            return 0;
        }
        amae_snprintf(what, MC_WHAT, "write a lineage record");
        break;
    case MC_STOP: {
        slot = mc_number(w, c, "slot", "stop a slot of", 0, 255, t);
        if (POISONED(w)) return 0;
        const Value *r = mc_field(c, "reset");
        if (r) {
            if (r->tag != T_INT || r->i < 0 || r->i > 1) {
                t_fail(w, "\"reset\" in a command to stop a slot is 0 or 1");
                return 0;
            }
            if (r->i) text_c(t, ",\"reset\":1");
        }
        amae_snprintf(what, MC_WHAT, "stop slot %lld", (long long)slot);
        break;
    }
    case MC_START:
        slot = mc_number(w, c, "slot", "start a slot of", 0, 255, t);
        if (POISONED(w)) return 0;
        gen = mc_number(w, c, "gen", "start a slot of", 0, 2147483647, t);
        if (POISONED(w)) return 0;
        amae_snprintf(what, MC_WHAT, "start generation %lld in slot %lld", (long long)gen, (long long)slot);
        break;
    }
    text_c(t, "}");
    if (t->n > MC_COMMAND_MAX) {
        t_fail(w, "a command to the machine of %zu bytes is longer than the %d it takes", t->n, MC_COMMAND_MAX);
        return 0;
    }
    return op;
}

int t_machine(World *w, Soul *s, int slot, Value command) {
    if (POISONED(w)) return 0;
    struct Asks *m = mc_asks(w);
    const Ins *ins = current(w, s);
    Ask *a = s->asking ? mc_find(m, s->asking) : NULL;
    if (a && a->ins != ins) {
        /* the soul was taken away from its question (apart, endure); a new
         * statement asks anew, and the old answer is dropped when it comes */
        mc_forget(m, a);
        a = NULL;
    }
    if (!a) {
        Text t = {0};
        char what[MC_WHAT];
        int op = mc_command(w, command, &t, what);
        if (POISONED(w)) {
            pf_free(t.p);
            return 0;
        }
        uint32_t id = ++m->next;
        if (!id) id = ++m->next;
        int r = pf_machine(id, t.p, t.n);
        pf_free(t.p);
        if (r < 0) {
            t_fail(w, "the machine could not %s: %s (%d)", what, mc_status(r), r);
            return 0;
        }
        if (m->n == m->cap) {
            m->cap = m->cap ? m->cap * 2 : 4;
            m->a = oom(pf_realloc(m->a, m->cap * sizeof(Ask)));
        }
        a = &m->a[m->n++];
        amae_memset(a, 0, sizeof *a);
        a->id = id;
        a->soul = s;
        a->ins = ins;
        a->op = op;
        a->state = ASK_WAITS;
        a->deadline = pf_monotonic_ns() + m->wait_ns;
        amae_memcpy(a->what, what, MC_WHAT);
        s->asking = id;
    }
    if (a->state == ASK_ANSWERED) {
        store(&s->mem[slot], a->answer, s->step);
        mc_forget(m, a);
        s->asking = 0;
        advance(s);
        return 1;
    }
    if (a->state == ASK_FAILED || pf_monotonic_ns() >= a->deadline) {
        char error[256 + MC_WHAT];
        if (a->state == ASK_FAILED) amae_memcpy(error, a->error, sizeof a->error);
        else amae_snprintf(error, sizeof error, "the machine did not answer in time when asked to %s", a->what);
        mc_forget(m, a);
        s->asking = 0;
        t_fail(w, "%s", error);
        return 0;
    }
    arm(w, a->deadline);
    m->outward_round = w->round;
    return 0;
}

static uint32_t mc_le32(const unsigned char *p) { return aw_get32(p); }

/* The kernel's answer to a request. One that nobody waits for any more (late,
 * or for a soul taken away from its question) is dropped and counted. */
void machine_answer(World *w, const AmaeEvent *e) {
    if (POISONED(w)) return;
    struct Asks *m = mc_asks(w);
    Ask *a = e->number <= 0xffffffffu ? mc_find(m, (uint32_t)e->number) : NULL;
    if (!a || a->state != ASK_WAITS) {
        w->dropped++;
        amae_printf(3, "amae: dropped the machine's answer to request %lld: nobody waits for it\n",
                    (long long)e->number);
        return;
    }
    const unsigned char *p = (const unsigned char *)e->bytes;
    a->state = ASK_FAILED;
    if (e->n < 4) {
        amae_snprintf(a->error, sizeof a->error, "the machine's answer when asked to %s was too short", a->what);
        return;
    }
    int32_t status = (int32_t)mc_le32(p);
    if (status) {
        amae_snprintf(a->error, sizeof a->error, "the machine could not %s: %s (%d)", a->what, mc_status(status),
                      (int)status);
        return;
    }
    Value v = t_int(0);
    switch (a->op) {
    case MC_LINEAGE: {
        AwIn in = {w, p + 4, e->n - 4, 0};
        int ok = aw_decode(&in, 0, &v);
        aw_blank(&in);
        if (!ok || in.i != in.n || v.tag != T_MAP) {
            amae_snprintf(a->error, sizeof a->error, "the machine's answer when asked to %s is not a record", a->what);
            return;
        }
        break;
    }
    case MC_RECORD:
        if (e->n < 8) {
            amae_snprintf(a->error, sizeof a->error, "the machine's answer when asked to %s has no index", a->what);
            return;
        }
        v = t_int((int64_t)mc_le32(p + 4));
        break;
    case MC_STOP: v = t_cstr("stopped"); break;
    case MC_START: v = t_cstr("started"); break;
    }
    if (POISONED(w)) return;
    a->answer = keep(v);
    a->state = ASK_ANSWERED;
}

/* ------------------------------------------- regions, ports and C functions */

/* A program reaches memory and ports only through what is granted to it
 * (kernel.md 6.4): the platform hands the runtime a table of grants, and a
 * region is bytes whose `i` names the grant it views, so every access is
 * checked against the grant's length and rights here. Errors name the
 * deed, the region and the offset. A C function declared with `use c
 * function` is reached through a wrapper the compiler writes, which checks
 * the values here before it calls the function (kernel.md 6.3). */

static const Value NO_VALUE = {0};

/* The grant a name means, its index in *at; NULL when none is granted or
 * the grants cannot be read. */
static const PfGrant *grant_named(const char *s, int64_t n, unsigned ports, int *at) {
    const PfGrant *table = NULL;
    const char *error = NULL;
    int count = pf_grants(&table, &error);
    for (int i = 0; i < count; i++)
        if ((table[i].flags & PF_PORTS) == ports && table[i].nlen == (size_t)n &&
            !amae_memcmp(table[i].name, s, (size_t)n)) {
            *at = i;
            return &table[i];
        }
    return NULL;
}

/* The grant a region views. */
static const PfGrant *grant_of(Value region) {
    const PfGrant *table = NULL;
    const char *error = NULL;
    int count = pf_grants(&table, &error);
    return region.i >= 1 && region.i <= count ? &table[region.i - 1] : NULL;
}

static Value region_view(const PfGrant *g, int at) {
    Value v = {0};
    v.tag = T_BYTES;
    v.s = (const char *)g->base;
    v.n = (int64_t)g->length;
    v.i = at + 1;
    return v;
}

/* Poisons the world when the grants cannot be read. */
static void grants_read(World *w) {
    const PfGrant *table = NULL;
    const char *error = NULL;
    if (pf_grants(&table, &error) < 0) { t_fail(w, "%s", error ? error : "the grants cannot be read"); return; }
}

static Value region_name(Value region) {
    const PfGrant *g = grant_of(region);
    return g ? t_str(g->name, (int64_t)g->nlen) : t_cstr("");
}

Value region_shown(Value region) {
    const PfGrant *g = grant_of(region);
    if (!g) return printf_value("region of length %lld", (long long)region.n);
    return printf_value("region \"%.*s\"", (int)g->nlen, g->name);
}

int region_mmio(Value region) {
    const PfGrant *g = grant_of(region);
    return g && (g->flags & PF_MMIO);
}

void region_within(World *w, const char *what, Value at, int64_t size, Value region, int access) {
    if (POISONED(w)) return;
    const PfGrant *g = grant_of(region);
    if (!g) { t_fail(w, "%s reaches a region that is no longer granted", what); return; }
    if (at.i < 0 || at.i > region.n || size > region.n - at.i) {
        t_fail(w, "%s at offset %lld does not fit in region \"%.*s\" of length %lld", what, (long long)at.i,
               (int)g->nlen, g->name, (long long)region.n);
        return;
    }
    if ((access & ACCESS_WRITE) && !(g->flags & PF_WRITE)) {
        t_fail(w, "%s at offset %lld is a write into region \"%.*s\", which is granted read-only", what,
               (long long)at.i, (int)g->nlen, g->name);
        return;
    }
    if ((g->flags & PF_MMIO) && ((access & ACCESS_BULK) || size != 4 || at.i % 4)) {
        t_fail(w, "%s at offset %lld: region \"%.*s\" holds a device's registers and takes only aligned u32 accesses",
               what, (long long)at.i, (int)g->nlen, g->name);
        return;
    }
}

Value t_region(World *w, Value name) {
    if (POISONED(w)) return NO_VALUE;
    if (name.tag != T_STR) { t_fail(w, "region needs a name in words, not %s", cs(name)); return NO_VALUE; }
    grants_read(w);
    if (POISONED(w)) return NO_VALUE;
    int at = 0;
    const PfGrant *g = grant_named(name.s, name.n, 0, &at);
    if (!g || (g->flags & PF_KERNEL)) { t_fail(w, "no region \"%s\" is granted to this program", cs(name)); return NO_VALUE; }
    return region_view(g, at);
}

/* A release store into a region publishes something; the platform may
 * wake whoever reads it (kernel.md 6.5: the letter wake-up). */
void region_released(World *w, Value region, int64_t at) {
    if (POISONED(w)) return;
    const PfGrant *g = grant_of(region);
    if (g) pf_released(g, (uint64_t)at);
}

/* ------------------------------------------------- the kernel's processors */

/* `when interrupt "NAME"`: waits until the interrupt has arrived since the
 * soul last looked, which the soul keeps in its variable ins->var. The
 * first time it only looks. A soul that waits here waits outward, for an
 * event, so a world of such souls is never stuck (kernel.md 6.5). */
int t_interrupt(World *w, Soul *s, const Ins *ins) {
    if (POISONED(w)) return 0;
    Value name = ins->a(w, s);
    if (POISONED(w)) return 0;
    if (name.tag != T_STR) { t_fail(w, "when interrupt needs a name in words, not %s", cs(name)); return 0; }
    int64_t count = pf_interrupts(name.s, (size_t)name.n);
    if (count < 0) {
        t_fail(w, "no interrupt \"%s\" reaches this program; interrupts reach programs of the kernel platform", cs(name));
        return 0;
    }
    Slot *seen = &s->mem[ins->var];
    if (seen->set && seen->v.tag == T_INT && seen->v.i < count) {
        store(seen, t_int(count), s->step);
        advance(s);
        return 1;
    }
    if (!seen->set || seen->v.tag != T_INT) store(seen, t_int(count), s->step);
    w->irq_round = w->round;
    return 0;
}

Value t_interrupts(World *w, Value name) {
    if (POISONED(w)) return NO_VALUE;
    if (name.tag != T_STR) { t_fail(w, "interrupts needs a name in words, not %s", cs(name)); return NO_VALUE; }
    int64_t count = pf_interrupts(name.s, (size_t)name.n);
    if (count < 0) {
        t_fail(w, "no interrupt \"%s\" reaches this program; interrupts reach programs of the kernel platform", cs(name));
        return NO_VALUE;
    }
    return t_int(count);
}

Value t_cpu(World *w) {
    if (POISONED(w)) return NO_VALUE;
    return t_int(pf_cpu());
}

/* The physical address of bytes a device may read and write: only a buffer
 * of the world's own heap, which the kernel maps one to one, never a region
 * and never anything outside the heap (kernel.md 6.4). */
Value t_dma(World *w, Value b) {
    if (POISONED(w)) return NO_VALUE;
    if (b.tag != T_BYTES || b.i) { t_fail(w, "dma address of needs bytes of the program's own, not %s", cs(b)); return NO_VALUE; }
    int at = 0;
    const PfGrant *heap = grant_named("heap", 4, 0, &at);
    uintptr_t p = (uintptr_t)b.s, base = heap ? (uintptr_t)heap->base : 0;
    if (!heap || p < base || p - base > heap->length || (uint64_t)b.n > heap->length - (p - base)) {
        t_fail(w, "dma address of needs bytes in the heap region, which a device may reach, and these are not");
        return NO_VALUE;
    }
    return t_int((int64_t)p);
}

Value t_port(World *w, Value name) {
    if (POISONED(w)) return NO_VALUE;
    if (name.tag != T_STR) { t_fail(w, "port needs a name in words, not %s", cs(name)); return NO_VALUE; }
    grants_read(w);
    if (POISONED(w)) return NO_VALUE;
    int at = 0;
    const PfGrant *g = grant_named(name.s, name.n, PF_PORTS, &at);
    if (!g) { t_fail(w, "no port range \"%s\" is granted to this program", cs(name)); return NO_VALUE; }
    return t_int((int64_t)g->first);
}

/* The granted range that holds `size` ports from `port`; NULL, with the
 * world poisoned, when none does. */
static const PfGrant *port_range(World *w, const char *what, Value port, int size) {
    if (port.tag != T_INT) { t_fail(w, "%s needs a port that is a whole number, not %s", what, cs(port)); return NULL; }
    const PfGrant *table = NULL;
    const char *error = NULL;
    int count = pf_grants(&table, &error);
    if (count < 0) { t_fail(w, "%s", error ? error : "the grants cannot be read"); return NULL; }
    for (int i = 0; i < count; i++) {
        const PfGrant *g = &table[i];
        if ((g->flags & PF_PORTS) && port.i >= 0 && (uint64_t)port.i >= g->first &&
            (uint64_t)port.i - g->first + (uint64_t)size <= g->length)
            return g;
    }
    t_fail(w, "%s at port %lld is outside every port range granted to this program", what, (long long)port.i);
    return NULL;
}

static const char *port_deed(int in, int size) {
    if (in) return size == 1 ? "in u8" : size == 2 ? "in u16" : "in u32";
    return size == 1 ? "out u8" : size == 2 ? "out u16" : "out u32";
}

Value t_port_in(World *w, int size, Value port) {
    if (POISONED(w)) return NO_VALUE;
    const PfGrant *g = port_range(w, port_deed(1, size), port, size);
    if (POISONED(w)) return NO_VALUE;
    return t_int((int64_t)pf_port_in(g, (uint64_t)port.i, size));
}

int t_port_out(World *w, Soul *s, int size, Value x, Value port) {
    if (POISONED(w)) return 0;
    const char *what = port_deed(0, size);
    if (x.tag != T_INT) { t_fail(w, "%s works on whole numbers, not %s", what, cs(x)); return 0; }
    const PfGrant *g = port_range(w, what, port, size);
    if (POISONED(w)) return 0;
    if (!(g->flags & PF_WRITE)) {
        t_fail(w, "%s at port %lld is a write into port range \"%.*s\", which is granted read-only", what,
               (long long)port.i, (int)g->nlen, g->name);
        return 0;
    }
    pf_port_out(g, (uint64_t)port.i, size, (uint32_t)(uint64_t)x.i);
    advance(s);
    return 1;
}

/* kinds: one letter a value, w for whole, d for decimal, b for bytes. */
int t_c_args(World *w, const char *name, const char *kinds, int n, const Value *args) {
    if (POISONED(w)) return 0;
    int want = (int)amae_strlen(kinds);
    if (n != want) {
        t_fail(w, "the C function %s takes %d value%s, not %d", name, want, want == 1 ? "" : "s", n);
        return 0;
    }
    for (int i = 0; i < n; i++) {
        int tag = kinds[i] == 'w' ? T_INT : kinds[i] == 'd' ? T_DEC : T_BYTES;
        if (args[i].tag != tag) {
            const char *kind = tag == T_INT ? "a whole number" : tag == T_DEC ? "a decimal" : "bytes";
            t_fail(w, "the C function %s takes %s as value %d, not %s", name, kind, i + 1, cs(args[i]));
            return 0;
        }
    }
    return 1;
}

int t_c_done(World *w, Soul *s, Value result) {
    if (POISONED(w)) return 0;
    (void)result;
    advance(s);
    return 1;
}
