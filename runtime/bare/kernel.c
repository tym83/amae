#include "../platform.h"
#include "../core.h"
#include "../lib/state.h"
#include "alloc.h"
#include "io.h"
extern const Program *amae_program(void);
#define BARE_BUDGET 10000
static int finished = -1;
/* The bare kernel drives the core with the only events it has: timers and
 * continue. A world that waits with no timer armed waits for an interrupt. */
void bare_main(uint32_t address) {
    const uint32_t *info = (const uint32_t *)(uintptr_t)address;
    bare_serial_init();
    uint64_t end = (info[0] & 1) ? ((uint64_t)info[2] + 1024) * 1024 : 0;
    if (end > 256 * 1024 * 1024) end = 256 * 1024 * 1024;
    if (end <= 16 * 1024 * 1024) bare_exit(1);
    bare_alloc_init((void *)0x1000000, (size_t)(end - 0x1000000));
    bare_cmdline_init(info[0] & 4 ? (const char *)(uintptr_t)info[4] : "amae");
    bare_time_init();
    char **argv; int argc = pf_args(&argv);
    World *w;
    int r = amae_world_start(&w, amae_program(), argc, argv, BARE_BUDGET);
    while (r < AMAE_EXIT_BASE) {
        if (r != AMAE_WAIT && r != AMAE_MORE) bare_exit(70);
        AmaeEvent e = {0};
        e.kind = AMAE_EVENT_CONTINUE;
        if (r == AMAE_WAIT) {
            uint64_t deadline = bare_next_timer();
            bare_wait(deadline);
            if (deadline != UINT64_MAX && pf_monotonic_ns() >= deadline) {
                e.kind = AMAE_EVENT_TIMER;
                e.number = deadline;
                bare_timer_fired(deadline);
            }
        }
        e.time_ns = pf_monotonic_ns();
        r = amae_world_event(w, &e);
    }
    bare_exit(finished >= 0 ? finished : r - AMAE_EXIT_BASE);
}
void pf_finish(int code) { finished = code; }
_Noreturn void pf_out_of_memory(void) { bare_exit(1); }
void pf_start(World *w, int argc, char **argv) { (void)w; (void)argc; (void)argv; }
void pf_end_world(World *w) { (void)w; }
/* One instance alone: no neighbour to write to. */
int pf_letter_send(int instance, const void *msg, size_t n) { (void)instance; (void)msg; (void)n; return -38; }
uint64_t pf_epoch(void) { return 1; }
uint64_t pf_absence_ns(void) { return 2000000000ULL; }
