/* The event layout of the operating system's shared/spec.md, section 6:
 * little-endian, 4-byte alignment, a 16-byte header {u32 kind, u32 flags,
 * u64 time_ns}, then exactly the body of the kind. Strings are a u32 length,
 * the bytes and zero padding to a multiple of four. Every length is checked
 * against the event before it is read; nothing past the event is touched. */
#include "events.h"
#include "../platform.h"
#include "../lib/state.h"
#include "../lib/mem.h"

typedef struct { const unsigned char *p; uint64_t len, at; int bad; } Cursor;

static int need(Cursor *c, uint64_t n) {
    if (c->bad || n > c->len - c->at) { c->bad = 1; return 0; }
    return 1;
}
static uint32_t u32(Cursor *c) {
    if (!need(c, 4)) return 0;
    const unsigned char *b = c->p + c->at;
    c->at += 4;
    return (uint32_t)b[0] | (uint32_t)b[1] << 8 | (uint32_t)b[2] << 16 | (uint32_t)b[3] << 24;
}
static uint64_t u64(Cursor *c) {
    uint64_t lo = u32(c);
    return lo | (uint64_t)u32(c) << 32;
}
/* The bytes of a string of length n at the cursor, then its zero padding. */
static const unsigned char *bytes(Cursor *c, uint64_t n) {
    uint64_t padded = (n + 3) & ~(uint64_t)3;
    if (n > UINT32_MAX || !need(c, padded)) return NULL;
    const unsigned char *b = c->p + c->at;
    for (uint64_t i = n; i < padded; i++) if (b[i]) { c->bad = 1; return NULL; }
    c->at += padded;
    return b;
}
static char *copy(Cursor *c) {
    uint32_t n = u32(c);
    const unsigned char *b = bytes(c, n);
    if (!b) return NULL;
    char *s = oom(pf_alloc((size_t)n + 1));
    amae_memcpy(s, b, n);
    s[n] = 0;
    return s;
}

static int decode_start(Cursor *c, WasmStart *start) {
    amae_memset(start, 0, sizeof *start);
    start->version = u32(c);
    uint32_t nargs = u32(c);
    if (c->bad) return AMAE_BAD_EVENT;
    if (start->version != AMAE_INTERFACE_VERSION) return AMAE_BAD_VERSION;
    /* Each string takes at least four bytes, which bounds the counts by the
     * event's length before anything is allocated. */
    if (nargs > (c->len - c->at) / 4) return AMAE_BAD_EVENT;
    start->argv = oom(pf_alloc(((size_t)nargs + 2) * sizeof(char *)));
    start->argv[0] = (char *)"amae";
    for (uint32_t i = 0; i < nargs; i++) {
        start->argv[i + 1] = copy(c);
        if (c->bad) return AMAE_BAD_EVENT;
    }
    start->argc = (int)nargs + 1;
    start->argv[start->argc] = NULL;
    start->run_count = u32(c);
    start->round_budget = u32(c);
    start->memory_limit_pages = u32(c);
    start->absence_ns = u64(c);
    start->seed = u64(c);
    start->wall_clock_ns = u64(c);
    start->nenv = u32(c);
    if (c->bad || start->nenv > (c->len - c->at) / 8) return AMAE_BAD_EVENT;
    start->names = oom(pf_alloc(((size_t)start->nenv + 1) * sizeof(char *)));
    start->values = oom(pf_alloc(((size_t)start->nenv + 1) * sizeof(char *)));
    for (uint32_t i = 0; i < start->nenv; i++) {
        start->names[i] = copy(c);
        start->values[i] = copy(c);
        if (c->bad) return AMAE_BAD_EVENT;
    }
    return 0;
}

int amae_decode_event(const unsigned char *p, size_t len, AmaeEvent *e, WasmStart *start) {
    Cursor c = {p, len, 0, 0};
    amae_memset(e, 0, sizeof *e);
    e->kind = u32(&c);
    uint32_t flags = u32(&c);
    e->time_ns = u64(&c);
    if (c.bad || flags) return AMAE_BAD_EVENT;
    switch (e->kind) {
    case AMAE_EVENT_START: {
        int r = decode_start(&c, start);
        if (r) return r;
        break;
    }
    case AMAE_EVENT_LETTER: {
        e->number = u32(&c);    /* the sending instance */
        e->state = u32(&c);     /* the letter's kind; 1 is Amae */
        uint32_t n = u32(&c);
        if (c.bad || n > AMAE_LETTER_MAX) return AMAE_BAD_EVENT;
        e->bytes = (const char *)bytes(&c, n);
        e->n = n;
        break;
    }
    case AMAE_EVENT_SPACE:
        e->number = u32(&c);
        break;
    case AMAE_EVENT_TIMER:
        e->number = u64(&c);    /* the original deadline */
        break;
    case AMAE_EVENT_ANSWER: {
        e->number = u32(&c);    /* the request */
        uint32_t n = u32(&c);
        e->bytes = (const char *)bytes(&c, n);
        e->n = n;
        break;
    }
    case AMAE_EVENT_PRESENCE:
        e->number = u32(&c);
        e->state = u32(&c);
        if (e->state > 1) return AMAE_BAD_EVENT;
        break;
    case AMAE_EVENT_CONTINUE:
        break;
    case AMAE_EVENT_WORLD: {
        /* What the world said, an Amae extension of the interface: what
         * `hear world` hears. Source 0 is the only world a module has. */
        e->number = u32(&c);
        uint32_t n = u32(&c);
        if (c.bad || e->number != 0) return AMAE_BAD_EVENT;
        e->bytes = (const char *)bytes(&c, n);
        e->n = n;
        break;
    }
    case AMAE_EVENT_WORLD_END:
        e->number = u32(&c);
        if (c.bad || e->number != 0) return AMAE_BAD_EVENT;
        break;
    default:
        return AMAE_BAD_EVENT;
    }
    if (c.bad || c.at != c.len) return AMAE_BAD_EVENT;
    return 0;
}
