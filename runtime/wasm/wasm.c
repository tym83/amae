/* The wasm platform: the platform layer over the imports of design 6.3a and
 * the C side of the exports amae_init, amae_alloc and amae_step. The
 * exports themselves are the frameless wrappers of entry.s, which check the
 * stack pointer around these functions.
 *
 * Everything the module knows lies in linear memory between two calls: the
 * world on the heap, and the few statics below in the data segment. Time is
 * the time of the latest event; chance is the seed of the start event. */
#include "../platform.h"
#include "../core.h"
#include "../lib/state.h"
#include "../lib/mem.h"
#include "alloc.h"
#include "events.h"
#include "imports.h"
#include "../lib/machine.h"

/* stop and start the machine itself (shared/spec.md, SLOT_RESET) */
#define AMAE_SLOT_RESET 0x100

extern const Program *amae_program(void);

/* The layout of the world a snapshot of this memory carries. A snapshot is
 * the memory as it is, so a module restored from one written by a runtime
 * with another layout would read its world wrongly: it refuses every event
 * instead. Layout 2 keeps the echo, both brightnesses of a large scar and the
 * unhealing mark (docs/design/scars.md 10); layout 1 kept every word heard. */
#define AMAE_STATE_LAYOUT 2
static volatile uint32_t state_layout = AMAE_STATE_LAYOUT;

static World *world;
static int started, ended;
static WasmStart start;
static uint64_t start_ns, now_ns;
static unsigned char *buffer;
static size_t capacity;

/* ------------------------------------------------------------ the platform */

uint64_t pf_monotonic_ns(void) { return now_ns; }
double pf_wall_seconds(void) {
    int64_t since = (int64_t)(now_ns - start_ns);
    return (double)start.wall_clock_ns / 1e9 + (double)since / 1e9;
}
void pf_write(int stream, const char *s, size_t n) {
    amae_import_console(stream, (int32_t)(uintptr_t)s, (int32_t)n);
}
const char *pf_env(const char *name) {
    for (uint32_t i = start.nenv; i > 0; i--)
        if (!amae_strcmp(start.names[i - 1], name)) return start.values[i - 1];
    return NULL;
}
int64_t pf_runs(const char key[65]) { (void)key; return start.run_count; }
int pf_args(char ***argv) { *argv = start.argv; return start.argc; }
/* The world `hear world` hears is source 0, open from the start. A host
 * feeds it with world events and ends it with a world end event
 * (events.h); a host that has no world sends the end right after the start,
 * and until it does, a soul that hears the world waits for it. */
void pf_start(World *w, int argc, char **argv) {
    (void)argc; (void)argv;
    w->src = oom(pf_alloc(sizeof(Source)));
    amae_memset(w->src, 0, sizeof(Source));
    w->nsrc = w->capsrc = 1;
}
void pf_end_world(World *w) { (void)w; }
uint64_t pf_entropy(void) { return start.seed; }
int pf_timer_set(uint64_t deadline_ns) { return amae_import_timer_set((int64_t)deadline_ns); }
void pf_finish(int code) { (void)code; }
/* The runtime has written "amae: out of memory" to stream 2; a host that
 * sees this trap right after that line reports exit code 1. */
_Noreturn void pf_out_of_memory(void) { __builtin_trap(); }

/* Letters go out through the import letter_send with kind 1 (Amae); the
 * host hands letters, space and presence back as events (design 6.4). */
int pf_letter_send(int instance, const void *msg, size_t n) {
    return amae_import_letter_send(instance, 1, (int32_t)(uintptr_t)msg, (int32_t)n);
}
/* A start's epoch: its wall-clock time, so a later start has a larger one;
 * the seed when the host gives no clock. */
uint64_t pf_epoch(void) { return start.wall_clock_ns ? start.wall_clock_ns : start.seed | 1; }
uint64_t pf_absence_ns(void) { return start.absence_ns; }

/* A module reaches no memory or port of the machine (kernel.md 6.4): the
 * compiler rejects `region`, `port`, `in` and `out` for wasm, and nothing
 * is granted here. */
int pf_grants(const PfGrant **table, const char **error) { (void)error; *table = 0; return 0; }
uint32_t pf_port_in(const PfGrant *range, uint64_t port, int size) { (void)range; (void)port; (void)size; return 0; }
void pf_port_out(const PfGrant *range, uint64_t port, int size, uint32_t x) { (void)range; (void)port; (void)size; (void)x; }

/* `ask machine` (design 6.5): the core's canonical command becomes one of
 * the four asynchronous imports; the answer comes as an answer event. A
 * lineage record travels as its JSON, {FIELDS} of the command; the newest
 * record is index -1, which the kernel reads as LINEAGE_HEAD. Kept
 * when no program asks, so every module imports all seven functions. */
__attribute__((used)) int pf_machine(uint32_t request_id, const char *json, size_t n) {
    AmaeMachineCommand c;
    if (!amae_machine_command(json, n, &c)) return -22;
    int32_t id = (int32_t)request_id;
    switch (c.op) {
    case AMAE_MC_LINEAGE:
        return amae_import_lineage_read(id, (int32_t)c.index);   /* -1 is LINEAGE_HEAD */
    case AMAE_MC_RECORD: {
        size_t m = c.nfields + 2;
        char *record = oom(pf_alloc(m));
        record[0] = '{';
        amae_memcpy(record + 1, c.fields, c.nfields);
        record[m - 1] = '}';
        int r = amae_import_lineage_write(id, (int32_t)(uintptr_t)record, (int32_t)m);
        pf_free(record);
        return r;
    }
    case AMAE_MC_STOP:
        return amae_import_slot_stop(id, (int32_t)(c.slot | (c.reset ? AMAE_SLOT_RESET : 0)));
    default:
        return amae_import_slot_start(id, (int32_t)c.slot, (int32_t)c.gen);
    }
}

/* ------------------------------------------------------------- the exports */

int32_t amae_wasm_init(void) {
    wasm_alloc_init();
    return 0;
}

/* The buffer the host copies the next event into; it lives until the next
 * call of amae_alloc. */
int32_t amae_wasm_alloc(int32_t len) {
    if (len < 0) return 0;
    size_t n = len ? (size_t)len : 1;
    if (n > capacity) {
        pf_free(buffer);
        buffer = oom(pf_alloc(n));
        capacity = n;
    }
    return (int32_t)(uintptr_t)buffer;
}

static int begin(const AmaeEvent *e) {
    /* The host refuses a limit below the module's initial pages; memory
     * grown since, to hold this event, may still exceed it. */
    if (start.memory_limit_pages && wasm_memory_pages() > start.memory_limit_pages) (void)oom(NULL);
    wasm_alloc_limit(start.memory_limit_pages);
    start_ns = now_ns = e->time_ns;
    int r = amae_world_start(&world, amae_program(), start.argc, start.argv, start.round_budget);
    if (r != AMAE_MORE) return r;
    AmaeEvent go = {0};
    go.kind = AMAE_EVENT_CONTINUE;
    go.time_ns = e->time_ns;
    return amae_world_event(world, &go);
}

int32_t amae_wasm_step(int32_t ptr, int32_t len) {
    uint64_t end = (uint64_t)(uint32_t)ptr + (uint64_t)(uint32_t)len;
    if (len < 0 || end > (uint64_t)wasm_memory_pages() * 65536) return AMAE_BAD_EVENT;
    AmaeEvent e;
    WasmStart decoded;
    int bad = amae_decode_event((const unsigned char *)(uintptr_t)(uint32_t)ptr, (size_t)len, &e, &decoded);
    if (bad) return bad;
    int r;
    if (e.kind == AMAE_EVENT_START) {
        if (started) return AMAE_OUT_OF_ORDER;
        started = 1;
        start = decoded;
        r = begin(&e);
    } else {
        if (!started || ended) return AMAE_OUT_OF_ORDER;
        if (state_layout != AMAE_STATE_LAYOUT) return AMAE_BAD_VERSION;
        now_ns = e.time_ns;
        r = amae_world_event(world, &e);
    }
    if (r >= AMAE_EXIT_BASE) ended = 1;
    return r;
}

/* The kernel platform's processors and interrupts (docs/design/kernel.md
 * 6.4-6.7) do not exist here: one world on processor 0, no interrupt, no
 * page tables to load, no beat word and every copy in one step. */
int pf_cpu(void) { return 0; }
int64_t pf_interrupts(const char *name, size_t n) { (void)name; (void)n; return -1; }
void pf_entered(World *w) { (void)w; }
void pf_beat(void) {}
void pf_released(const PfGrant *region, uint64_t offset) { (void)region; (void)offset; }
size_t pf_bulk_piece(void) { return 0; }
void pf_step(const char *soul, int line, const char *file) { (void)soul; (void)line; (void)file; }
