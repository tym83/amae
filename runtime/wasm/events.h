/* Decoding the module events of the operating system's shared/spec.md,
 * section 6 (interface version 1), into the core's AmaeEvent. */
#ifndef AMAE_WASM_EVENTS_H
#define AMAE_WASM_EVENTS_H
#include <stddef.h>
#include <stdint.h>
#include "../core.h"

#define AMAE_INTERFACE_VERSION 1
#define AMAE_EVENT_HEADER 16
#define AMAE_LETTER_MAX 4096

/* What a start event carries. Strings are copied to the heap and end with a
 * NUL; argv[0] is "amae", followed by the event's arguments. */
typedef struct {
    uint32_t version;
    int argc;
    char **argv;
    uint32_t run_count, round_budget, memory_limit_pages;
    uint64_t absence_ns, seed, wall_clock_ns;
    uint32_t nenv;
    char **names, **values;
} WasmStart;

/* 0 and the event (and, for a start, *start filled), or a return code of
 * amae_step: AMAE_BAD_EVENT for anything the layout does not allow, and
 * AMAE_BAD_VERSION for a start of an interface version other than 1. The
 * event's bytes point into the buffer, which must outlive the event. */
/* Besides the kinds of shared/spec.md, a module takes the world's own two
 * (runtime/core.h), so that a host can be the world `hear world` hears:
 *   AMAE_EVENT_WORLD (64):     {u32 source = 0, u32 n, n bytes, zero padding}
 *   AMAE_EVENT_WORLD_END (65): {u32 source = 0}
 * Both are taken in with AMAE_MORE; a host sends continue to run the rounds. */
int amae_decode_event(const unsigned char *p, size_t len, AmaeEvent *e, WasmStart *start);
#endif
