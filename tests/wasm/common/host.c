/* The engine-independent part of Amae's reference wasm hosts.
 *
 * One process runs one instance. The host loads a module, checks that it
 * offers exactly the Amae interface, feeds it events encoded as in the
 * operating system's contract (shared/spec.md section 6, struct layouts in
 * selfos.h), answers its imports, writes streams 1 and 2 to stdout and
 * stderr, and exits with the program's own code.
 *
 * Program mode:  host [options] MODULE.wasm [ARG...]
 * Engine modes:  host --version
 *                host --stack-size N --func EXPORT MODULE.wasm [INT...]
 *                host --script MODULE.wasm   (commands on stdin, for .wast)
 *
 * Events go to the module one per amae_step in the normative order of
 * spec.md section 6: the start first and alone; then answers, letters,
 * space, presence, due timers, and continue last; within one kind the
 * oldest first (answers and letters in arrival order, presence by instance
 * ID, timers by the earliest deadline).
 *
 * With --world=FILE (- for standard input) the host is the world the
 * program hears with `hear world`: it hands the file's bytes over as world
 * events (runtime/wasm/events.h) and then ends the world, after presence and
 * before due timers. Without it the host sends no world event, and a soul
 * that hears the world waits for it.
 *
 * With --machine=SOCKET --instance=N the instance joins others through a
 * broker on a Unix socket (tests/wasm/broker.py), which carries letters,
 * space and presence between host processes (design 6.4). A letter counts
 * against the ring to its peer until the peer's host has delivered it; past
 * MACHINE_RING letters letter_send returns 0 and a space event follows when
 * one is delivered. A watchdog thread tells the broker when one call of
 * amae_step has lasted longer than the absence period, so the others hear
 * of the absence while the call still runs.
 *
 * The broker also plays the machine's kernel (design 6.5): lineage_read,
 * lineage_write, slot_stop and slot_start go to it and its answers come back
 * as answer events. With --slot instead of a module the host is one slot of
 * that machine: it runs whichever generation the broker starts in it,
 * swapping the module when the broker stops the slot and starts another, and
 * exits with the last program's code when the broker closes. Without a
 * broker every request is answered -38, there being no lineage.
 *
 * Exit codes of the host itself: 64 usage, 70 a fault of the module (a trap
 * other than out of memory, an error code from amae_step, an interface
 * mismatch), 71 a failure of the host (files). A start that fails exits 1:
 * the host refuses a memory limit below the module's initial pages, and the
 * module answers a start of an interface version it does not know with 4. */
#define _GNU_SOURCE
#include <errno.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <time.h>
#include <unistd.h>
#include <poll.h>
#include <pthread.h>
#include <sys/socket.h>
#include <sys/un.h>
#include "engine.h"
#include "selfos.h"

#define EXIT_USAGE 64
#define EXIT_FAULT 70
#define EXIT_HOST 71
#define QUEUE ((unsigned)SO_MODULE_QUEUE)
#define PAGE 65536u
/* The largest memory one snapshot slot can carry (spec.md section 7). */
#define TRANSPORT_PAGES ((uint32_t)((SO_SNAPSHOT_SLOT_SIZE - sizeof(struct so_snapshot) - sizeof(struct so_module_debt)) / PAGE))
#define STACK_BYTES 262144u
#define DEFAULT_ABSENCE_NS UINT64_C(2000000000)
#define JOURNAL_MAGIC "AMAEJRN1"
/* spec.md section 6 names 4 from self-modifying-os 8f3ed95 on; the copied
 * selfos.h predates it. */
#ifndef SO_AMAE_UNSUPPORTED_VERSION
#define SO_AMAE_UNSUPPORTED_VERSION 0x4ULL
#endif

const char *const host_import_names[7] = {
    "letter_send", "timer_set", "lineage_read", "lineage_write", "slot_stop", "slot_start", "console"};
const char *const host_import_types[7] = {
    "i(iiii)", "i(I)", "i(ii)", "i(iii)", "i(ii)", "i(iii)", "v(iii)"};

static void say(int fd, const void *p, size_t n)
{
    const char *s = p;
    while (n) {
        ssize_t w = write(fd, s, n);
        if (w < 0) { if (errno == EINTR) continue; return; }
        s += w; n -= (size_t)w;
    }
}

static _Noreturn void fail(int code, const char *format, ...)
{
    char text[1024];
    va_list args;
    va_start(args, format);
    int n = vsnprintf(text, sizeof text, format, args);
    va_end(args);
    if (n < 0) n = 0;
    if ((size_t)n >= sizeof text - 1) n = sizeof text - 2;
    text[n++] = '\n';
    say(2, text, (size_t)n);
    exit(code);
}

static uint64_t fnv1a(const void *bytes, size_t n, uint64_t hash)
{
    const uint8_t *p = bytes;
    while (n--) hash = (hash ^ *p++) * UINT64_C(1099511628211);
    return hash;
}
#define FNV_START UINT64_C(14695981039346656037)

static uint8_t *read_file(const char *path, size_t *size)
{
    FILE *f = fopen(path, "rb");
    if (!f) fail(EXIT_HOST, "amae-host: cannot open %s: %s", path, strerror(errno));
    size_t cap = 1 << 16, n = 0;
    uint8_t *buffer = malloc(cap);
    for (;;) {
        if (!buffer) fail(EXIT_HOST, "amae-host: out of host memory");
        n += fread(buffer + n, 1, cap - n, f);
        if (n < cap) break;
        cap *= 2;
        buffer = realloc(buffer, cap);
    }
    if (ferror(f)) fail(EXIT_HOST, "amae-host: cannot read %s", path);
    fclose(f);
    *size = n;
    return buffer;
}

static void write_file(const char *path, const void *a, size_t an, const void *b, size_t bn,
                       const void *c, size_t cn)
{
    char temporary[4096];
    snprintf(temporary, sizeof temporary, "%s.part", path);
    FILE *f = fopen(temporary, "wb");
    if (!f || fwrite(a, 1, an, f) != an || fwrite(b, 1, bn, f) != bn ||
        fwrite(c, 1, cn, f) != cn || fclose(f) || rename(temporary, path))
        fail(EXIT_HOST, "amae-host: cannot write %s: %s", path, strerror(errno));
}

/* ---- The module's binary: initial memory and the interface contract ---- */

struct reader { const uint8_t *p, *end; int bad; };

static uint32_t leb(struct reader *r)
{
    uint32_t value = 0;
    for (unsigned shift = 0; shift < 35; shift += 7) {
        if (r->p >= r->end) { r->bad = 1; return 0; }
        uint8_t byte = *r->p++;
        value |= (uint32_t)(byte & 127) << shift;
        if (!(byte & 128)) return value;
    }
    r->bad = 1;
    return 0;
}

static uint8_t byte(struct reader *r)
{
    if (r->p >= r->end) { r->bad = 1; return 0; }
    return *r->p++;
}

static int name_is(struct reader *r, const char *expected, char *copy, size_t copy_size)
{
    uint32_t n = leb(r);
    if (r->bad || (size_t)(r->end - r->p) < n) { r->bad = 1; return 0; }
    int same = strlen(expected) == n && !memcmp(r->p, expected, n);
    if (copy) {
        size_t m = n < copy_size - 1 ? n : copy_size - 1;
        memcpy(copy, r->p, m);
        copy[m] = 0;
    }
    r->p += n;
    return same;
}

struct module_info {
    uint32_t initial_pages;
    char problem[256];
};

/* The kernels refuse a module whose imports and exports differ from the
 * contract before running it; so does the reference host. */
static void inspect(const uint8_t *bytes, size_t length, struct module_info *info)
{
    static char types[256][24];
    unsigned ntypes = 0, imported_functions = 0, defined = 0, seen_imports = 0, seen_exports = 0;
    static uint32_t function_type[65536];
    int memories = 0;
    struct reader r = {bytes, bytes + length, 0};
    memset(info, 0, sizeof *info);
#define PROBLEM(...) do { snprintf(info->problem, sizeof info->problem, __VA_ARGS__); return; } while (0)
    if (length < 8 || memcmp(bytes, "\0asm\1\0\0\0", 8)) PROBLEM("not a WebAssembly 1.0 binary");
    r.p += 8;
    while (r.p < r.end && !r.bad) {
        uint8_t id = byte(&r);
        uint32_t size = leb(&r);
        if (r.bad || (size_t)(r.end - r.p) < size) PROBLEM("truncated section");
        struct reader s = {r.p, r.p + size, 0};
        r.p += size;
        if (id == 1) {
            uint32_t n = leb(&s);
            for (uint32_t i = 0; i < n && !s.bad; i++) {
                if (byte(&s) != 0x60) PROBLEM("unexpected type form");
                char text[24];
                size_t k = 0;
                uint32_t params = leb(&s);
                char p[16];
                if (params >= sizeof p) PROBLEM("too many parameters");
                for (uint32_t j = 0; j < params; j++) {
                    uint8_t t = byte(&s);
                    p[j] = t == 0x7f ? 'i' : t == 0x7e ? 'I' : t == 0x7d ? 'f' : t == 0x7c ? 'F' : '?';
                }
                uint32_t results = leb(&s);
                char result = 'v';
                if (results > 1) result = '*';
                for (uint32_t j = 0; j < results; j++) {
                    uint8_t t = byte(&s);
                    if (results == 1) result = t == 0x7f ? 'i' : t == 0x7e ? 'I' : t == 0x7d ? 'f' : t == 0x7c ? 'F' : '?';
                }
                text[k++] = result;
                text[k++] = '(';
                for (uint32_t j = 0; j < params; j++) text[k++] = p[j];
                text[k++] = ')';
                text[k] = 0;
                if (ntypes < 256) strcpy(types[ntypes], text);
                ntypes++;
            }
        } else if (id == 2) {
            uint32_t n = leb(&s);
            for (uint32_t i = 0; i < n && !s.bad; i++) {
                char module[64], field[64];
                name_is(&s, "", module, sizeof module);
                name_is(&s, "", field, sizeof field);
                uint8_t kind = byte(&s);
                if (strcmp(module, "amae") || kind != 0)
                    PROBLEM("import %s.%s is not a function of the module amae", module, field);
                uint32_t type = leb(&s);
                unsigned op = 0;
                while (op < 7 && strcmp(field, host_import_names[op])) op++;
                if (op == 7) PROBLEM("unknown import amae.%s", field);
                if (seen_imports & (1u << op)) PROBLEM("duplicate import amae.%s", field);
                seen_imports |= 1u << op;
                if (type >= ntypes || type >= 256 || strcmp(types[type], host_import_types[op]))
                    PROBLEM("import amae.%s has type %s, expected %s", field,
                            type < ntypes && type < 256 ? types[type] : "?", host_import_types[op]);
                imported_functions++;
            }
        } else if (id == 3) {
            uint32_t n = leb(&s);
            for (uint32_t i = 0; i < n && !s.bad; i++) {
                uint32_t t = leb(&s);
                if (imported_functions + defined < 65536) function_type[imported_functions + defined] = t;
                defined++;
            }
        } else if (id == 5) {
            uint32_t n = leb(&s);
            memories += (int)n;
            if (n == 1) {
                uint8_t flags = byte(&s);
                info->initial_pages = leb(&s);
                if (flags & 1) (void)leb(&s);
            }
        } else if (id == 7) {
            uint32_t n = leb(&s);
            const char *names[4] = {"memory", "amae_init", "amae_alloc", "amae_step"};
            const char *want[4] = {0, "i()", "i(i)", "i(ii)"};
            for (uint32_t i = 0; i < n && !s.bad; i++) {
                char field[64];
                name_is(&s, "", field, sizeof field);
                uint8_t kind = byte(&s);
                uint32_t index = leb(&s);
                unsigned which = 0;
                while (which < 4 && strcmp(field, names[which])) which++;
                if (which == 4) PROBLEM("unexpected export %s", field);
                if (seen_exports & (1u << which)) PROBLEM("duplicate export %s", field);
                seen_exports |= 1u << which;
                if (which == 0) {
                    if (kind != 2 || index != 0) PROBLEM("export memory is not memory 0");
                } else {
                    if (kind != 0 || index >= 65536 || index < imported_functions ||
                        index >= imported_functions + defined)
                        PROBLEM("export %s is not a defined function", field);
                    uint32_t t = function_type[index];
                    if (t >= ntypes || t >= 256 || strcmp(types[t], want[which]))
                        PROBLEM("export %s has type %s, expected %s", field,
                                t < ntypes && t < 256 ? types[t] : "?", want[which]);
                }
            }
        }
        if (s.bad) PROBLEM("malformed section %u", id);
    }
    if (r.bad) PROBLEM("malformed module");
    if (memories != 1) PROBLEM("the module must define exactly one memory");
    if (seen_imports != 0x7f) PROBLEM("the module must import all seven functions of amae");
    if (seen_exports != 0xf) PROBLEM("the module must export memory, amae_init, amae_alloc and amae_step");
#undef PROBLEM
}

/* ---- Instance state ---- */

static struct so_module_debt debt;
static struct {
    uint32_t limit_pages, engine_pages, budget, interface_version, runs;
    uint64_t absence_ns, seed, wall_ns;
    int seed_given, wall_given, jitter;
    uint32_t letter_full;
    const char *machine;        /* the broker's socket */
    uint32_t instance;
    uint32_t drain;             /* --no-drain=N: after N letters, none is ever delivered */
    int no_drain;
    uint32_t hears;             /* the peers this host hears now; presence_mask holds what the module was told */
    const char *journal_out, *journal_in, *snapshot_out, *snapshot_in, *letters_out, *steps_out, *engine_id;
    const char *module_path;
    const char *world;          /* --world: the file the world says */
    int slot;                   /* --slot: a slot of the broker's machine */
    int last_code;              /* the code the slot's last program ended with */
} config = {.limit_pages = TRANSPORT_PAGES, .budget = (uint32_t)SO_AMAE_DEFAULT_BUDGET,
            .interface_version = (uint32_t)SO_AMAE_INTERFACE_VERSION, .absence_ns = DEFAULT_ABSENCE_NS};

static int program_mode;
static int oom_armed;           /* the last import was console(2, "...amae: out of memory\n") */
static struct { uint32_t peer, refused; } refusals[64];
static unsigned nrefusals;
static FILE *journal_out, *journal_in, *letters_out, *steps_out;
static uint32_t steps;
static uint64_t module_id, run_id;

/* ---- The broker between instances ---- */

#define MACHINE_RING 64u
enum { FRAME_HELLO = 1, FRAME_LETTER, FRAME_PRESENCE, FRAME_CONSUMED, FRAME_STUCK, FRAME_RESET,
       FRAME_MACHINE, FRAME_ANSWER, FRAME_STOP, FRAME_START, FRAME_EXITED };
/* Answers of the machine not yet delivered, and what the broker asked of
 * this slot: stop the module, start a generation. */
#define ANSWER_MAX (SO_LETTER_MAX_PAYLOAD + 8)
struct answer { uint32_t id, length; uint8_t bytes[ANSWER_MAX]; };
static struct answer *answers;
static size_t answer_count, answer_capacity;
static int stop_requested, start_requested;
static uint32_t start_generation;
static char start_module[4096];
static int broker = -1;
static pthread_mutex_t broker_lock = PTHREAD_MUTEX_INITIALIZER;
static uint32_t in_flight[32];
static uint64_t call_started;   /* nonzero while amae_step runs */
static struct so_module_letter *backlog;   /* letters from the broker beyond the module's queue */
static size_t backlog_count, backlog_capacity;

static void frame_send(uint8_t type, uint32_t a, const void *payload, uint32_t n)
{
    uint8_t head[9];
    uint32_t length = 5 + n;
    memcpy(head, &length, 4);
    head[4] = type;
    memcpy(head + 5, &a, 4);
    pthread_mutex_lock(&broker_lock);
    say(broker, head, sizeof head);
    if (n) say(broker, payload, n);
    pthread_mutex_unlock(&broker_lock);
}

static int read_all(int fd, void *p, size_t n)
{
    uint8_t *b = p;
    while (n) {
        ssize_t got = read(fd, b, n);
        if (got < 0 && errno == EINTR) continue;
        if (got <= 0) return 0;
        b += got;
        n -= (size_t)got;
    }
    return 1;
}

static uint64_t monotonic_ns(void);

static void *watchdog(void *arg)
{
    (void)arg;
    int told = 0;
    for (;;) {
        struct timespec pause = {0, 10000000};
        nanosleep(&pause, NULL);
        uint64_t began = __atomic_load_n(&call_started, __ATOMIC_ACQUIRE);
        int stuck = began && monotonic_ns() - began > config.absence_ns;
        if (stuck != told) {
            told = stuck;
            frame_send(FRAME_STUCK, (uint32_t)stuck, NULL, 0);
        }
    }
    return NULL;
}

static void machine_join(void)
{
    struct sockaddr_un address = {.sun_family = AF_UNIX};
    if (strlen(config.machine) >= sizeof address.sun_path) fail(EXIT_USAGE, "amae-host: the machine's socket path is too long");
    strcpy(address.sun_path, config.machine);
    broker = socket(AF_UNIX, SOCK_STREAM, 0);
    if (broker < 0 || connect(broker, (struct sockaddr *)&address, sizeof address) < 0)
        fail(EXIT_HOST, "amae-host: cannot reach the machine at %s", config.machine);
    frame_send(FRAME_HELLO, config.instance, NULL, 0);
    pthread_t thread;
    if (pthread_create(&thread, NULL, watchdog, NULL)) fail(EXIT_HOST, "amae-host: no watchdog");
    pthread_detach(thread);
}

/* One frame from the broker into the host's queues; 0 when it closed. */
static int machine_frame(void)
{
    uint32_t length;
    uint8_t head[5];
    static uint8_t payload[ANSWER_MAX];
    if (!read_all(broker, &length, 4) || length < 5 || length > 5 + ANSWER_MAX || !read_all(broker, head, 5))
        return 0;
    uint32_t a, n = length - 5;
    memcpy(&a, head + 1, 4);
    if (n && !read_all(broker, payload, n)) return 0;
    switch (head[0]) {
    case FRAME_ANSWER:
        if (answer_count == answer_capacity) {
            answer_capacity = answer_capacity ? answer_capacity * 2 : 8;
            answers = realloc(answers, answer_capacity * sizeof *answers);
            if (!answers) fail(EXIT_HOST, "amae-host: out of host memory");
        }
        answers[answer_count].id = a;
        answers[answer_count].length = n;
        memcpy(answers[answer_count].bytes, payload, n);
        answer_count++;
        break;
    case FRAME_STOP:
        stop_requested = 1;
        start_requested = 0;
        break;
    case FRAME_START:
        if (n < 5 || n - 4 >= sizeof start_module) break;
        memcpy(&start_generation, payload, 4);
        memcpy(start_module, payload + 4, n - 4);
        start_module[n - 4] = 0;
        start_requested = 1;
        break;
    case FRAME_LETTER:
        if (n > SO_LETTER_MAX_PAYLOAD) break;
        if (config.no_drain && !config.drain) break;
        if (config.no_drain) config.drain--;
        if (backlog_count == backlog_capacity) {
            backlog_capacity = backlog_capacity ? backlog_capacity * 2 : 64;
            backlog = realloc(backlog, backlog_capacity * sizeof *backlog);
            if (!backlog) fail(EXIT_HOST, "amae-host: out of host memory");
        }
        backlog[backlog_count] = (struct so_module_letter){.peer = a, .kind = SO_LETTER_KIND_PROTOCOL, .length = n};
        memcpy(backlog[backlog_count].bytes, payload, n);
        backlog_count++;
        break;
    case FRAME_PRESENCE:
        if (a < 32) {
            if (n && payload[0]) config.hears |= 1u << a;
            else config.hears &= ~(1u << a);
        }
        break;
    case FRAME_CONSUMED:
        if (a < 32 && in_flight[a]) in_flight[a]--;
        break;
    case FRAME_RESET:
        if (a < 32) in_flight[a] = 0;
        break;
    }
    return 1;
}

/* Take what the broker has sent, waiting at most timeout_ms (-1: until
 * something comes), and move the backlog into the module's queue. */
static void machine_poll(int timeout_ms)
{
    if (broker < 0) return;
    for (;;) {
        struct pollfd p = {broker, POLLIN, 0};
        int r = poll(&p, 1, timeout_ms);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) break;
        if (!machine_frame()) {
            if (config.slot) exit(config.last_code);    /* the machine has ended */
            fail(EXIT_HOST, "amae-host: the machine went away");
        }
        timeout_ms = 0;
    }
    size_t moved = 0;
    while (moved < backlog_count && debt.in_count < QUEUE) debt.incoming[debt.in_count++] = backlog[moved++];
    if (moved) {
        backlog_count -= moved;
        memmove(backlog, backlog + moved, backlog_count * sizeof *backlog);
    }
}

static uint8_t *memory_range(uint32_t p, uint32_t n)
{
    uint32_t size = 0;
    uint8_t *memory = engine_memory(&size);
    return memory && p <= size && n <= size - p ? memory + p : NULL;
}

static uint32_t refused_so_far(uint32_t peer)
{
    for (unsigned i = 0; i < nrefusals; i++)
        if (refusals[i].peer == peer) return refusals[i].refused++;
    if (nrefusals < sizeof refusals / sizeof refusals[0]) {
        refusals[nrefusals].peer = peer;
        refusals[nrefusals].refused = 1;
        nrefusals++;
    }
    return 0;
}

/* Accepted requests stay host debt until their answer step succeeds
 * (spec.md section 6); every import returns at once. */
int32_t host_import(unsigned op, uint64_t a, uint32_t b, uint32_t c, uint32_t d)
{
    if (!program_mode) return -(int32_t)SO_AMAE_ENOSYS;
    struct so_module_debt *s = &debt;
    int oom = 0;
    int32_t result = -(int32_t)SO_AMAE_ENOSYS;
    if (op == 0) {
        uint8_t *p = memory_range(c, d);
        if (b != SO_LETTER_KIND_PROTOCOL || d > SO_LETTER_MAX_PAYLOAD) result = -(int32_t)SO_AMAE_EINVAL;
        else if (!p) result = -(int32_t)SO_AMAE_EINVAL;
        else if (s->out_count == QUEUE || refused_so_far((uint32_t)a) < config.letter_full
                 || (broker >= 0 && a < 32 && in_flight[a] >= MACHINE_RING)) {
            s->blocked_peer = (uint32_t)a;
            s->blocked = 1;
            result = 0;
        } else {
            struct so_module_letter *letter = &s->outgoing[s->out_count++];
            letter->peer = (uint32_t)a;
            letter->kind = b;
            letter->length = d;
            memcpy(letter->bytes, p, d);
            result = 1;
        }
    } else if (op == 1) {
        result = 0;
        unsigned i = 0;
        while (i < s->timer_count && s->timers[i] != a) i++;
        if (i == s->timer_count) {
            if (s->timer_count == QUEUE) result = -(int32_t)SO_AMAE_EAGAIN;
            else s->timers[s->timer_count++] = a;
        }
    } else if (op >= 2 && op <= 5) {
        result = 0;
        if (op == 3 && !memory_range(b, c)) result = -(int32_t)SO_AMAE_EINVAL;
        else if (s->request_count == QUEUE) result = -(int32_t)SO_AMAE_EAGAIN;
        if (op == 3 && c > SO_LETTER_MAX_PAYLOAD - 12) result = -(int32_t)SO_AMAE_EINVAL;
        for (unsigned i = 0; !result && i < s->request_count; i++)
            if (s->requests[i].id == (uint32_t)a) result = -(int32_t)SO_AMAE_EINVAL;
        if (!result) s->requests[s->request_count++] = (struct so_module_request){(uint32_t)a, op, b};
        if (!result && broker >= 0) {
            /* the broker plays the kernel: the request, with a record's
             * bytes read now, as the call returns at once */
            uint8_t request[SO_LETTER_MAX_PAYLOAD];
            uint32_t words[3] = {op, b, c};
            uint32_t m = 12;
            memcpy(request, words, 12);
            if (op == 3) { memcpy(request + 12, memory_range(b, c), c); m += c; }
            frame_send(FRAME_MACHINE, (uint32_t)a, request, m);
        }
    } else if (op == 6) {
        uint8_t *p = memory_range(b, c);
        result = 0;
        if (p && a >= 1 && a <= 3) {
            /* Stream 3, the log, goes where hosted sends it: stderr. */
            say(a == 1 ? 1 : 2, p, c);
            static const char line[] = "amae: out of memory\n";
            oom = a == 2 && c >= sizeof line - 1 && !memcmp(p + c - (sizeof line - 1), line, sizeof line - 1);
        }
    }
    oom_armed = oom;
    return result;
}

/* ---- Events ---- */

static uint64_t monotonic_ns(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}

static uint64_t now_ns(void)
{
    if (config.jitter) {
        uint32_t r = 0;
        if (getrandom(&r, sizeof r, 0) != sizeof r) r = 0;
        struct timespec pause = {0, (long)(r % 2000000u)};
        nanosleep(&pause, NULL);
    }
    uint64_t t = monotonic_ns();
    return t < debt.now ? debt.now : t;
}

struct event { uint8_t *bytes; uint32_t length, capacity; };

static void put(struct event *e, const void *p, uint32_t n)
{
    if (e->length + n + 4 > e->capacity) {
        e->capacity = (e->length + n + 4) * 2 + 64;
        e->bytes = realloc(e->bytes, e->capacity);
        if (!e->bytes) fail(EXIT_HOST, "amae-host: out of host memory");
    }
    memcpy(e->bytes + e->length, p, n);
    e->length += n;
}

static void put_string(struct event *e, const char *s, size_t n)
{
    uint32_t length = (uint32_t)n;
    static const uint8_t zero[4];
    put(e, &length, 4);
    put(e, s, length);
    put(e, zero, (4 - length % 4) % 4);
}

static void header(struct event *e, uint32_t kind, uint64_t time_ns)
{
    struct so_event h = {kind, 0, time_ns};
    e->length = 0;
    put(e, &h, sizeof h);
}

static void start_event(struct event *e, uint64_t time_ns, int argc, char **argv,
                        int envc, char **envv)
{
    header(e, SO_EVENT_START, time_ns);
    struct so_event_start_prefix prefix = {config.interface_version, (uint32_t)argc};
    put(e, &prefix, sizeof prefix);
    for (int i = 0; i < argc; i++) put_string(e, argv[i], strlen(argv[i]));
    struct so_event_start_tail tail = {config.runs, config.budget, config.limit_pages,
                                       config.absence_ns, config.seed, config.wall_ns, (uint32_t)envc};
    put(e, &tail, sizeof tail);
    for (int i = 0; i < envc; i++) {
        const char *eq = strchr(envv[i], '=');
        put_string(e, envv[i], (size_t)(eq - envv[i]));
        put_string(e, eq + 1, strlen(eq + 1));
    }
}

/* The debt an event settles is removed only after its step succeeded. */
static void settle(const uint8_t *event, uint32_t length)
{
    struct so_event h;
    struct so_module_debt *s = &debt;
    memcpy(&h, event, sizeof h);
    if (h.kind == SO_EVENT_ANSWER && length >= 24) {
        uint32_t id;
        memcpy(&id, event + 16, 4);
        for (unsigned i = 0; i < s->request_count; i++)
            if (s->requests[i].id == id) {
                s->request_count--;
                memmove(s->requests + i, s->requests + i + 1, (s->request_count - i) * sizeof s->requests[0]);
                break;
            }
    } else if (h.kind == SO_EVENT_TIMER && length >= 24) {
        uint64_t deadline;
        memcpy(&deadline, event + 16, 8);
        for (unsigned i = 0; i < s->timer_count; i++)
            if (s->timers[i] == deadline) {
                s->timer_count--;
                memmove(s->timers + i, s->timers + i + 1, (s->timer_count - i) * sizeof s->timers[0]);
                break;
            }
    } else if (h.kind == SO_EVENT_LETTER && s->in_count) {
        if (broker >= 0) frame_send(FRAME_CONSUMED, s->incoming[0].peer, NULL, 0);
        s->in_count--;
        memmove(s->incoming, s->incoming + 1, s->in_count * sizeof s->incoming[0]);
    } else if (h.kind == SO_EVENT_PRESENCE && length >= 24) {
        struct so_event_presence presence;
        memcpy(&presence, event + 16, sizeof presence);
        if (presence.instance < 32) {
            if (presence.state) s->presence_mask |= 1u << presence.instance;
            else s->presence_mask &= ~(1u << presence.instance);
        }
    }
    s->now = h.time_ns;
}

static void trap_exit(const char *message)
{
    /* The runtime wrote its out-of-memory line and executed unreachable:
     * the program ends with code 1, as on hosted. Any other trap is a
     * fault of the module. */
    if (oom_armed) exit(1);
    fail(EXIT_FAULT, "amae-host: the module trapped: %s", message);
}

static uint32_t call_i32(const char *name, unsigned argc, const uint64_t *args)
{
    unsigned retc = 0;
    uint64_t rets[ENGINE_MAX_VALUES];
    char trap[512] = "";
    oom_armed = 0;
    int status = engine_call(name, argc, args, &retc, rets, trap, sizeof trap);
    if (status < 0) fail(EXIT_FAULT, "amae-host: the module has no export %s", name);
    if (status > 0) trap_exit(trap);
    if (retc != 1) fail(EXIT_FAULT, "amae-host: %s returned %u values", name, retc);
    return (uint32_t)rets[0];
}

static uint32_t deliver(const uint8_t *event, uint32_t length)
{
    uint64_t n = length;
    uint32_t ptr = call_i32("amae_alloc", 1, &n);
    uint8_t *p = memory_range(ptr, length);
    if (!p || (ptr & 3))
        fail(EXIT_FAULT, "amae-host: amae_alloc(%u) returned %u, outside memory or unaligned", length, ptr);
    memcpy(p, event, length);
    if (journal_out) {
        if (fwrite(&length, 4, 1, journal_out) != 1 || fwrite(event, 1, length, journal_out) != length ||
            fflush(journal_out))
            fail(EXIT_HOST, "amae-host: cannot write the journal");
    }
    /* A space event ends the block before the step: the step may send
     * again and be refused again, which must arm the next space event. */
    struct so_event h;
    memcpy(&h, event, sizeof h);
    if (h.kind == SO_EVENT_SPACE) debt.blocked = 0;
    uint64_t args[2] = {ptr, length};
    __atomic_store_n(&call_started, monotonic_ns(), __ATOMIC_RELEASE);
    uint32_t result = call_i32("amae_step", 2, args);
    __atomic_store_n(&call_started, 0, __ATOMIC_RELEASE);
    steps++;
    if (steps_out) {
        fprintf(steps_out, "%u %u\n", h.kind, result);
        fflush(steps_out);
    }
    if (h.kind == SO_EVENT_START && result == SO_AMAE_UNSUPPORTED_VERSION) {
        uint32_t version = 0;
        if (length >= 20) memcpy(&version, event + 16, 4);
        fail(1, "amae: the module does not speak interface version %u; the start failed", version);
    }
    if (result >= 2 && result < SO_AMAE_EXIT_BASE)
        fail(EXIT_FAULT, "amae-host: amae_step returned error %u%s", result,
             result == SO_AMAE_STACK_DRIFT ? " (stack drift)" : "");
    if (result > SO_AMAE_EXIT_BASE + 255)
        fail(EXIT_FAULT, "amae-host: amae_step returned %u, beyond 256 + 255", result);
    settle(event, length);
    debt.more = result == SO_AMAE_MORE;
    return result;
}

static void drain_letters(void)
{
    for (unsigned i = 0; i < debt.out_count; i++) {
        struct so_module_letter *l = &debt.outgoing[i];
        if (broker >= 0) {
            if (l->peer < 32) in_flight[l->peer]++;
            frame_send(FRAME_LETTER, l->peer, l->bytes, l->length);
        }
        if (!letters_out) continue;
        fprintf(letters_out, "to=%u kind=%u bytes=", l->peer, l->kind);
        for (uint32_t j = 0; j < l->length && j < SO_LETTER_MAX_PAYLOAD; j++) fprintf(letters_out, "%02x", l->bytes[j]);
        fprintf(letters_out, "\n");
        fflush(letters_out);
    }
    debt.out_count = 0;
}

/* ---- The world: what `hear world` hears (--world) ---- */

#define SO_EVENT_WORLD 64
#define SO_EVENT_WORLD_END 65
#define WORLD_PIECE 4096
static uint8_t *world_bytes;
static size_t world_length, world_sent;
static int world_open;

static void world_load(void)
{
    if (!config.world) return;
    world_bytes = read_file(strcmp(config.world, "-") ? config.world : "/dev/stdin", &world_length);
    world_open = 1;
}

/* The next piece of the world, or its end once everything is said. */
static int world_event(struct event *e, uint64_t now)
{
    if (!world_open) return 0;
    uint32_t source = 0;
    if (world_sent == world_length) {
        header(e, SO_EVENT_WORLD_END, now);
        put(e, &source, 4);
        world_open = 0;
        return 1;
    }
    size_t left = world_length - world_sent;
    uint32_t n = left < WORLD_PIECE ? (uint32_t)left : WORLD_PIECE;
    static const uint8_t zero[4];
    header(e, SO_EVENT_WORLD, now);
    put(e, &source, 4);
    put(e, &n, 4);
    put(e, world_bytes + world_sent, n);
    put(e, zero, (4 - n % 4) % 4);
    world_sent += n;
    return 1;
}

/* The next event from the host's own queues, or 0 when none can come, in
 * the normative order of spec.md section 6: answers, letters, space,
 * presence, due timers, continue. Due timers come after the other kinds, so
 * that a module that re-arms a short timer cannot starve its letters. */
static int next_event(struct event *e)
{
    struct so_module_debt *s = &debt;
    drain_letters();
    machine_poll(0);
    uint64_t now = now_ns();
    if (s->request_count && broker < 0) {
        header(e, SO_EVENT_ANSWER, now);
        struct so_event_answer answer = {s->requests[0].id, 4};
        int32_t status = -(int32_t)SO_AMAE_ENOSYS;
        put(e, &answer, sizeof answer);
        put(e, &status, 4);
        return 1;
    }
    if (answer_count) {
        /* in arrival order; an answer to nothing owed is the broker's mistake and dropped */
        struct answer *a = &answers[0];
        int owed = 0;
        for (unsigned i = 0; i < s->request_count; i++) if (s->requests[i].id == a->id) owed = 1;
        if (owed) {
            static const uint8_t zero[4];
            header(e, SO_EVENT_ANSWER, now);
            struct so_event_answer body = {a->id, a->length};
            put(e, &body, sizeof body);
            put(e, a->bytes, a->length);
            put(e, zero, (4 - a->length % 4) % 4);
        }
        answer_count--;
        memmove(answers, answers + 1, answer_count * sizeof *answers);
        if (owed) return 1;
        return next_event(e);
    }
    if (s->in_count) {
        struct so_module_letter *l = &s->incoming[0];
        header(e, SO_EVENT_LETTER, now);
        struct so_event_letter body = {l->peer, l->kind, l->length};
        put(e, &body, sizeof body);
        static const uint8_t zero[4];
        put(e, l->bytes, l->length);
        put(e, zero, (4 - l->length % 4) % 4);
        return 1;
    }
    if (s->blocked && s->out_count < QUEUE
        && (broker < 0 || s->blocked_peer >= 32 || in_flight[s->blocked_peer] < MACHINE_RING)) {
        header(e, SO_EVENT_SPACE, now);
        put(e, &s->blocked_peer, 4);
        return 1;
    }
    uint32_t changed = s->presence_mask ^ config.hears;
    if (changed) {
        uint32_t peer = 0;
        while (!(changed & (1u << peer))) peer++;
        struct so_event_presence presence = {peer, (config.hears >> peer) & 1};
        header(e, SO_EVENT_PRESENCE, now);
        put(e, &presence, sizeof presence);
        return 1;
    }
    if (world_event(e, now)) return 1;
    unsigned earliest = QUEUE;
    for (unsigned i = 0; i < s->timer_count; i++)
        if (earliest == QUEUE || s->timers[i] < s->timers[earliest]) earliest = i;
    if (earliest != QUEUE && s->timers[earliest] <= now) {
        header(e, SO_EVENT_TIMER, now);
        put(e, &s->timers[earliest], 8);
        return 1;
    }
    if (s->more) {
        header(e, SO_EVENT_CONTINUE, now);
        return 1;
    }
    if (broker >= 0) {
        /* wait for the broker or the earliest timer, whichever comes first */
        int ms = -1;
        if (earliest != QUEUE) {
            uint64_t deadline = s->timers[earliest];
            now = monotonic_ns();
            ms = deadline > now ? (int)((deadline - now + 999999) / 1000000) : 0;
        }
        machine_poll(ms);
        if (stop_requested || start_requested) return 0;
        return next_event(e);
    }
    if (earliest != QUEUE) {
        uint64_t deadline = s->timers[earliest];
        while ((now = monotonic_ns()) < deadline) {
            uint64_t wait = deadline - now;
            struct timespec pause = {(time_t)(wait / 1000000000u), (long)(wait % 1000000000u)};
            nanosleep(&pause, NULL);
        }
        header(e, SO_EVENT_TIMER, now_ns());
        put(e, &deadline, 8);
        return 1;
    }
    return 0;
}

static int journal_event(struct event *e)
{
    uint32_t length;
    if (fread(&length, 4, 1, journal_in) != 1) return 0;
    if (length < 16 || length > (1u << 24)) fail(EXIT_FAULT, "amae-host: damaged journal record");
    e->length = 0;
    if (e->capacity < length) {
        e->capacity = length;
        e->bytes = realloc(e->bytes, length);
        if (!e->bytes) fail(EXIT_HOST, "amae-host: out of host memory");
    }
    if (fread(e->bytes, 1, length, journal_in) != length) fail(EXIT_FAULT, "amae-host: truncated journal");
    e->length = length;
    return 1;
}

/* ---- Snapshots (spec.md section 7): so_snapshot, so_module_debt, memory ---- */

static void write_snapshot(uint32_t phase)
{
    uint32_t size = 0;
    uint8_t *memory = engine_memory(&size);
    if (!memory) fail(EXIT_FAULT, "amae-host: the module has no memory to snapshot");
    struct so_snapshot s;
    memset(&s, 0, sizeof s);
    s.magic = SO_SNAPSHOT_MAGIC;
    s.sequence = steps;
    s.run = run_id;
    s.source = strcmp(config.engine_id, "wasm3") ? SO_KERNEL_GRAPH : SO_KERNEL_TIME;
    s.target = s.source == SO_KERNEL_TIME ? SO_KERNEL_GRAPH : SO_KERNEL_TIME;
    s.steps = steps;
    s.limit = config.limit_pages;
    s.memory_bytes = size;
    s.debt_bytes = sizeof debt;
    s.phase = phase;
    s.launch_mode = 1;
    s.checksum = fnv1a(memory, size, fnv1a(&debt, sizeof debt, FNV_START));
    s.module_id = module_id;
    write_file(config.snapshot_out, &s, sizeof s, &debt, sizeof debt, memory, size);
}

static void restore_snapshot(void)
{
    size_t n;
    uint8_t *bytes = read_file(config.snapshot_in, &n);
    struct so_snapshot s;
    if (n < sizeof s + sizeof debt) fail(EXIT_FAULT, "amae-host: snapshot too short");
    memcpy(&s, bytes, sizeof s);
    if (s.magic != SO_SNAPSHOT_MAGIC || s.debt_bytes != sizeof debt || !s.memory_bytes ||
        s.memory_bytes % PAGE || n != sizeof s + s.debt_bytes + s.memory_bytes ||
        s.memory_bytes / PAGE > s.limit || s.limit > TRANSPORT_PAGES)
        fail(EXIT_FAULT, "amae-host: invalid snapshot header");
    if (s.phase != SO_SNAPSHOT_TRANSFER && s.phase != SO_SNAPSHOT_CHECKPOINT)
        fail(EXIT_FAULT, "amae-host: the snapshot is not a transfer or checkpoint (phase %u)", s.phase);
    if (fnv1a(bytes + sizeof s, s.debt_bytes + s.memory_bytes, FNV_START) != s.checksum)
        fail(EXIT_FAULT, "amae-host: snapshot checksum mismatch");
    if (s.module_id != module_id) fail(EXIT_FAULT, "amae-host: the snapshot belongs to another module");
    memcpy(&debt, bytes + sizeof s, sizeof debt);
    if (debt.timer_count > QUEUE || debt.request_count > QUEUE || debt.in_count > QUEUE || debt.out_count > QUEUE)
        fail(EXIT_FAULT, "amae-host: snapshot queue counts out of range");
    config.limit_pages = s.limit;
    if (!config.engine_pages) config.engine_pages = s.limit;
    if (config.engine_pages < s.limit) fail(EXIT_USAGE, "amae-host: engine memory below the snapshot's limit");
    char error[512];
    steps = s.steps;
    run_id = s.run;
    /* Load the module itself; the snapshot only carries its identity. */
    size_t module_size;
    uint8_t *module = read_file(config.module_path, &module_size);
    if (engine_open(module, (uint32_t)module_size, config.engine_pages, STACK_BYTES, 1, error, sizeof error))
        fail(EXIT_FAULT, "amae-host: load module failed: %s", error);
    if (engine_resize(s.memory_bytes / PAGE)) fail(EXIT_FAULT, "amae-host: cannot grow memory to the snapshot's size");
    uint32_t size;
    uint8_t *memory = engine_memory(&size);
    if (!memory || size != s.memory_bytes) fail(EXIT_FAULT, "amae-host: restored memory size differs");
    memcpy(memory, bytes + sizeof s + sizeof debt, size);
    free(bytes);
}


/* ---- A slot of the broker's machine (design 6.5) ---- */

/* Load the module of a generation and give it its start event. The slot's
 * program reads its generation and its slot with world. */
static uint32_t start_generation_module(int argc, char **argv, int envc, char **envv, struct event *e)
{
    size_t length;
    uint8_t *bytes = read_file(start_module, &length);
    module_id = fnv1a(bytes, length, FNV_START);
    struct module_info info;
    inspect(bytes, length, &info);
    if (info.problem[0]) fail(EXIT_FAULT, "amae-host: the module does not offer the Amae interface: %s", info.problem);
    if (config.limit_pages < info.initial_pages)
        fail(1, "amae: memory limit %u pages is below the module's initial %u pages (-%u)",
             config.limit_pages, info.initial_pages, (unsigned)SO_AMAE_ENOMEM);
    uint32_t pages = config.engine_pages ? config.engine_pages : config.limit_pages;
    char error[512];
    if (engine_open(bytes, (uint32_t)length, pages, STACK_BYTES, 1, error, sizeof error))
        fail(EXIT_FAULT, "amae-host: load module failed: %s", error);
    free(bytes);
    uint32_t init = call_i32("amae_init", 0, NULL);
    if (init) fail(EXIT_FAULT, "amae-host: amae_init returned error %u", init);
    memset(&debt, 0, sizeof debt);
    memset(in_flight, 0, sizeof in_flight);
    backlog_count = 0;
    answer_count = 0;
    if (getrandom(&config.seed, sizeof config.seed, 0) != sizeof config.seed)
        fail(EXIT_HOST, "amae-host: no entropy for the seed");
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    config.wall_ns = (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
    static char generation[48], instance[48];
    static char *env[258];
    snprintf(generation, sizeof generation, "AMAE_GENERATION=%u", start_generation);
    snprintf(instance, sizeof instance, "AMAE_INSTANCE=%u", config.instance);
    int n = 0;
    for (int k = 0; k < envc; k++) env[n++] = envv[k];
    env[n++] = generation;
    env[n++] = instance;
    char *args[258];
    int m = 0;
    args[m++] = start_module;
    for (int k = 0; k < argc && m < 257; k++) args[m++] = argv[k];
    start_event(e, now_ns(), m - 1, args + 1, n, env);
    return deliver(e->bytes, e->length);
}

static int slot_mode(int argc, char **argv, int envc, char **envv)
{
    struct event e = {0};
    int loaded = 0;
    machine_join();
    for (;;) {
        if (stop_requested) {
            stop_requested = 0;
            if (loaded) engine_close();
            loaded = 0;
        }
        if (start_requested) {
            start_requested = 0;
            if (loaded) engine_close();
            uint32_t result = start_generation_module(argc, argv, envc, envv, &e);
            loaded = 1;
            while (result < SO_AMAE_EXIT_BASE && !stop_requested && !start_requested) {
                if (!next_event(&e)) {
                    if (stop_requested || start_requested) break;
                    fail(EXIT_FAULT, "amae-host: every soul waits for an event, and none can come");
                }
                result = deliver(e.bytes, e.length);
            }
            if (result >= SO_AMAE_EXIT_BASE) {
                drain_letters();
                config.last_code = (int)(result - SO_AMAE_EXIT_BASE);
                engine_close();
                loaded = 0;
                frame_send(FRAME_EXITED, (uint32_t)config.last_code, NULL, 0);
            }
            continue;
        }
        machine_poll(-1);
    }
}

/* ---- Modes ---- */

static int parse_u64(const char *text, uint64_t *value)
{
    char *end;
    errno = 0;
    if (!*text || *text == '-') return -1;
    unsigned long long v = strtoull(text, &end, 0);
    if (errno || *end) return -1;
    *value = v;
    return 0;
}

static uint32_t u32_option(const char *name, const char *text)
{
    uint64_t v;
    if (parse_u64(text, &v) || v > UINT32_MAX) fail(EXIT_USAGE, "amae-host: invalid %s: %s", name, text);
    return (uint32_t)v;
}

static void usage(void)
{
    fail(EXIT_USAGE,
         "usage: %s [--runs=N] [--budget=N] [--memory-pages=N] [--engine-memory-pages=N]\n"
         "          [--absence-ns=N] [--seed=N] [--wall-ns=N] [--env NAME=VALUE]... [--interface-version=N]\n"
         "          [--letter-full=N] [--letter=PEER:HEX]... [--letters-out=FILE] [--presence=PEER:0|1]...\n"
         "          [--jitter] [--journal-out=FILE | --journal-in=FILE] [--snapshot-out=FILE] [--snapshot-in=FILE]\n"
         "          [--steps-out=FILE] [--world=FILE|-] [--machine=SOCKET --instance=N [--no-drain=N]]\n"
         "          MODULE.wasm [ARG...]\n"
         "       %s --machine=SOCKET --instance=N --slot [options] [ARG...]\n"
         "       %s --version | --stack-size N --func EXPORT MODULE.wasm [INT...] | --script MODULE.wasm",
         engine_name(), engine_name(), engine_name());
}

static void add_letter(const char *spec)
{
    const char *colon = strchr(spec, ':');
    if (!colon || debt.in_count == QUEUE) usage();
    char peer[32];
    size_t pn = (size_t)(colon - spec);
    if (pn >= sizeof peer) usage();
    memcpy(peer, spec, pn);
    peer[pn] = 0;
    struct so_module_letter *l = &debt.incoming[debt.in_count];
    l->peer = u32_option("letter peer", peer);
    l->kind = SO_LETTER_KIND_PROTOCOL;
    const char *hex = colon + 1;
    size_t n = strlen(hex);
    if (n % 2 || n / 2 > SO_LETTER_MAX_PAYLOAD) usage();
    for (size_t i = 0; i < n / 2; i++) {
        unsigned v;
        if (sscanf(hex + 2 * i, "%2x", &v) != 1) usage();
        l->bytes[i] = (uint8_t)v;
    }
    l->length = (uint32_t)(n / 2);
    debt.in_count++;
}

/* PEER:1 makes the peer heard; PEER:0 makes a peer the module was told is
 * back absent. Each difference from what the module was told becomes one
 * presence event. A snapshot carries what the module was told; what the
 * host hears comes from these options in every process. */
static void add_presence(const char *spec)
{
    const char *colon = strchr(spec, ':');
    if (!colon || (strcmp(colon + 1, "0") && strcmp(colon + 1, "1"))) usage();
    char peer[32];
    size_t pn = (size_t)(colon - spec);
    if (pn >= sizeof peer) usage();
    memcpy(peer, spec, pn);
    peer[pn] = 0;
    uint32_t id = u32_option("presence peer", peer);
    if (id >= 32) fail(EXIT_USAGE, "amae-host: presence peers are 0 to 31");
    if (colon[1] == '1') config.hears |= 1u << id;
    else {
        config.hears &= ~(1u << id);
        debt.presence_mask |= 1u << id;
    }
}

static int program(int argc, char **argv)
{
    static char *envv[256];
    int envc = 0, i = 1;
    for (; i < argc && argv[i][0] == '-' && argv[i][1] == '-'; i++) {
        char *a = argv[i], *v = strchr(a, '=');
        const char *value = v ? v + 1 : NULL;
        size_t k = v ? (size_t)(v - a) : strlen(a);
#define IS(name) (k == strlen(name) && !strncmp(a, name, k))
        if (!strcmp(a, "--")) { i++; break; }
        if (IS("--env")) {
            if (!value) { if (++i >= argc) usage(); value = argv[i]; }
            if (!strchr(value, '=') || envc == 255) usage();
            envv[envc++] = (char *)value;
        } else if (IS("--jitter") && !value) config.jitter = 1;
        else if (IS("--slot") && !value) config.slot = 1;
        else if (!value) usage();
        else if (IS("--runs")) config.runs = u32_option(a, value);
        else if (IS("--budget")) config.budget = u32_option(a, value);
        else if (IS("--memory-pages")) config.limit_pages = u32_option(a, value);
        else if (IS("--engine-memory-pages")) config.engine_pages = u32_option(a, value);
        else if (IS("--absence-ns")) { if (parse_u64(value, &config.absence_ns)) usage(); }
        else if (IS("--seed")) { if (parse_u64(value, &config.seed)) usage(); config.seed_given = 1; }
        else if (IS("--wall-ns")) { if (parse_u64(value, &config.wall_ns)) usage(); config.wall_given = 1; }
        else if (IS("--interface-version")) config.interface_version = u32_option(a, value);
        else if (IS("--letter-full")) config.letter_full = u32_option(a, value);
        else if (IS("--letter")) add_letter(value);
        else if (IS("--letters-out")) config.letters_out = value;
        else if (IS("--presence")) add_presence(value);
        else if (IS("--machine")) config.machine = value;
        else if (IS("--no-drain")) { config.drain = u32_option(a, value); config.no_drain = 1; }
        else if (IS("--instance")) config.instance = u32_option(a, value);
        else if (IS("--steps-out")) config.steps_out = value;
        else if (IS("--journal-out")) config.journal_out = value;
        else if (IS("--journal-in")) config.journal_in = value;
        else if (IS("--snapshot-out")) config.snapshot_out = value;
        else if (IS("--snapshot-in")) config.snapshot_in = value;
        else if (IS("--world")) config.world = value;
        else usage();
#undef IS
    }
    if (config.slot) {
        if (!config.machine || config.journal_in || config.journal_out || config.snapshot_in || config.snapshot_out || config.world)
            usage();
        program_mode = 1;
        return slot_mode(argc - i, argv + i, envc, envv);
    }
    if (i >= argc) usage();
    if (config.journal_in && (config.journal_out || config.snapshot_in || config.snapshot_out || config.jitter))
        fail(EXIT_USAGE, "amae-host: --journal-in replays alone");
    /* the world's bytes live in the host, which a snapshot does not carry */
    if (config.world && (config.journal_in || config.snapshot_in || config.snapshot_out))
        fail(EXIT_USAGE, "amae-host: --world feeds one run from its start; a journal replays the world it recorded");
    world_load();
    config.module_path = argv[i++];
    int pargc = argc - i;
    char **pargv = argv + i;
    program_mode = 1;

    size_t length;
    uint8_t *bytes = read_file(config.module_path, &length);
    module_id = fnv1a(bytes, length, FNV_START);
    struct module_info info;
    inspect(bytes, length, &info);
    if (info.problem[0]) fail(EXIT_FAULT, "amae-host: the module does not offer the Amae interface: %s", info.problem);
    if (config.letters_out && !(letters_out = fopen(config.letters_out, "a")))
        fail(EXIT_HOST, "amae-host: cannot open %s", config.letters_out);
    if (config.steps_out && !(steps_out = fopen(config.steps_out, "a")))
        fail(EXIT_HOST, "amae-host: cannot open %s", config.steps_out);

    struct event e = {0};
    uint32_t result;
    if (config.snapshot_in) {
        restore_snapshot();
    } else {
        if (config.journal_in) {
            if (!(journal_in = fopen(config.journal_in, "rb"))) fail(EXIT_HOST, "amae-host: cannot open %s", config.journal_in);
            char magic[8];
            uint32_t full;
            if (fread(magic, 1, 8, journal_in) != 8 || memcmp(magic, JOURNAL_MAGIC, 8) ||
                fread(&full, 4, 1, journal_in) != 1)
                fail(EXIT_FAULT, "amae-host: not an Amae journal");
            config.letter_full = full;
            if (!journal_event(&e)) fail(EXIT_FAULT, "amae-host: empty journal");
            struct so_event h;
            struct so_event_start_prefix prefix;
            memcpy(&h, e.bytes, sizeof h);
            if (h.kind != SO_EVENT_START || e.length < 24) fail(EXIT_FAULT, "amae-host: the journal does not begin with start");
            memcpy(&prefix, e.bytes + 16, sizeof prefix);
            uint32_t at = 24;
            for (uint32_t k = 0; k < prefix.argument_count && at + 4 <= e.length; k++) {
                uint32_t n;
                memcpy(&n, e.bytes + at, 4);
                at += 4 + n + (4 - n % 4) % 4;
            }
            struct so_event_start_tail tail;
            if (at + sizeof tail > e.length) fail(EXIT_FAULT, "amae-host: damaged start event in the journal");
            memcpy(&tail, e.bytes + at, sizeof tail);
            config.limit_pages = tail.memory_limit_pages;
            config.runs = tail.run_count;
        }
        if (config.limit_pages < info.initial_pages)
            fail(1, "amae: memory limit %u pages is below the module's initial %u pages (-%u)",
                 config.limit_pages, info.initial_pages, (unsigned)SO_AMAE_ENOMEM);
        if (config.limit_pages > TRANSPORT_PAGES)
            fail(EXIT_USAGE, "amae-host: memory limit %u pages exceeds the %u pages one snapshot can carry",
                 config.limit_pages, TRANSPORT_PAGES);
        if (!config.engine_pages) config.engine_pages = config.limit_pages;
        if (config.engine_pages < config.limit_pages || config.engine_pages > 65536)
            fail(EXIT_USAGE, "amae-host: engine memory %u pages must lie between the limit %u and 65536",
                 config.engine_pages, config.limit_pages);
        char error[512];
        if (engine_open(bytes, (uint32_t)length, config.engine_pages, STACK_BYTES, 1, error, sizeof error))
            fail(EXIT_FAULT, "amae-host: load module failed: %s", error);
        if (config.journal_out) {
            if (!(journal_out = fopen(config.journal_out, "wb"))) fail(EXIT_HOST, "amae-host: cannot open %s", config.journal_out);
            if (fwrite(JOURNAL_MAGIC, 1, 8, journal_out) != 8 || fwrite(&config.letter_full, 4, 1, journal_out) != 1)
                fail(EXIT_HOST, "amae-host: cannot write the journal");
        }
        if (config.machine) machine_join();
        uint32_t init = call_i32("amae_init", 0, NULL);
        if (init) fail(EXIT_FAULT, "amae-host: amae_init returned error %u", init);
        run_id = config.runs;
        if (!config.journal_in) {
            if (!config.seed_given && getrandom(&config.seed, sizeof config.seed, 0) != sizeof config.seed)
                fail(EXIT_HOST, "amae-host: no entropy for the seed");
            if (!config.wall_given) {
                struct timespec t;
                clock_gettime(CLOCK_REALTIME, &t);
                config.wall_ns = (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
            }
            start_event(&e, now_ns(), pargc, pargv, envc, envv);
        }
        result = deliver(e.bytes, e.length);
        goto handled;
    }
    for (;;) {
        if (journal_in) {
            if (!journal_event(&e)) fail(EXIT_FAULT, "amae-host: the journal ended before the program");
        } else if (!next_event(&e)) {
            fail(EXIT_FAULT, "amae-host: every soul waits for an event, and none can come");
        }
        result = deliver(e.bytes, e.length);
    handled:
        if (result >= SO_AMAE_EXIT_BASE) {
            drain_letters();
            if (config.snapshot_out) write_snapshot(SO_SNAPSHOT_DONE);
            return (int)(result - SO_AMAE_EXIT_BASE);
        }
        if (config.snapshot_out) {
            write_snapshot(SO_SNAPSHOT_TRANSFER);
            return 0;
        }
    }
}

static int parse_value(char type, const char *text, uint64_t *bits)
{
    char *end;
    errno = 0;
    if (type == 'i' || type == 'I') {
        if (*text == '-') {
            long long v = strtoll(text, &end, 10);
            if (errno || *end) return -1;
            *bits = (uint64_t)v;
        } else if (parse_u64(text, bits)) return -1;
        if (type == 'i') *bits &= 0xffffffffu;
        return 0;
    }
    return parse_u64(text, bits);    /* floats as raw bits */
}

static int func_mode(int argc, char **argv)
{
    uint32_t stack = STACK_BYTES;
    int i = 1;
    const char *function = NULL;
    for (; i < argc; i++) {
        if (!strcmp(argv[i], "--stack-size") && i + 1 < argc) stack = u32_option("--stack-size", argv[++i]);
        else if (!strcmp(argv[i], "--func") && i + 1 < argc) function = argv[++i];
        else break;
    }
    if (!function || i >= argc) usage();
    size_t length;
    uint8_t *bytes = read_file(argv[i++], &length);
    char error[512];
    if (engine_open(bytes, (uint32_t)length, 65536, stack, 0, error, sizeof error)) {
        printf("amae-host: load module failed: %s\n", error);
        return 2;
    }
    unsigned pc, rc;
    char pt[ENGINE_MAX_VALUES], rt[ENGINE_MAX_VALUES];
    if (engine_signature(function, &pc, pt, &rc, rt) || (int)pc != argc - i) {
        printf("amae-host: load module failed: no export %s taking %d arguments\n", function, argc - i);
        return 2;
    }
    uint64_t args[ENGINE_MAX_VALUES], rets[ENGINE_MAX_VALUES];
    for (unsigned k = 0; k < pc; k++)
        if (parse_value(pt[k], argv[i + k], &args[k])) usage();
    char trap[512];
    unsigned retc;
    int status = engine_call(function, pc, args, &retc, rets, trap, sizeof trap);
    if (status) {
        printf("Error: %s\n", trap);
        return 1;
    }
    for (unsigned k = 0; k < retc; k++) {
        if (rt[k] == 'i') printf("Result: %d\n", (int32_t)rets[k]);
        else printf("Result: %lld\n", (long long)rets[k]);
    }
    return 0;
}

/* Commands, one per line:  invoke NAME [TYPE:HEXBITS]...
 * Answers, one per line:   ok [TYPE:HEXBITS]...  |  trap MESSAGE  |  missing */
static int script_mode(const char *path)
{
    size_t length;
    uint8_t *bytes = read_file(path, &length);
    char error[512];
    if (engine_open(bytes, (uint32_t)length, 65536, STACK_BYTES, 0, error, sizeof error)) {
        printf("load-failed %s\n", error);
        return 2;
    }
    printf("loaded\n");
    fflush(stdout);
    static char line[1 << 16];
    while (fgets(line, sizeof line, stdin)) {
        char *save, *word = strtok_r(line, " \n", &save);
        if (!word) continue;
        if (strcmp(word, "invoke")) { printf("bad-command\n"); continue; }
        char *name = strtok_r(NULL, " \n", &save);
        uint64_t args[ENGINE_MAX_VALUES], rets[ENGINE_MAX_VALUES];
        unsigned n = 0, retc = 0, pc, rc;
        char pt[ENGINE_MAX_VALUES], rt[ENGINE_MAX_VALUES];
        for (char *v; (v = strtok_r(NULL, " \n", &save)) && n < ENGINE_MAX_VALUES; n++)
            args[n] = strtoull(strchr(v, ':') ? strchr(v, ':') + 1 : v, NULL, 16);
        if (!name || engine_signature(name, &pc, pt, &rc, rt) || pc != n) { printf("missing\n"); fflush(stdout); continue; }
        char trap[512] = "";
        int status = engine_call(name, n, args, &retc, rets, trap, sizeof trap);
        if (status) {
            for (char *c = trap; *c; c++) if (*c == '\n') *c = ' ';
            printf("trap %s\n", trap);
        } else {
            printf("ok");
            for (unsigned k = 0; k < retc; k++) printf(" %c:%llx", rt[k], (unsigned long long)rets[k]);
            printf("\n");
        }
        fflush(stdout);
    }
    return 0;
}

int main(int argc, char **argv)
{
    config.engine_id = engine_name();
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        printf("amae-host-%s %s\n", engine_name(), engine_revision());
        printf("engine stack %u bytes, default memory limit %u pages, interface %u\n",
               STACK_BYTES, TRANSPORT_PAGES, (unsigned)SO_AMAE_INTERFACE_VERSION);
        return 0;
    }
    if (argc > 1 && (!strcmp(argv[1], "--func") || !strcmp(argv[1], "--stack-size"))) return func_mode(argc, argv);
    if (argc == 3 && !strcmp(argv[1], "--script")) return script_mode(argv[2]);
    return program(argc, argv);
}
