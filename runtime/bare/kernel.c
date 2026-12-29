/* The bare test kernel. One program runs on the boot CPU as before. Linked
 * with several programs (amae_program, amae_program_1 ...), it starts one
 * CPU per program with INIT and SIPI, and the instances write each other
 * letters through rings in a shared region, waking the reader with IPI
 * vector 0xF1 (design 6.4). Each instance keeps its own runtime state in a
 * thread-local block under %fs, its own heap and its own stack.
 *
 * With amae.slots=N on the command line the kernel is a machine of N slots
 * (design 6.5): the boot CPU keeps an archive of generations and their
 * lineage in the shared region and answers `ask machine`; slot k runs on
 * CPU k + 1 the image of its generation, and is stopped with INIT and started
 * again with INIT and SIPI. The linked programs are the images, named in order
 * by amae.images=a,b,...; amae.genesis=a,b,... names the image each slot
 * starts with, as generations 1 to N. */
#include "../platform.h"
#include "../core.h"
#include "../lib/state.h"
#include "../lib/mem.h"
#include "../lib/num.h"
#include "../lib/fmt.h"
#include "alloc.h"
#include "io.h"
#include "../lib/machine.h"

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
/* Requests of a slot to the machine and its answers: one ring of BOX_ENTRIES
 * mails each way, as in the hosted machine file. */
#define BOX_ENTRIES 4
#define BOX_BYTES 4088
typedef struct { uint32_t id, len; unsigned char bytes[BOX_BYTES]; } Mail;
typedef struct {
    uint64_t req_head, ans_tail, pad0[6];       /* written by the slot */
    uint64_t req_tail, ans_head, pad1[6];       /* written by the machine */
    Mail req[BOX_ENTRIES], ans[BOX_ENTRIES];
} Box;
/* The archive: the lineage records, as their JSON, and what each says. */
#define RECORDS 64
#define RECORD_MAX 1024
typedef struct {
    uint32_t len, kind, image, pad;
    int64_t generation, slot;
    char json[RECORD_MAX];
} Record;
enum { K_GENESIS = 1, K_GENERATION, K_DECISION, K_ROLLBACK };
enum { SLOT_STOPPED = 0, SLOT_RUNNING, SLOT_EXITED };
typedef struct {
    uint64_t magic, version, epochs, count, done, pad[3];
    Place inst[MAX_INSTANCES];
    Ring ring[MAX_INSTANCES][MAX_INSTANCES];
    uint64_t slot_state[MAX_INSTANCES], generation[MAX_INSTANCES];
    Box box[MAX_INSTANCES];
    uint64_t nrecords;
    Record record[RECORDS];
} Shared;
_Static_assert(sizeof(Shared) <= MACHINE_SIZE, "the shared region outgrew its place");
static Shared *const shared = (Shared *)(uintptr_t)MACHINE_BASE;
static volatile uint32_t *const apic = (volatile uint32_t *)0xfee00000;

int bare_instances = 1;
static const Program *(*programs[MAX_INSTANCES])(void);
static const Program *(*programs_linked[MAX_INSTANCES])(void);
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
static AMAE_INSTANCE_LOCAL char my_generation[24], my_slot[8];
static int slots;           /* the machine's slots, 0 without amae.slots */
static int nimages;
static const char *image_name[MAX_INSTANCES];
static size_t image_len[MAX_INSTANCES];
static AMAE_INSTANCE_LOCAL struct {
    uint64_t epoch, progress, changed, space;
    int state, full, corrupt;
} peer[MAX_INSTANCES];

int bare_me(void) { return me; }

/* What a slot's program reads with world: its generation and its slot. */
const char *bare_env_local(const char *name) {
    if (!slots || me >= slots) return NULL;
    if (!amae_strcmp(name, "AMAE_GENERATION")) return my_generation;
    if (!amae_strcmp(name, "AMAE_INSTANCE")) return my_slot;
    return NULL;
}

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
    if (bare_instances > 1 || slots) __atomic_add_fetch(&shared->inst[me].progress, 1, __ATOMIC_RELEASE);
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
    /* answers meant for an earlier start of this slot are not for us */
    STORE(&shared->box[k].ans_tail, LOAD(&shared->box[k].ans_head));
    STORE(&shared->inst[k].epoch, my_epoch);
}

/* ---------------------------------------------------------- ask machine */

/* Regions and port ranges (kernel.md 6.4) are granted by a partition
 * record, which the bare test kernel does not have: it grants none, so
 * `region`, `port`, `in` and `out` fail with the error that names them. */
int pf_grants(const PfGrant **table, const char **error) { (void)error; *table = 0; return 0; }
uint32_t pf_port_in(const PfGrant *range, uint64_t port, int size) { (void)range; (void)port; (void)size; return 0; }
void pf_port_out(const PfGrant *range, uint64_t port, int size, uint32_t x) { (void)range; (void)port; (void)size; (void)x; }

/* A command goes into this slot's box for the boot CPU, which plays the
 * kernel; the answer comes back through the box with an IPI. */
int pf_machine(uint32_t request_id, const char *json, size_t n) {
    if (!slots || me >= slots) return -38;
    if (n > BOX_BYTES) return -22;
    Box *b = &shared->box[me];
    uint64_t head = b->req_head;
    if (head - LOAD(&b->req_tail) >= BOX_ENTRIES) return -11;
    Mail *m = &b->req[head % BOX_ENTRIES];
    m->id = request_id;
    m->len = (uint32_t)n;
    amae_memcpy(m->bytes, json, n);
    STORE(&b->req_head, head + 1);
    send_ipi(0, VEC_LETTER);
    return 0;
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
    Box *box = &shared->box[me];
    while (slots && last < AMAE_EXIT_BASE && box->ans_tail != LOAD(&box->ans_head)) {
        Mail *m = &box->ans[box->ans_tail % BOX_ENTRIES];
        unsigned char answer[BOX_BYTES];
        uint32_t id = m->id, len = m->len <= BOX_BYTES ? m->len : 0;
        amae_memcpy(answer, m->bytes, len);
        STORE(&box->ans_tail, box->ans_tail + 1);
        AmaeEvent e = {0};
        e.kind = AMAE_EVENT_ANSWER;
        e.time_ns = pf_monotonic_ns();
        e.number = id;
        e.bytes = (const char *)answer;
        e.n = len;
        last = amae_world_event(w, &e);
        progress();
    }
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
    if (slots) {
        /* the machine ends when every slot has ended; the boot CPU decides */
        STORE(&shared->slot_state[me], SLOT_EXITED);
        send_ipi(0, VEC_LETTER);
    } else if (__atomic_add_fetch(&shared->done, 1, __ATOMIC_ACQ_REL) == (uint64_t)bare_instances) {
        __asm__ volatile("outl %0,%1" :: "a"(0), "Nd"((uint16_t)0xf4));
    }
    for (;;) __asm__ volatile("cli; hlt");
}

static int restarts_of(int k) {
    char name[24];
    amae_snprintf(name, sizeof name, "amae.restart.%d", k);
    const char *v = pf_env(name);
    return v && *v ? (int)amae_strtoll(v, NULL, 10) : 0;
}

static int world_open;     /* the world is source 0 and has not fallen silent (pf_start) */

/* Hand the world what the board has received: 1 if anything was handed
 * over, 0 if nothing, -1 if the world refused it. */
static int hear_world(World *w) {
    int fed = 0;
    while (world_open) {
        char buf[512];
        long n = bare_world_read(buf, sizeof buf);
        if (n == 0) break;
        AmaeEvent e = {0};
        e.time_ns = pf_monotonic_ns();
        if (n < 0) { e.kind = AMAE_EVENT_WORLD_END; world_open = 0; }
        else { e.kind = AMAE_EVENT_WORLD; e.bytes = buf; e.n = (size_t)n; }
        if (amae_world_event(w, &e) != AMAE_MORE) return -1;
        fed = 1;
    }
    return fed;
}

static _Noreturn void run(int k) {
    for (;;) {
        me = k;
        if (bare_instances > 1 || slots) {
            bare_alloc_init((void *)heap_at[k], heap_size);
            join(k);
        }
        char **argv; int argc = pf_args(&argv);
        World *w;
        int r = amae_world_start(&w, programs[k](), argc, argv, bare_instances > 1 || slots ? MACHINE_BUDGET : BARE_BUDGET);
        while (r < AMAE_EXIT_BASE) {
            if (r != AMAE_WAIT && r != AMAE_MORE) { finished = 70; break; }
            if (bare_instances > 1 || slots) {
                int got = machine_events(w);
                if (got >= 0) { r = got; continue; }
            }
            int heard = hear_world(w);
            if (heard < 0) { finished = 70; break; }
            AmaeEvent e = {0};
            e.kind = AMAE_EVENT_CONTINUE;
            if (r == AMAE_WAIT && !heard) {
                uint64_t deadline = bare_next_timer(), wake = deadline;
                int listening = world_open && w->hearing;
                if (listening && pf_monotonic_ns() + 1000000 < wake) wake = pf_monotonic_ns() + 1000000;
                if (bare_instances > 1 || slots) {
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
                } else if (bare_instances > 1 || slots || listening) {
                    continue;
                }
            }
            e.time_ns = pf_monotonic_ns();
            r = amae_world_event(w, &e);
            progress();
        }
        int code = finished >= 0 ? finished : r - AMAE_EXIT_BASE;
        if (bare_instances <= 1 && !slots) bare_exit(code);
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
    if (slots) {
        amae_snprintf(my_generation, sizeof my_generation, "%lld", (long long)LOAD(&shared->generation[k]));
        amae_snprintf(my_slot, sizeof my_slot, "%d", k);
    }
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


/* ------------------------------------------------------------ the machine */

/* The boot CPU plays the kernel of a machine of slots (amae.slots=N). It
 * keeps the lineage in the shared region, answers the slots' requests, and
 * stops and starts slots with INIT and SIPI. Its own lines go to COM3 as
 * `machine: ...`, the same lines bin/amae-machine and the wasm broker write. */

static void say_machine(const char *fmt, long long a, long long b) {
    char line[160];
    int n = amae_snprintf(line, sizeof line, "machine: ");
    n += amae_snprintf(line + n, sizeof line - (size_t)n, fmt, a, b);
    bare_log_line(line, (size_t)n);
}

/* The machine's own reading of a record: the top-level fields of a JSON
 * object, each a whole number or a text without escapes, or a list (which no
 * field of the test kernel takes). 0 when it is not such an object. */
typedef struct {
    const char *key; size_t klen;
    int text; int64_t number; const char *s; size_t n;
} Field;

static size_t skip_blank(const char *j, size_t n, size_t i) {
    while (i < n && (j[i] == ' ' || j[i] == '\n' || j[i] == '\t' || j[i] == '\r')) i++;
    return i;
}
static size_t scan_text(const char *j, size_t n, size_t i, int *escaped) {
    *escaped = 0;
    for (i++; i < n && j[i] != '"'; i++) if (j[i] == '\\') { *escaped = 1; i++; }
    return i < n ? i + 1 : 0;
}
static int fields_of(const char *j, size_t n, Field *f, int cap, int *count) {
    size_t i = skip_blank(j, n, 0);
    int k = 0;
    if (i >= n || j[i] != '{') return 0;
    i = skip_blank(j, n, i + 1);
    if (i < n && j[i] == '}') { *count = 0; return skip_blank(j, n, i + 1) == n; }
    for (;;) {
        if (i >= n || j[i] != '"' || k == cap) return 0;
        int escaped;
        size_t end = scan_text(j, n, i, &escaped);
        if (!end || escaped) return 0;
        f[k].key = j + i + 1;
        f[k].klen = end - i - 2;
        i = skip_blank(j, n, end);
        if (i >= n || j[i] != ':') return 0;
        i = skip_blank(j, n, i + 1);
        if (i < n && j[i] == '"') {
            end = scan_text(j, n, i, &escaped);
            if (!end) return 0;
            f[k].text = escaped ? 2 : 1;
            f[k].s = j + i + 1;
            f[k].n = end - i - 2;
            i = end;
        } else if (i < n && j[i] == '[') {
            int depth = 0;
            for (; i < n; i++) {
                if (j[i] == '"') { i = scan_text(j, n, i, &escaped); if (!i) return 0; i--; continue; }
                if (j[i] == '[') depth++;
                if (j[i] == ']' && !--depth) break;
            }
            if (i >= n) return 0;
            i++;
            f[k].text = 3;
        } else {
            char *after;
            f[k].text = 0;
            f[k].number = amae_strtoll(j + i, &after, 10);
            if (after == j + i) return 0;
            i = (size_t)(after - j);
        }
        k++;
        i = skip_blank(j, n, i);
        if (i < n && j[i] == ',') { i = skip_blank(j, n, i + 1); continue; }
        if (i < n && j[i] == '}') { *count = k; return skip_blank(j, n, i + 1) == n; }
        return 0;
    }
}

static int is(const char *s, size_t n, const char *word) { return amae_strlen(word) == n && !amae_memcmp(s, word, n); }

static Record *generation_record(int64_t g) {
    for (uint64_t i = 0; i < shared->nrecords; i++) {
        Record *r = &shared->record[i];
        if ((r->kind == K_GENESIS || r->kind == K_GENERATION) && r->generation == g) return r;
    }
    return NULL;
}

static int image_of(const char *s, size_t n) {
    for (int i = 0; i < nimages; i++) if (image_len[i] == n && !amae_memcmp(image_name[i], s, n)) return i;
    return -1;
}

static int64_t newest_generation(void) {
    int64_t g = 0;
    for (uint64_t i = 0; i < shared->nrecords; i++)
        if ((shared->record[i].kind == K_GENESIS || shared->record[i].kind == K_GENERATION) && shared->record[i].generation > g)
            g = shared->record[i].generation;
    return g;
}

/* Append a record a slot wrote: the test kernel's rules, the same as
 * bin/amae-machine's. 0 and its index, or a negative status. */
static int append(const char *json, size_t n, uint32_t *index) {
    static const char *const known[] = {"kind", "index", "round", "generation", "parent", "slot", "author",
                                        "image", "verdict", "reason"};
    Field f[16];
    int count = 0;
    if (n > RECORD_MAX - 16 || !fields_of(json, n, f, 16, &count)) return -22;
    const Field *kind = NULL, *at = NULL, *gen = NULL, *parent = NULL, *slot = NULL, *image = NULL, *verdict = NULL;
    for (int i = 0; i < count; i++) {
        int which = -1;
        for (int k = 0; k < 10; k++) if (is(f[i].key, f[i].klen, known[k])) which = k;
        int wants_text = which == 0 || which >= 7;
        if (which < 0 || (wants_text ? f[i].text != 1 : f[i].text != 0)) return -22;
        if (which == 0) kind = &f[i];
        if (which == 1) at = &f[i];
        if (which == 3) gen = &f[i];
        if (which == 4) parent = &f[i];
        if (which == 5) slot = &f[i];
        if (which == 7) image = &f[i];
        if (which == 8) verdict = &f[i];
    }
    if (!kind) return -22;
    if (at && at->number != (int64_t)shared->nrecords) return -17;
    if (shared->nrecords == RECORDS) return -5;
    Record *r = &shared->record[shared->nrecords];
    amae_memset(r, 0, sizeof *r);
    if (is(kind->s, kind->n, "genesis")) return -1;
    if (is(kind->s, kind->n, "generation")) {
        if (!gen || !parent || !slot || !image) return -22;
        if (slot->number < 0 || slot->number >= slots) return -22;
        if (gen->number != newest_generation() + 1) return -1;
        if (!generation_record(parent->number)) return -2;
        int img = image_of(image->s, image->n);
        if (img < 0) return -2;
        r->kind = K_GENERATION;
        r->image = (uint32_t)img;
        r->generation = gen->number;
        r->slot = slot->number;
    } else if (is(kind->s, kind->n, "decision")) {
        if (!gen || !verdict) return -22;
        if (!generation_record(gen->number)) return -2;
        r->kind = K_DECISION;
        r->generation = gen->number;
    } else if (is(kind->s, kind->n, "rollback")) {
        if (!gen || !slot) return -22;
        Record *g = generation_record(gen->number);
        if (!g) return -2;
        if (g->slot != slot->number) return -1;
        r->kind = K_ROLLBACK;
        r->generation = gen->number;
        r->slot = slot->number;
    } else {
        return -22;
    }
    /* the record as written, with its index in front unless it named it */
    size_t len = 0;
    if (!at) {
        len = (size_t)amae_snprintf(r->json, RECORD_MAX, "{\"index\":%lld,", (long long)shared->nrecords);
        size_t from = skip_blank(json, n, 0) + 1;
        amae_memcpy(r->json + len, json + from, n - from);
        len += n - from;
    } else {
        amae_memcpy(r->json, json, n);
        len = n;
    }
    r->len = (uint32_t)len;
    *index = (uint32_t)shared->nrecords;
    __atomic_store_n(&shared->nrecords, shared->nrecords + 1, __ATOMIC_RELEASE);
    return 0;
}

static void genesis(int k, int img) {
    Record *r = &shared->record[shared->nrecords];
    amae_memset(r, 0, sizeof *r);
    r->kind = K_GENESIS;
    r->image = (uint32_t)img;
    r->generation = k + 1;
    r->slot = k;
    r->len = (uint32_t)amae_snprintf(r->json, RECORD_MAX,
                                     "{\"index\":%d,\"kind\":\"genesis\",\"generation\":%d,\"slot\":%d,\"image\":\"%.*s\"}",
                                     k, k + 1, k, (int)image_len[img], image_name[img]);
    shared->nrecords++;
}

/* INIT holds the slot's CPU until the next SIPI. Whatever it held is let go:
 * the serial lock, its half-written lines, its requests. */
static void stop_slot(int k) {
    send_ipi((uint32_t)(k + 1), 0x4500);
    pause_ns(1000000);
    bare_serial_release((uint32_t)(k + 1), k);
    Box *b = &shared->box[k];
    STORE(&b->req_tail, LOAD(&b->req_head));
    if (LOAD(&shared->slot_state[k]) == SLOT_RUNNING) say_machine("slot %lld stopped\n", k, 0);
    STORE(&shared->slot_state[k], SLOT_STOPPED);
}

static int start_slot(int k, Record *g) {
    if (LOAD(&shared->slot_state[k]) == SLOT_RUNNING) stop_slot(k);
    programs[k] = programs_linked[g->image];
    STORE(&shared->generation[k], (uint64_t)g->generation);
    STORE(&shared->slot_state[k], SLOT_RUNNING);
    ap_cpu = k;
    ap_stack = 0x841000u + (uint64_t)(k + 1) * STACK_STRIDE;
    __atomic_store_n(&ap_started, 0, __ATOMIC_RELEASE);
    send_ipi((uint32_t)(k + 1), 0x4500);
    pause_ns(10000000);
    for (int tries = 0; tries < 2 && !__atomic_load_n(&ap_started, __ATOMIC_ACQUIRE); tries++) {
        send_ipi((uint32_t)(k + 1), 0x4600 | (0x8000 >> 12));
        pause_ns(1000000);
    }
    uint64_t until = pf_monotonic_ns() + 1000000000;
    while (!__atomic_load_n(&ap_started, __ATOMIC_ACQUIRE) && pf_monotonic_ns() < until) __asm__ volatile("pause");
    if (!__atomic_load_n(&ap_started, __ATOMIC_ACQUIRE)) {
        STORE(&shared->slot_state[k], SLOT_STOPPED);
        return -5;
    }
    say_machine("slot %lld started generation %lld\n", k, g->generation);
    return 0;
}

static void answer(int k, uint32_t id, int32_t status, const void *body, size_t n) {
    Box *b = &shared->box[k];
    if (LOAD(&shared->slot_state[k]) != SLOT_RUNNING) return;
    uint64_t head = b->ans_head;
    if (head - LOAD(&b->ans_tail) >= BOX_ENTRIES) return;   /* it does not read: the request times out */
    Mail *m = &b->ans[head % BOX_ENTRIES];
    m->id = id;
    amae_memcpy(m->bytes, &status, 4);
    if (n > BOX_BYTES - 4) n = 0;
    if (n) amae_memcpy(m->bytes + 4, body, n);
    m->len = (uint32_t)(4 + n);
    STORE(&b->ans_head, head + 1);
    send_ipi((uint32_t)LOAD(&shared->inst[k].apic), VEC_LETTER);
}

static void serve(int k, const Mail *m) {
    AmaeMachineCommand c;
    uint32_t one = 1;
    if (!amae_machine_command((const char *)m->bytes, m->len, &c)) { answer(k, m->id, -22, NULL, 0); return; }
    switch (c.op) {
    case AMAE_MC_LINEAGE: {
        Record *r = NULL;
        /* record c.index, or the newest for -1 (LINEAGE_HEAD) */
        if (c.index < 0 && shared->nrecords) r = &shared->record[shared->nrecords - 1];
        else if (c.index >= 0 && (uint64_t)c.index < shared->nrecords) r = &shared->record[c.index];
        if (!r) answer(k, m->id, -2, NULL, 0);
        else answer(k, m->id, 0, r->json, r->len);
        return;
    }
    case AMAE_MC_RECORD: {
        char json[RECORD_MAX];
        if (c.nfields + 2 > sizeof json) { answer(k, m->id, -22, NULL, 0); return; }
        json[0] = '{';
        amae_memcpy(json + 1, c.fields, c.nfields);
        json[c.nfields + 1] = '}';
        uint32_t index = 0;
        int status = append(json, c.nfields + 2, &index);
        answer(k, m->id, status, status ? NULL : &index, status ? 0 : 4);
        return;
    }
    case AMAE_MC_STOP:
        if (c.slot < 0 || c.slot >= slots) { answer(k, m->id, -22, NULL, 0); return; }
        if (c.slot == k) { stop_slot(k); return; }
        stop_slot((int)c.slot);
        answer(k, m->id, 0, &one, 4);
        return;
    default: {
        if (c.slot < 0 || c.slot >= slots) { answer(k, m->id, -22, NULL, 0); return; }
        Record *g = generation_record(c.gen);
        if (!g) { answer(k, m->id, -2, NULL, 0); return; }
        if (g->slot != c.slot) { answer(k, m->id, -1, NULL, 0); return; }
        if (c.slot == k) { start_slot(k, g); return; }
        int status = start_slot((int)c.slot, g);
        answer(k, m->id, status, status ? NULL : &one, status ? 0 : 4);
        return;
    }
    }
}

static _Noreturn void supervise(void) {
    for (;;) {
        int running = 0;
        for (int k = 0; k < slots; k++) {
            Box *b = &shared->box[k];
            while (LOAD(&shared->slot_state[k]) == SLOT_RUNNING && b->req_tail != LOAD(&b->req_head)) {
                Mail m = b->req[b->req_tail % BOX_ENTRIES];
                STORE(&b->req_tail, b->req_tail + 1);
                serve(k, &m);
            }
            if (LOAD(&shared->slot_state[k]) == SLOT_RUNNING) running = 1;
        }
        if (!running) {
            /* the lineage as it stands, one `lineage: ` line per record */
            for (uint64_t i = 0; i < shared->nrecords; i++) {
                static char line[RECORD_MAX + 16];
                Record *r = &shared->record[i];
                int n = amae_snprintf(line, sizeof line, "lineage: %.*s\n", (int)r->len, r->json);
                bare_log_line(line, (size_t)n);
            }
            __asm__ volatile("outl %0,%1" :: "a"(0), "Nd"((uint16_t)0xf4));
        }
        bare_wait(pf_monotonic_ns() + 1000000);
    }
}

/* amae.images and amae.genesis: comma-separated names. */
static int names(const char *list, const char **out, size_t *len, int cap) {
    int n = 0;
    while (list && *list && n < cap) {
        const char *comma = amae_strchr(list, ',');
        size_t k = comma ? (size_t)(comma - list) : amae_strlen(list);
        out[n] = list;
        len[n] = k;
        n++;
        list = comma ? comma + 1 : NULL;
    }
    return n;
}

static _Noreturn void machine_boot(int linked, uint64_t end) {
    const char *gnames[MAX_INSTANCES];
    size_t glen[MAX_INSTANCES];
    nimages = names(pf_env("amae.images"), image_name, image_len, MAX_INSTANCES);
    int ngenesis = names(pf_env("amae.genesis"), gnames, glen, MAX_INSTANCES);
    if (slots < 1 || slots >= MAX_INSTANCES || nimages != linked || ngenesis != slots) {
        pf_write(2, "amae: amae.slots needs one CPU more than slots, an image name per linked program and a genesis per slot\n",
                 sizeof "amae: amae.slots needs one CPU more than slots, an image name per linked program and a genesis per slot\n" - 1);
        bare_exit(64);
    }
    for (int i = 0; i < linked; i++) programs_linked[i] = programs[i];
    amae_memset(shared, 0, sizeof *shared);
    shared->count = (uint64_t)slots;
    uintptr_t base = MACHINE_BASE + MACHINE_SIZE;
    heap_size = (size_t)((end - base) / (uint64_t)slots) & ~(size_t)4095;
    for (int k = 0; k < slots; k++) heap_at[k] = base + (uintptr_t)k * heap_size;
    amae_memcpy((void *)0x8000, ap_trampoline, (size_t)(ap_trampoline_end - ap_trampoline));
    for (int k = 0; k < slots; k++) {
        int img = image_of(gnames[k], glen[k]);
        if (img < 0) { pf_write(2, "amae: amae.genesis names an image that is not linked\n", sizeof "amae: amae.genesis names an image that is not linked\n" - 1); bare_exit(64); }
        stack_pt[(k + 1) * (STACK_STRIDE >> 12)] = 0;
        __asm__ volatile("invlpg (%0)" :: "r"((uintptr_t)(0x800000u + (uintptr_t)(k + 1) * STACK_STRIDE)) : "memory");
        genesis(k, img);
    }
    me = MAX_INSTANCES - 1;     /* the boot CPU's own lines and state */
    bare_instances = slots;
    for (int k = 0; k < slots; k++)
        if (start_slot(k, &shared->record[k])) {
            pf_write(2, "amae: a CPU did not start; boot QEMU with -smp one more than amae.slots\n",
                     sizeof "amae: a CPU did not start; boot QEMU with -smp one more than amae.slots\n" - 1);
            bare_exit(70);
        }
    supervise();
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
    const char *machine_slots = pf_env("amae.slots");
    if (machine_slots && *machine_slots) {
        slots = (int)amae_strtoll(machine_slots, NULL, 10);
        tls_enter(MAX_INSTANCES - 1);
        machine_boot(several, end);
    }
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
/* The world `hear world` hears: source 0, fed through bare_world_read (io.h)
 * in an image of one instance; with several instances or slots there is
 * none, and the world is silent from the start. */
void pf_start(World *w, int argc, char **argv) {
    (void)argc; (void)argv;
    if (bare_instances > 1 || slots) return;
    w->src = oom(pf_alloc(sizeof(Source)));
    amae_memset(w->src, 0, sizeof(Source));
    w->nsrc = w->capsrc = 1;
    world_open = 1;
}
void pf_end_world(World *w) { (void)w; }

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
