/* The bare test kernel. One program runs on the boot CPU as before. Linked
 * with several programs (amae_program, amae_program_1 ...), it starts one
 * CPU per program with INIT and SIPI, and the instances write each other
 * letters through rings in a shared region, waking the reader with IPI
 * vector 0xF1 (design 6.4). Each instance keeps its own runtime state in a
 * thread-local block under %fs, its own heap and its own stack. */
#include "../platform.h"
#include "../core.h"
#include "../lib/state.h"
#include "../lib/mem.h"
#include "../lib/num.h"
#include "../lib/fmt.h"
#include "alloc.h"
#include "io.h"

extern const Program *amae_program(void);
/* An image of one program has only amae_program; tests/letters/bare_image.sh
 * renames the others' to amae_program_1 ..., which replace these. */
__attribute__((weak)) const Program *amae_program_1(void) { return 0; }
__attribute__((weak)) const Program *amae_program_2(void) { return 0; }
__attribute__((weak)) const Program *amae_program_3(void) { return 0; }

#define BARE_BUDGET 10000
#define MACHINE_BUDGET 1000     /* several instances: calls return often, so progress is counted often */
#define MAX_INSTANCES 4
#define RING_SIZE 65536
#define LETTER_MAX 4096
#define VEC_LETTER 0xf1
#define MACHINE_BASE 0x1000000u
#define MACHINE_SIZE 0x200000u
#define HEAP_BASE 0x1000000u
#define STACK_STRIDE 0x41000u   /* a guard page and 256 KiB of stack per CPU */
#define TLS_BLOCK 16384

/* The shared region: the same layout as the hosted machine file. */
typedef struct {
    uint64_t head, reset, waiting, pad0[5];     /* written by the sender */
    uint64_t tail, seen_reset, space, pad1[5];  /* written by the receiver */
    unsigned char data[RING_SIZE];
} Ring;
typedef struct { uint64_t epoch, progress, apic, pad[5]; } Place;
typedef struct {
    uint64_t magic, version, epochs, count, done, pad[3];
    Place inst[MAX_INSTANCES];
    Ring ring[MAX_INSTANCES][MAX_INSTANCES];
} Shared;
static Shared *const shared = (Shared *)(uintptr_t)MACHINE_BASE;
static volatile uint32_t *const apic = (volatile uint32_t *)0xfee00000;

int bare_instances = 1;
static const Program *(*programs[MAX_INSTANCES])(void);
static int restarts[MAX_INSTANCES];
static uintptr_t heap_at[MAX_INSTANCES];
static size_t heap_size;
volatile uint64_t ap_stack;
volatile int ap_cpu;
static volatile int ap_started;
extern uint64_t stack_pt[512];
extern char bare_tls_start[], bare_tls_filesz[], bare_tls_memsz[];
extern char ap_trampoline[], ap_trampoline_end[];
static unsigned char tls_blocks[MAX_INSTANCES][TLS_BLOCK] __attribute__((aligned(4096)));

/* The first thing in every thread-local block: its offset from %fs tells
 * where the block begins. */
__attribute__((section(".tdata.0anchor"))) _Thread_local char bare_tls_anchor = 1;
static AMAE_INSTANCE_LOCAL int me;
static AMAE_INSTANCE_LOCAL int finished = -1;
static AMAE_INSTANCE_LOCAL uint64_t my_epoch;
static AMAE_INSTANCE_LOCAL struct {
    uint64_t epoch, progress, changed, space;
    int state, full, corrupt;
} peer[MAX_INSTANCES];

int bare_me(void) { return me; }

/* A fresh copy of the thread-local template for instance k, under %fs. */
static void tls_enter(int k) {
    size_t filesz = (size_t)(uintptr_t)bare_tls_filesz, memsz = (size_t)(uintptr_t)bare_tls_memsz;
    if (memsz + 128 > TLS_BLOCK) bare_exit(70);
    unsigned char *block = tls_blocks[k];
    amae_memset(block, 0, TLS_BLOCK);
    amae_memcpy(block, bare_tls_start, filesz);
    int64_t offset;
    __asm__("movq $bare_tls_anchor@tpoff, %0" : "=r"(offset));
    uint64_t tp = (uint64_t)(uintptr_t)block - (uint64_t)offset;
    *(uint64_t *)(uintptr_t)tp = tp;
    __asm__ volatile("wrmsr" :: "c"(0xc0000100), "a"((uint32_t)tp), "d"((uint32_t)(tp >> 32)));
}

static uint32_t apic_id(void) { return apic[0x20 / 4] >> 24; }

static void send_ipi(uint32_t to, uint32_t low) {
    while (apic[0x300 / 4] & (1 << 12)) __asm__ volatile("pause");
    apic[0x310 / 4] = to << 24;
    apic[0x300 / 4] = low;
    while (apic[0x300 / 4] & (1 << 12)) __asm__ volatile("pause");
}

static void pause_ns(uint64_t ns) {
    uint64_t until = pf_monotonic_ns() + ns;
    while (pf_monotonic_ns() < until) __asm__ volatile("pause");
}

/* ----------------------------------------------------------- the machine */

#define LOAD(p) __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define STORE(p, v) __atomic_store_n((p), (v), __ATOMIC_RELEASE)

static uint64_t absence(void) {
    const char *a = pf_env("amae.absence");
    int64_t ms = a && *a ? amae_strtoll(a, NULL, 10) : 2000;
    return (uint64_t)(ms > 0 ? ms : 2000) * 1000000ULL;
}
uint64_t pf_absence_ns(void) { return absence(); }
uint64_t pf_epoch(void) { return bare_instances > 1 ? my_epoch : 1; }

static void progress(void) {
    if (bare_instances > 1) __atomic_add_fetch(&shared->inst[me].progress, 1, __ATOMIC_RELEASE);
}

static void ring_bell(int to) { send_ipi((uint32_t)LOAD(&shared->inst[to].apic), VEC_LETTER); }

/* A new start of this instance: a new epoch, its outgoing rings reset, and
 * whatever waited for its old self skipped. */
static void join(int k) {
    my_epoch = __atomic_add_fetch(&shared->epochs, 1, __ATOMIC_ACQ_REL);
    for (int j = 0; j < bare_instances; j++) {
        Ring *out = &shared->ring[k][j], *in = &shared->ring[j][k];
        STORE(&out->waiting, 0);
        STORE(&out->head, 0);
        __atomic_add_fetch(&out->reset, 1, __ATOMIC_RELEASE);
        STORE(&in->seen_reset, LOAD(&in->reset));
        STORE(&in->tail, LOAD(&in->head));
        STORE(&in->space, LOAD(&in->space) + 1);
        peer[j].epoch = 0;
        peer[j].state = -1;
        peer[j].full = 0;
        peer[j].corrupt = 0;
        peer[j].space = LOAD(&out->space);
    }
    STORE(&shared->inst[k].apic, (uint64_t)apic_id());
    STORE(&shared->inst[k].epoch, my_epoch);
}

/* Where the reader stands. Until it has seen the writer's last reset, it
 * will start again from 0, whatever its stale tail says. */
static uint64_t ring_tail(Ring *r) {
    if (LOAD(&r->seen_reset) != r->reset) return 0;
    return LOAD(&r->tail);
}

int pf_letter_send(int to, const void *msg, size_t n) {
    if (bare_instances <= 1) return -38;
    if (to < 0 || to >= bare_instances || to == me || n > LETTER_MAX) return -22;
    Ring *r = &shared->ring[me][to];
    size_t rec = (4 + n + 7) & ~(size_t)7;
    uint64_t head = r->head;
    uint64_t tail = ring_tail(r);
    if (head - tail + rec > RING_SIZE) {
        STORE(&r->waiting, 1);
        if (head - ring_tail(r) + rec > RING_SIZE) { peer[to].full = 1; return 0; }
        STORE(&r->waiting, 0);
    }
    unsigned char record[4 + LETTER_MAX];
    uint32_t len = (uint32_t)n;
    amae_memcpy(record, &len, 4);
    amae_memcpy(record + 4, msg, n);
    size_t at = (size_t)(head % RING_SIZE), first = RING_SIZE - at < 4 + n ? RING_SIZE - at : 4 + n;
    amae_memcpy(r->data + at, record, first);
    amae_memcpy(r->data, record + first, 4 + n - first);
    STORE(&r->head, head + rec);
    ring_bell(to);
    return 1;
}

static int machine_event(World *w, int kind, int from, uint32_t state, const char *bytes, size_t n) {
    AmaeEvent e = {0};
    e.kind = (uint32_t)kind;
    e.time_ns = pf_monotonic_ns();
    e.number = (uint64_t)from;
    e.state = state;
    e.bytes = bytes;
    e.n = n;
    int r = amae_world_event(w, &e);
    progress();
    return r;
}

/* Presence, space and letters, drained with acquire loads before the next
 * round; the last return code of the core, or -1 when there was nothing. */
static int machine_events(World *w) {
    int last = -1;
    uint64_t now = pf_monotonic_ns();
    for (int j = 0; j < bare_instances && last < AMAE_EXIT_BASE; j++) {
        if (j == me) continue;
        uint64_t epoch = LOAD(&shared->inst[j].epoch);
        if (!epoch) continue;
        uint64_t count = LOAD(&shared->inst[j].progress);
        if (epoch != peer[j].epoch) {
            if (peer[j].epoch) {
                Ring *out = &shared->ring[me][j];
                STORE(&out->waiting, 0);
                STORE(&out->head, 0);
                __atomic_add_fetch(&out->reset, 1, __ATOMIC_RELEASE);
                if (peer[j].full) { peer[j].full = 0; last = machine_event(w, AMAE_EVENT_SPACE, j, 0, NULL, 0); }
            }
            peer[j].epoch = epoch;
            peer[j].progress = count;
            peer[j].changed = now;
            peer[j].corrupt = 0;
            peer[j].state = 1;
            if (last < AMAE_EXIT_BASE) last = machine_event(w, AMAE_EVENT_PRESENCE, j, 1, NULL, 0);
            continue;
        }
        if (count != peer[j].progress) {
            peer[j].progress = count;
            peer[j].changed = now;
            if (peer[j].state != 1 && !peer[j].corrupt) {
                peer[j].state = 1;
                last = machine_event(w, AMAE_EVENT_PRESENCE, j, 1, NULL, 0);
            }
        } else if (peer[j].state == 1 && now - peer[j].changed > absence()) {
            peer[j].state = 0;
            last = machine_event(w, AMAE_EVENT_PRESENCE, j, 0, NULL, 0);
        }
    }
    for (int j = 0; j < bare_instances && last < AMAE_EXIT_BASE; j++) {
        if (j == me) continue;
        Ring *out = &shared->ring[me][j];
        uint64_t space = LOAD(&out->space);
        if (space != peer[j].space) {
            peer[j].space = space;
            if (peer[j].full) {
                peer[j].full = 0;
                STORE(&out->waiting, 0);
                last = machine_event(w, AMAE_EVENT_SPACE, j, 0, NULL, 0);
            }
        }
        Ring *in = &shared->ring[j][me];
        int took = 0;
        while (last < AMAE_EXIT_BASE && !peer[j].corrupt && amae_world_takes(w, (uint32_t)j)) {
            uint64_t reset = LOAD(&in->reset);
            if (reset != in->seen_reset) { STORE(&in->tail, 0); STORE(&in->seen_reset, reset); }
            uint64_t tail = in->tail, head = LOAD(&in->head);
            if (tail >= head) break;
            unsigned char record[4 + LETTER_MAX];
            size_t at = (size_t)(tail % RING_SIZE);
            uint32_t len = 0;
            for (int k = 0; k < 4; k++) ((unsigned char *)&len)[k] = in->data[(at + (size_t)k) % RING_SIZE];
            size_t rec = (4 + (size_t)len + 7) & ~(size_t)7;
            if (len > LETTER_MAX || rec > head - tail) {
                /* a corrupted ring: its writer is treated as absent */
                peer[j].corrupt = 1;
                STORE(&in->tail, head);
                if (peer[j].state == 1) { peer[j].state = 0; last = machine_event(w, AMAE_EVENT_PRESENCE, j, 0, NULL, 0); }
                break;
            }
            size_t first = RING_SIZE - at < 4 + (size_t)len ? RING_SIZE - at : 4 + (size_t)len;
            amae_memcpy(record, in->data + at, first);
            amae_memcpy(record + first, in->data, 4 + len - first);
            if (LOAD(&in->reset) != reset) continue;
            STORE(&in->tail, tail + rec);
            took = 1;
            last = machine_event(w, AMAE_EVENT_LETTER, j, 1, (const char *)record + 4, len);
        }
        if (took && LOAD(&in->waiting)) {
            __atomic_add_fetch(&in->space, 1, __ATOMIC_RELEASE);
            ring_bell(j);
        }
    }
    return last;
}

/* ------------------------------------------------------------ instances */

static _Noreturn void instance_exit(int code) {
    bare_flush_lines();
    char record[40];
    int n = amae_snprintf(record, sizeof record, "instance %d exit %d\n", me, code & 255);
    pf_write(4, record, (size_t)n);
    if (__atomic_add_fetch(&shared->done, 1, __ATOMIC_ACQ_REL) == (uint64_t)bare_instances)
        __asm__ volatile("outl %0,%1" :: "a"(0), "Nd"((uint16_t)0xf4));
    for (;;) __asm__ volatile("cli; hlt");
}

static int restarts_of(int k) {
    char name[24];
    amae_snprintf(name, sizeof name, "amae.restart.%d", k);
    const char *v = pf_env(name);
    return v && *v ? (int)amae_strtoll(v, NULL, 10) : 0;
}

static _Noreturn void run(int k) {
    for (;;) {
        me = k;
        if (bare_instances > 1) {
            bare_alloc_init((void *)heap_at[k], heap_size);
            join(k);
        }
        char **argv; int argc = pf_args(&argv);
        World *w;
        int r = amae_world_start(&w, programs[k](), argc, argv, bare_instances > 1 ? MACHINE_BUDGET : BARE_BUDGET);
        while (r < AMAE_EXIT_BASE) {
            if (r != AMAE_WAIT && r != AMAE_MORE) { finished = 70; break; }
            if (bare_instances > 1) {
                int got = machine_events(w);
                if (got >= 0) { r = got; continue; }
            }
            AmaeEvent e = {0};
            e.kind = AMAE_EVENT_CONTINUE;
            if (r == AMAE_WAIT) {
                uint64_t deadline = bare_next_timer(), wake = deadline;
                if (bare_instances > 1) {
                    /* the heartbeat: wake ten times per absence period, look and count */
                    uint64_t beat = pf_monotonic_ns() + absence() / 10;
                    if (beat < wake) wake = beat;
                }
                bare_wait(wake);
                progress();
                if (deadline != UINT64_MAX && pf_monotonic_ns() >= deadline) {
                    e.kind = AMAE_EVENT_TIMER;
                    e.number = deadline;
                    bare_timer_fired(deadline);
                } else if (bare_instances > 1) {
                    continue;
                }
            }
            e.time_ns = pf_monotonic_ns();
            r = amae_world_event(w, &e);
            progress();
        }
        int code = finished >= 0 ? finished : r - AMAE_EXIT_BASE;
        if (bare_instances <= 1) bare_exit(code);
        if (restarts[k] > 0) {
            restarts[k]--;
            bare_flush_lines();
            char record[40];
            int n = amae_snprintf(record, sizeof record, "instance %d restarts after %d\n", k, code & 255);
            pf_write(4, record, (size_t)n);
            tls_enter(k);
            continue;
        }
        instance_exit(code);
    }
}

void bare_ap_main(int k) {
    tls_enter(k);
    me = k;
    bare_time_init_ap();
    __atomic_store_n(&ap_started, 1, __ATOMIC_RELEASE);
    __asm__ volatile("sti");
    run(k);
}

/* INIT, then SIPI twice, to each CPU in turn, as the MP specification has it. */
static void start_cpus(void) {
    amae_memcpy((void *)0x8000, ap_trampoline, (size_t)(ap_trampoline_end - ap_trampoline));
    for (int k = 1; k < bare_instances; k++) {
        stack_pt[k * (STACK_STRIDE >> 12)] = 0;     /* the guard page below its stack */
        __asm__ volatile("invlpg (%0)" :: "r"((uintptr_t)(0x800000u + (uintptr_t)k * STACK_STRIDE)) : "memory");
        ap_cpu = k;
        ap_stack = 0x841000u + (uint64_t)k * STACK_STRIDE;
        __atomic_store_n(&ap_started, 0, __ATOMIC_RELEASE);
        send_ipi((uint32_t)k, 0x4500);
        pause_ns(10000000);
        for (int tries = 0; tries < 2 && !__atomic_load_n(&ap_started, __ATOMIC_ACQUIRE); tries++) {
            send_ipi((uint32_t)k, 0x4600 | (0x8000 >> 12));
            pause_ns(1000000);
        }
        uint64_t until = pf_monotonic_ns() + 1000000000;
        while (!__atomic_load_n(&ap_started, __ATOMIC_ACQUIRE) && pf_monotonic_ns() < until) __asm__ volatile("pause");
        if (!__atomic_load_n(&ap_started, __ATOMIC_ACQUIRE)) {
            pf_write(2, "amae: a CPU did not start; boot QEMU with -smp as many as the programs\n",
                     sizeof "amae: a CPU did not start; boot QEMU with -smp as many as the programs\n" - 1);
            bare_exit(70);
        }
    }
}

void bare_main(uint32_t address) {
    tls_enter(0);
    me = 0;
    const uint32_t *info = (const uint32_t *)(uintptr_t)address;
    programs[0] = amae_program;
    if (amae_program_1()) { programs[1] = amae_program_1; bare_instances = 2; }
    if (amae_program_1() && amae_program_2()) { programs[2] = amae_program_2; bare_instances = 3; }
    if (amae_program_1() && amae_program_2() && amae_program_3()) { programs[3] = amae_program_3; bare_instances = 4; }
    int several = bare_instances;
    bare_instances = 1;     /* until the machine is ready, output is not prefixed */
    bare_serial_init();
    uint64_t end = (info[0] & 1) ? ((uint64_t)info[2] + 1024) * 1024 : 0;
    if (end > 256 * 1024 * 1024) end = 256 * 1024 * 1024;
    if (end <= 16 * 1024 * 1024) bare_exit(1);
    bare_cmdline_init(info[0] & 4 ? (const char *)(uintptr_t)info[4] : "amae");
    bare_time_init();
    if (several == 1) {
        bare_alloc_init((void *)(uintptr_t)HEAP_BASE, (size_t)(end - HEAP_BASE));
        run(0);
    }
    amae_memset(shared, 0, sizeof *shared);
    shared->count = (uint64_t)several;
    uintptr_t base = MACHINE_BASE + MACHINE_SIZE;
    heap_size = (size_t)((end - base) / (uint64_t)several) & ~(size_t)4095;
    for (int k = 0; k < several; k++) { heap_at[k] = base + (uintptr_t)k * heap_size; restarts[k] = restarts_of(k); }
    bare_instances = several;
    start_cpus();
    run(0);
}

void pf_finish(int code) { finished = code; }
_Noreturn void pf_out_of_memory(void) {
    if (bare_instances <= 1) bare_exit(1);
    instance_exit(1);
}
void pf_start(World *w, int argc, char **argv) { (void)w; (void)argc; (void)argv; }
void pf_end_world(World *w) { (void)w; }
