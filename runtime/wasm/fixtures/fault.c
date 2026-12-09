/* Fault fixture: a variant of the module whose world is poisoned outside
 * any soul's attempt, so that amae_step returns 6 (AMAE_FAULT). The test
 * build compiles core/runtime.c with
 * -Damae_world_event=amae_world_event_inner and links this file, so the
 * calls from wasm.c come here. The first call is the start's own continue;
 * the second, the first event after the start, fails. Never part of a real
 * module; tests/wasm/test_wasm.py builds it. */
#include "../../core.h"

int amae_world_event_inner(World *w, const AmaeEvent *e);

int amae_world_event(World *w, const AmaeEvent *e) {
    static int calls;
    if (++calls == 2) t_fail(w, "fixture: a fault outside any soul's attempt");
    return amae_world_event_inner(w, e);
}
