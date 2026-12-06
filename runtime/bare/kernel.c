#include "../platform.h"
#include "../lib/state.h"
#include "alloc.h"
#include "io.h"
extern const Program *amae_program(void);
void bare_main(uint32_t address) {
    const uint32_t *info = (const uint32_t *)(uintptr_t)address;
    bare_serial_init();
    uint64_t end = (info[0] & 1) ? ((uint64_t)info[2] + 1024) * 1024 : 0;
    if (end > 256 * 1024 * 1024) end = 256 * 1024 * 1024;
    if (end <= 16 * 1024 * 1024) pf_exit(1);
    bare_alloc_init((void *)0x1000000, (size_t)(end - 0x1000000));
    bare_cmdline_init(info[0] & 4 ? (const char *)(uintptr_t)info[4] : "amae");
    bare_time_init();
    char **argv; int argc = pf_args(&argv);
    pf_exit(amae_main(amae_program(), argc, argv));
}
void pf_start(World *w, int argc, char **argv) { (void)w; (void)argc; (void)argv; }
void pf_end_world(World *w) { (void)w; }
int pf_world_line(World *w, Value *v) { (void)w; (void)v; return -1; }
void pf_await_world(World *w, double timeout) {
    (void)w;
    pf_wait(timeout < 0 ? UINT64_MAX : pf_monotonic_ns() + (uint64_t)(timeout * 1e9) + 1000000);
}
