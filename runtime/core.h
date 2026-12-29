/* What platforms call: the round loop of the core as a reentrant function of
 * events (design 6.3a, ADR-6). runtime/platform.h is the other direction,
 * what platforms provide to the core.
 *
 * A platform makes the world with amae_world_start, then hands it one event
 * at a time with amae_world_event. Each event is handled and then rounds run
 * until every soul waits for an event (AMAE_WAIT), the round budget is spent
 * (AMAE_MORE: send AMAE_EVENT_CONTINUE), or the world ends
 * (AMAE_EXIT_BASE + its exit code). Between two calls nothing lives on the
 * stack: everything the world knows is on the heap. */
#ifndef AMAE_CORE_H
#define AMAE_CORE_H
#include <stddef.h>
#include <stdint.h>
#include "amae.h"

enum {
    AMAE_WAIT = 0,          /* every soul waits for an event */
    AMAE_MORE = 1,          /* the budget ran out, or the event was only taken in: send continue */
    AMAE_BAD_EVENT = 2,     /* an event that is malformed or of an unknown kind */
    AMAE_STACK_DRIFT = 3,   /* wasm: the stack pointer moved across a call (runtime/wasm/entry.s) */
    AMAE_BAD_VERSION = 4,   /* a start event of an interface version this module does not speak;
                               the host treats the start as failed */
    AMAE_OUT_OF_ORDER = 5,  /* an event before the start or after the end, or a second start */
    AMAE_FAULT = 6,         /* poisoned outside a soul's attempt: a fault of the runtime */
    AMAE_EXIT_BASE = 256    /* + the program's exit code, 0 to 255 */
};

enum {
    /* The kinds of the wasm interface, numbered as in the operating system's
     * shared/spec.md, section 6. */
    AMAE_EVENT_START = 1, AMAE_EVENT_LETTER = 2, AMAE_EVENT_SPACE = 3, AMAE_EVENT_TIMER = 4,
    AMAE_EVENT_ANSWER = 5, AMAE_EVENT_PRESENCE = 6, AMAE_EVENT_CONTINUE = 7,
    /* Hosted, and on wasm and bare when the host or the board feeds a
     * world (runtime/wasm/events.h, runtime/bare/io.h). World bytes and its
     * end are only taken in (AMAE_MORE), so a platform can hand over
     * everything the world has said before the rounds that hear it run.
     * TERM is hosted only. */
    AMAE_EVENT_WORLD = 64,      /* bytes source `number` said: a line, several, or part of one */
    AMAE_EVENT_WORLD_END = 65,  /* source `number` fell silent for good */
    AMAE_EVENT_TERM = 66        /* asked to go (SIGTERM, SIGINT): ends with code `number` */
};

/* An event as the core sees it; the wasm platform decodes its wire layout
 * into this (runtime/wasm/events.c). */
typedef struct AmaeEvent {
    uint32_t kind;
    uint64_t time_ns;       /* the platform's clock when it happened */
    uint64_t number;        /* timer: deadline; letter, space, presence: instance; answer: request;
                               world: source; term: exit code */
    uint32_t state;         /* presence: 0 absent, 1 back; letter: kind */
    const char *bytes;      /* world bytes, letter payload, answer */
    size_t n;
} AmaeEvent;

int amae_world_start(World **world, const Program *p, int argc, char **argv, uint32_t budget);
int amae_world_event(World *w, const AmaeEvent *e);
/* 1 when the world takes letters from this instance now, 0 when one of its
 * souls has left too many unread here (design 6.4): a platform that drains
 * rings itself leaves that ring alone, so the pressure reaches the writer. */
int amae_world_takes(World *w, uint32_t instance);
#endif
