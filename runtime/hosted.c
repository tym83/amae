#include "platform.h"
#include "core.h"
#include "lib/state.h"
#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <math.h>
#include <poll.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>
#include <sys/mman.h>
#include <pthread.h>
#ifdef __linux__
/* the futex operations, spelled out: musl has no <linux/futex.h> */
#include <sys/syscall.h>
#define FUTEX_WAIT 0
#define FUTEX_WAKE 1
#endif

#include <time.h>
static void add_source(World *w, int fd) {
    if (w->nsrc == w->capsrc) {
        w->capsrc = w->capsrc ? w->capsrc * 2 : 4;
        w->src = oom(realloc(w->src, w->capsrc * sizeof(Source)));
    }
    memset(&w->src[w->nsrc], 0, sizeof(Source));
    w->src[w->nsrc++].fd = fd;
}

static char *temp_path(const char *what) {
    const char *dir = getenv("TMPDIR");
    if (!dir || !*dir) dir = "/tmp";
    size_t n = strlen(dir) + 40;
    char *p = oom(malloc(n));
    snprintf(p, n, "%s/amae-%s-XXXXXX", dir, what);
    int fd = mkstemp(p);
    if (fd < 0) { free(p); return NULL; }
    close(fd);
    return p;
}

int t_ask(World *w, Soul *s, int slot, Value command, int telling, Value input) {
    if (w->poisoned) return 0;
    needs_word(w, "ask", command);
    if (w->poisoned) return 0;
    char *in = NULL, *err = temp_path("err");
    if (!err) { t_fail(w, "the world has no room to answer: %s", strerror(errno)); return 0; }
    if (telling) {
        in = temp_path("in");
        if (!in) { unlink(err); free(err); t_fail(w, "the world has no room to listen: %s", strerror(errno)); return 0; }
        FILE *f = fopen(in, "w");
        Value t = show(input);
        if (f) { fwrite(t.s, 1, (size_t)t.n, f); fclose(f); }
    }
    const char *cmd = cs(command);
    size_t n = strlen(cmd) + strlen(err) + (in ? strlen(in) : 12) + 32;
    char *full = scratch(n);
    snprintf(full, n, "{ %s\n} <%s 2>%s", cmd, in ? in : "/dev/null", err);
    fflush(stdout);
    FILE *p = popen(full, "r");
    if (!p) { unlink(err); free(err); if (in) { unlink(in); free(in); } t_fail(w, "the world cannot be asked: %s", strerror(errno)); return 0; }
    Text out = {0};
    char buf[65536];
    size_t got;
    while ((got = fread(buf, 1, sizeof buf, p)) > 0) text_add(&out, buf, got);
    int status = pclose(p);
    if (in) { unlink(in); free(in); }
    if (status != 0) {
        char said[512] = {0};
        FILE *e = fopen(err, "r");
        if (e) { size_t k = fread(said, 1, sizeof said - 1, e); said[k] = 0; fclose(e); }
        unlink(err); free(err);
        free(out.p);
        size_t k = strlen(said);
        while (k && (said[k - 1] == '\n' || said[k - 1] == '\r')) said[--k] = 0;
        int code = WIFEXITED(status) ? WEXITSTATUS(status) : -1;
        t_fail(w, "the world said no to %s (%d): %s", cmd, code, said);
        return 0;
    }
    unlink(err); free(err);
    Value v = text_value(&out);
    if (v.n && v.s[v.n - 1] == '\n') v.n--;
    store(&s->mem[slot], v, s->step);
    advance(s);
    return 1;
}

int t_listen(World *w, Soul *s, Value command) {
    if (w->poisoned) return 0;
    needs_word(w, "listen", command);
    if (w->poisoned) return 0;
    int fds[2];
    if (pipe(fds) < 0) { t_fail(w, "the world cannot be listened to: %s", strerror(errno)); return 0; }
    fflush(stdout);
    pid_t pid = fork();
    if (pid < 0) { close(fds[0]); close(fds[1]); t_fail(w, "the world cannot be listened to: %s", strerror(errno)); return 0; }
    if (pid == 0) {
        setpgid(0, 0);      /* the command and everything it starts, ended together */
        close(fds[0]);
        dup2(fds[1], 1);
        close(fds[1]);
        int null = open("/dev/null", O_RDONLY);
        if (null >= 0) { dup2(null, 0); close(null); }
        execl("/bin/sh", "sh", "-c", cs(command), (char *)NULL);
        _exit(127);
    }
    close(fds[1]);
    setpgid(pid, pid);
    add_source(w, fds[0]);
    w->src[w->nsrc - 1].pid = pid;
    advance(s);
    return 1;
}

/* Reads the whole file into t, or poisons the world when it cannot. */
static void read_whole(World *w, Value file, Text *t) {
    if (w->poisoned) return;
    needs_word(w, "read", file);
    if (w->poisoned) return;
    FILE *f = fopen(cs(file), "rb");
    if (!f) { t_fail(w, "there is no reading %s: %s", cs(file), strerror(errno)); return; }
    char buf[65536];
    size_t got;
    while ((got = fread(buf, 1, sizeof buf, f)) > 0) text_add(t, buf, got);
    fclose(f);
}

int t_read(World *w, Soul *s, int slot, Value file) {
    if (w->poisoned) return 0;
    Text t = {0};
    read_whole(w, file, &t);
    if (w->poisoned) return 0;
    store(&s->mem[slot], text_value(&t), s->step);
    advance(s);
    return 1;
}

/* read bytes file: the same reading, kept as bytes, so that a binary file is
 * read byte by byte instead of as a string. */
int t_read_bytes(World *w, Soul *s, int slot, Value file) {
    if (w->poisoned) return 0;
    Text t = {0};
    read_whole(w, file, &t);
    if (w->poisoned) return 0;
    Value n = {0};
    n.tag = T_INT;
    n.i = (int64_t)t.n;
    Value v = t_bytes(w, n);
    if (w->poisoned) { pf_free(t.p); return 0; }
    if (t.n) amae_memcpy((char *)v.s, t.p, t.n);
    pf_free(t.p);
    store(&s->mem[slot], v, s->step);
    advance(s);
    return 1;
}

int t_write(World *w, Soul *s, Value v, Value file, int append) {
    if (w->poisoned) return 0;
    needs_word(w, append ? "append" : "write", file);
    if (w->poisoned) return 0;
    FILE *f = fopen(cs(file), append ? "ab" : "wb");
    if (!f) { t_fail(w, "there is no writing %s: %s", cs(file), strerror(errno)); return 0; }
    Value t = show(v);
    fwrite(t.s, 1, (size_t)t.n, f);
    fclose(f);
    advance(s);
    return 1;
}


static char *history_path(void) {
    const char *env = getenv("AMAE_HISTORY");
    if (env) return strdup(env);
    const char *home = getenv("HOME");
    if (!home) home = ".";
    size_t n = strlen(home) + 32;
    char *p = oom(malloc(n));
    snprintf(p, n, "%s/.amae/history.json", home);
    return p;
}

static void make_parents(const char *path) {
    char *p = strdup(path);
    for (char *c = p + 1; *c; c++)
        if (*c == '/') { *c = 0; mkdir(p, 0755); *c = '/'; }
    free(p);
}

/* history.json is an object of source hashes to how many times they ran. */
int64_t pf_runs(const char key[65]) {
    char *path = history_path();
    char **keys = NULL;
    long long *counts = NULL;
    size_t n = 0;
    FILE *f = fopen(path, "r");
    if (f) {
        int c;
        while ((c = fgetc(f)) != EOF) {
            if (c != '"') continue;
            char buf[256];
            size_t k = 0;
            while ((c = fgetc(f)) != EOF && c != '"') if (k < sizeof buf - 1) buf[k++] = (char)c;
            buf[k] = 0;
            while ((c = fgetc(f)) != EOF && c != ':') {}
            long long v = 0;
            if (fscanf(f, " %lld", &v) != 1) break;
            keys = oom(realloc(keys, (n + 1) * sizeof *keys));
            counts = oom(realloc(counts, (n + 1) * sizeof *counts));
            keys[n] = strdup(buf);
            counts[n] = v;
            n++;
        }
        fclose(f);
    }
    int64_t runs = 0;
    size_t i;
    for (i = 0; i < n; i++) if (strcmp(keys[i], key) == 0) break;
    if (i < n) { runs = counts[i]; counts[i]++; }
    else {
        keys = oom(realloc(keys, (n + 1) * sizeof *keys));
        counts = oom(realloc(counts, (n + 1) * sizeof *counts));
        keys[n] = strdup(key);
        counts[n] = 1;
        n++;
    }
    make_parents(path);
    f = fopen(path, "w");
    if (f) {
        fputc('{', f);
        for (size_t j = 0; j < n; j++) fprintf(f, "%s\"%s\": %lld", j ? ", " : "", keys[j], counts[j]);
        fputc('}', f);
        fclose(f);
    }
    for (size_t j = 0; j < n; j++) free(keys[j]);
    free(keys);
    free(counts);
    free(path);
    return runs;
}

/* ----------------------------------------------------------------- main */

/* The hosted platform drives the core with events: what the world's sources
 * say, their end, timers, and SIGTERM or SIGINT. A signal only sets a flag and
 * wakes the wait through a pipe; the world then ends between two rounds. */
static int hosted_argc;
static char **hosted_argv;
static int finished_code;
static volatile sig_atomic_t asked_to_go;
static int wake_pipe[2] = {-1, -1};
static uint64_t *timers;
static size_t ntimers, captimers;

static void on_signal(int sig) {
    asked_to_go = sig;
    if (wake_pipe[1] >= 0) { int saved = errno; ssize_t r = write(wake_pipe[1], "", 1); (void)r; errno = saved; }
}

void *pf_alloc(size_t n) { return malloc(n); }
void *pf_realloc(void *p, size_t n) { return realloc(p, n); }
void pf_free(void *p) { free(p); }
const char *pf_env(const char *name) { return getenv(name); }
uint64_t pf_entropy(void) { return (uint64_t)getpid(); }
uint64_t pf_monotonic_ns(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_nsec;
}
double pf_wall_seconds(void) {
    struct timeval tv; gettimeofday(&tv, NULL);
    return (double)tv.tv_sec + tv.tv_usec / 1e6;
}
static int me;
void pf_write(int stream, const char *s, size_t n) {
    FILE *f = stream == 1 ? stdout : stderr;
    if (stream != 1) fflush(stdout);
    if (stream == 3 && me >= 0) fprintf(stderr, "instance %d: ", me);   /* the log, by instance */
    fwrite(s, 1, n, f);
}
_Noreturn void pf_out_of_memory(void) { exit(1); }
void pf_finish(int code) { finished_code = code; }
int pf_args(char ***argv) { *argv = hosted_argv; return hosted_argc; }
int pf_timer_set(uint64_t deadline) {
    if (ntimers == captimers) {
        captimers = captimers ? captimers * 2 : 4;
        timers = oom(realloc(timers, captimers * sizeof *timers));
    }
    timers[ntimers++] = deadline;
    return 0;
}
void pf_start(World *w, int argc, char **argv) {
    static char out_buffer[1 << 16];
    setvbuf(stdout, out_buffer, _IOLBF, sizeof out_buffer);
    hosted_argc = argc; hosted_argv = argv;
    add_source(w, 0);
    if (pipe(wake_pipe) == 0) {
        for (int i = 0; i < 2; i++) fcntl(wake_pipe[i], F_SETFD, FD_CLOEXEC);
        fcntl(wake_pipe[0], F_SETFL, O_NONBLOCK);
        fcntl(wake_pipe[1], F_SETFL, O_NONBLOCK);
    }
    signal(SIGTERM, on_signal); signal(SIGINT, on_signal);
}
void pf_end_world(World *w) {
    for (size_t i = 0; i < w->nsrc; i++) if (w->src[i].pid > 0) {
        kill(-w->src[i].pid, SIGTERM);
        while (waitpid(w->src[i].pid, NULL, 0) < 0 && errno == EINTR) {}
    }
    fflush(stdout);
}


/* ------------------------------------------------------------- the machine */

/* Letters between hosted instances (design 6.4): a file mapped by every
 * instance (AMAE_MACHINE, instance AMAE_INSTANCE), with a ring of 64 KiB for
 * every ordered pair, written only by its sender and read only by its
 * receiver, and a progress counter and an epoch per instance. A writer wakes
 * the reader with a futex on Linux and through a named pipe elsewhere. The
 * platform drains the rings, notices space and decides absence, and hands the
 * core what it found as events. */
#define MACHINE_MAGIC 0x48434d45414d41ULL   /* "AMAEMCH" */
#define MACHINE_VERSION 2
#define MACHINE_INSTANCES 8
#define RING_SIZE 65536
#define LETTER_MAX 4096
#define BOX_ENTRIES 4
#define BOX_BYTES 4088

typedef struct {
    uint64_t head, reset, waiting, pad0[5];     /* written by the sender */
    uint64_t tail, seen_reset, space, pad1[5];  /* written by the receiver */
    unsigned char data[RING_SIZE];
} MachineRing;

typedef struct {
    uint64_t epoch, progress;
    uint32_t doorbell, pad;
    int64_t pid;
    uint64_t pad1[4];
} MachineInstance;

/* Requests to the kernel and its answers (design 6.5): bin/amae-machine plays
 * the kernel. Each direction is a ring of BOX_ENTRIES mails with one writer. */
typedef struct { uint32_t id, len; unsigned char bytes[BOX_BYTES]; } MachineMail;
typedef struct {
    uint64_t req_head, ans_tail, pad0[6];       /* written by the instance */
    uint64_t req_tail, ans_head, pad1[6];       /* written by the kernel */
    MachineMail req[BOX_ENTRIES], ans[BOX_ENTRIES];
} MachineBox;

typedef struct {
    uint64_t magic, version, epochs, pad[5];
    MachineInstance inst[MACHINE_INSTANCES];
    MachineRing ring[MACHINE_INSTANCES][MACHINE_INSTANCES];   /* [from][to] */
    int64_t kernel;                             /* the pid of the kernel, 0 when none plays it */
    uint64_t pad2[7];
    MachineBox box[MACHINE_INSTANCES];
} Machine;

static Machine *machine;
static int me = -1;
static uint64_t my_epoch, absence_ns;
static char *machine_path;
static int wake_fifo = -1;
static struct {
    uint64_t epoch, progress, changed, space;
    int state;          /* -1 never seen, 1 present, 0 absent */
    int full, corrupt;
} peer[MACHINE_INSTANCES];

#define LOAD(p) __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define STORE(p, v) __atomic_store_n((p), (v), __ATOMIC_RELEASE)

uint64_t pf_absence_ns(void) {
    if (absence_ns) return absence_ns;
    const char *a = getenv("AMAE_ABSENCE");
    long long ms = a && *a ? atoll(a) : 2000;
    absence_ns = (uint64_t)(ms > 0 ? ms : 2000) * 1000000ULL;
    return absence_ns;
}

uint64_t pf_epoch(void) {
    if (machine) return my_epoch;
    struct timespec t; clock_gettime(CLOCK_REALTIME, &t);
    return (uint64_t)t.tv_sec * 1000000000ULL + (uint64_t)t.tv_nsec;
}

static void ring_bell(int to) {
    __atomic_add_fetch(&machine->inst[to].doorbell, 1, __ATOMIC_RELEASE);
#ifdef __linux__
    syscall(SYS_futex, &machine->inst[to].doorbell, FUTEX_WAKE, 1 << 30, NULL, NULL, 0);
#else
    size_t n = strlen(machine_path) + 32;
    char *fifo = malloc(n);
    if (!fifo) return;
    snprintf(fifo, n, "%s.%d.wake", machine_path, to);
    int fd = open(fifo, O_WRONLY | O_NONBLOCK);
    if (fd >= 0) { ssize_t r = write(fd, "", 1); (void)r; close(fd); }
    free(fifo);
#endif
}

#ifdef __linux__
/* The futex cannot be polled, so a thread waits on it and wakes the loop. */
static void *doorbell_thread(void *arg) {
    (void)arg;
    uint32_t seen = LOAD(&machine->inst[me].doorbell);
    for (;;) {
        syscall(SYS_futex, &machine->inst[me].doorbell, FUTEX_WAIT, seen, NULL, NULL, 0);
        uint32_t now = LOAD(&machine->inst[me].doorbell);
        if (now != seen) {
            seen = now;
            int saved = errno;
            ssize_t r = write(wake_pipe[1], "", 1);
            (void)r;
            errno = saved;
        }
    }
    return NULL;
}
#endif

static void machine_fail(const char *what) {
    fprintf(stderr, "amae: the machine file %s %s\n", machine_path, what);
    exit(1);
}

/* Map the machine file, creating it if nobody has, and take the slot. */
static void machine_open(void) {
    const char *path = getenv("AMAE_MACHINE");
    if (!path || !*path) return;
    const char *which = getenv("AMAE_INSTANCE");
    machine_path = strdup(path);
    me = which && *which ? atoi(which) : -1;
    if (me < 0 || me >= MACHINE_INSTANCES) machine_fail("needs AMAE_INSTANCE from 0 to 7");
    int created = 1;
    int fd = open(path, O_RDWR | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0 && errno == EEXIST) { created = 0; fd = open(path, O_RDWR | O_NOFOLLOW | O_CLOEXEC); }
    if (fd < 0) machine_fail(strerror(errno));
    struct stat st;
    if (fstat(fd, &st) < 0 || !S_ISREG(st.st_mode)) machine_fail("is not a file");
    if (st.st_uid != getuid()) machine_fail("belongs to another user");
    if (st.st_mode & 077) machine_fail("may be read by others; it must have mode 0600");
    if (created && ftruncate(fd, (off_t)sizeof(Machine)) < 0) machine_fail(strerror(errno));
    for (int i = 0; i < 1000 && fstat(fd, &st) == 0 && (size_t)st.st_size < sizeof(Machine); i++) usleep(1000);
    if ((size_t)st.st_size < sizeof(Machine)) machine_fail("is too small");
    machine = mmap(NULL, sizeof(Machine), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (machine == MAP_FAILED) { machine = NULL; machine_fail(strerror(errno)); }
    if (created) { STORE(&machine->version, MACHINE_VERSION); STORE(&machine->magic, MACHINE_MAGIC); }
    for (int i = 0; i < 1000 && LOAD(&machine->magic) != MACHINE_MAGIC; i++) usleep(1000);
    if (LOAD(&machine->magic) != MACHINE_MAGIC || LOAD(&machine->version) != MACHINE_VERSION)
        machine_fail("has another layout version");
    MachineInstance *mine = &machine->inst[me];
    int64_t owner = LOAD(&mine->pid);
    if (owner && owner != getpid() && kill((pid_t)owner, 0) == 0) machine_fail("has that instance running already");
    STORE(&mine->pid, (int64_t)getpid());
    my_epoch = __atomic_add_fetch(&machine->epochs, 1, __ATOMIC_ACQ_REL);
    /* the starter resets its outgoing rings, and skips what waits for its old self */
    for (int j = 0; j < MACHINE_INSTANCES; j++) {
        MachineRing *out = &machine->ring[me][j], *in = &machine->ring[j][me];
        STORE(&out->waiting, 0);
        STORE(&out->head, 0);
        __atomic_add_fetch(&out->reset, 1, __ATOMIC_RELEASE);
        STORE(&in->seen_reset, LOAD(&in->reset));
        STORE(&in->tail, LOAD(&in->head));
        STORE(&in->space, LOAD(&in->space) + 1);
        peer[j].state = -1;
        peer[j].space = LOAD(&out->space);
    }
    /* answers meant for an earlier start of this instance are not for us */
    STORE(&machine->box[me].ans_tail, LOAD(&machine->box[me].ans_head));
    STORE(&mine->epoch, my_epoch);
#ifdef __linux__
    pthread_t thread;
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    if (pthread_create(&thread, &attr, doorbell_thread, NULL) != 0) machine_fail("cannot be watched");
#else
    size_t n = strlen(path) + 32;
    char *fifo = oom(malloc(n));
    snprintf(fifo, n, "%s.%d.wake", path, me);
    unlink(fifo);
    if (mkfifo(fifo, 0600) < 0) machine_fail("cannot get a wake-up pipe");
    wake_fifo = open(fifo, O_RDWR | O_NONBLOCK | O_CLOEXEC);
    free(fifo);
#endif
}

static void machine_progress(void) {
    if (machine) __atomic_add_fetch(&machine->inst[me].progress, 1, __ATOMIC_RELEASE);
}

/* Where the reader stands. Until it has seen the writer's last reset, it
 * will start again from 0, whatever its stale tail says. */
static uint64_t ring_tail(MachineRing *r) {
    if (LOAD(&r->seen_reset) != r->reset) return 0;
    return LOAD(&r->tail);
}

int pf_letter_send(int to, const void *msg, size_t n) {
    if (!machine) return -38;
    if (to < 0 || to >= MACHINE_INSTANCES || to == me || n > LETTER_MAX) return -22;
    MachineRing *r = &machine->ring[me][to];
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
    memcpy(record, &len, 4);
    memcpy(record + 4, msg, n);
    size_t at = (size_t)(head % RING_SIZE), first = RING_SIZE - at < 4 + n ? RING_SIZE - at : 4 + n;
    memcpy(r->data + at, record, first);
    memcpy(r->data, record + first, 4 + n - first);
    STORE(&r->head, head + rec);
    ring_bell(to);
    return 1;
}

/* A command for the kernel goes into this instance's box; its answer comes
 * back through the box and the doorbell. */
int pf_machine(uint32_t request_id, const char *json, size_t n) {
    if (!machine || !LOAD(&machine->kernel)) return -38;
    if (n > BOX_BYTES) return -22;
    MachineBox *b = &machine->box[me];
    uint64_t head = b->req_head;
    if (head - LOAD(&b->req_tail) >= BOX_ENTRIES) return -11;
    MachineMail *m = &b->req[head % BOX_ENTRIES];
    m->id = request_id;
    m->len = (uint32_t)n;
    memcpy(m->bytes, json, n);
    STORE(&b->req_head, head + 1);
    return 0;
}

/* ------------------------------------------------- regions and port ranges */

/* Hosted, regions and port ranges come from the file AMAE_REGIONS names
 * (kernel.md 6.4), so ring and table code runs in ordinary tests. One grant
 * a line, its fields separated by commas; `#` begins a comment:
 *
 *   status page, 4096, rw, status.bin          a region: name, size, rights, backing file
 *   storage, 4096, rw mmio, storage.bin        a device's registers: aligned u32 accesses only
 *   port com3, 1000, 8, rw, com3.bin           a port range: port NAME, first port, count, rights, file
 *
 * Rights are r or rw. A backing file is named relative to the directory of
 * AMAE_REGIONS and must hold at least the bytes of the region (one byte a
 * port); it is mapped shared, so a store through a region reaches the file,
 * and in and out read and write the byte of their port in it. */
static PfGrant *granted;
static int ngranted = -2;               /* -2 until AMAE_REGIONS is read */
static char grant_error[600];

static char *grant_trim(char *s) {
    while (*s == ' ' || *s == '\t') s++;
    size_t n = strlen(s);
    while (n && (s[n - 1] == ' ' || s[n - 1] == '\t' || s[n - 1] == '\r' || s[n - 1] == '\n')) s[--n] = 0;
    return s;
}

static int grant_number(const char *s, uint64_t *out) {
    char *end = NULL;
    if (!*s || *s == '-' || *s == '+') return 0;
    errno = 0;
    unsigned long long v = strtoull(s, &end, 0);
    if (errno || *end) return 0;
    *out = v;
    return 1;
}

static int grant_refuse(const char *path, int line, const char *fmt, ...) {
    char why[400];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(why, sizeof why, fmt, ap);
    va_end(ap);
    if (line) snprintf(grant_error, sizeof grant_error, "AMAE_REGIONS %s, line %d: %s", path, line, why);
    else snprintf(grant_error, sizeof grant_error, "AMAE_REGIONS %s: %s", path, why);
    ngranted = -1;
    return -1;
}

/* Maps `length` bytes of the backing file `file`, relative to `dir`. */
static unsigned char *grant_map(const char *path, int line, const char *dir, const char *file, uint64_t length,
                                int writable) {
    char full[4096];
    int made = file[0] == '/' ? snprintf(full, sizeof full, "%s", file)
                              : snprintf(full, sizeof full, "%.2000s/%.2000s", dir, file);
    if (made < 0 || (size_t)made >= sizeof full) { grant_refuse(path, line, "the name of %s is too long", file); return NULL; }
    int fd = open(full, writable ? O_RDWR : O_RDONLY);
    if (fd < 0) { grant_refuse(path, line, "cannot open %s: %s", full, strerror(errno)); return NULL; }
    struct stat st;
    if (fstat(fd, &st) < 0 || (uint64_t)st.st_size < length) {
        grant_refuse(path, line, "%s holds %lld bytes, fewer than the %llu granted", full,
                     (long long)st.st_size, (unsigned long long)length);
        close(fd);
        return NULL;
    }
    void *p = mmap(NULL, (size_t)length, PROT_READ | (writable ? PROT_WRITE : 0), MAP_SHARED, fd, 0);
    close(fd);
    if (p == MAP_FAILED) { grant_refuse(path, line, "cannot map %s: %s", full, strerror(errno)); return NULL; }
    return p;
}

static void read_grants(void) {
    ngranted = 0;
    const char *path = getenv("AMAE_REGIONS");
    if (!path || !*path) return;
    FILE *f = fopen(path, "r");
    if (!f) { grant_refuse(path, 0, "cannot read it: %s", strerror(errno)); return; }
    char dir[4096];
    snprintf(dir, sizeof dir, "%s", path);
    char *slash = strrchr(dir, '/');
    if (slash) *slash = 0; else snprintf(dir, sizeof dir, ".");
    char *text = NULL;
    size_t cap = 0;
    int line = 0, n = 0;
    while (getline(&text, &cap, f) >= 0) {
        line++;
        char *hash = strchr(text, '#');
        if (hash) *hash = 0;
        char *rest = grant_trim(text);
        if (!*rest) continue;
        char *field[6];
        int nfields = 0;
        for (char *p = rest; nfields < 6; ) {
            char *comma = strchr(p, ',');
            if (comma) *comma = 0;
            field[nfields++] = grant_trim(p);
            if (!comma) break;
            p = comma + 1;
        }
        int ports = strncmp(field[0], "port ", 5) == 0 || !strcmp(field[0], "port");
        if (nfields != (ports ? 5 : 4)) {
            grant_refuse(path, line, ports ? "a port range takes five fields: port NAME, first port, count, rights, file"
                                           : "a region takes four fields: name, size, rights, file");
            break;
        }
        PfGrant g = {0};
        const char *name = ports ? grant_trim(field[0] + 4) : field[0];
        if (!*name) { grant_refuse(path, line, "the grant has no name"); break; }
        for (int i = 0; i < n; i++)
            if ((granted[i].flags & PF_PORTS) == (ports ? PF_PORTS : 0u) && !strcmp(granted[i].name, name)) {
                grant_refuse(path, line, "%s \"%s\" is granted twice", ports ? "port range" : "region", name);
                break;
            }
        if (ngranted < 0) break;
        const char *rights = ports ? field[3] : field[2];
        if (!strcmp(rights, "r")) g.flags = PF_READ;
        else if (!strcmp(rights, "rw")) g.flags = PF_READ | PF_WRITE;
        else if (!ports && !strcmp(rights, "r mmio")) g.flags = PF_READ | PF_MMIO;
        else if (!ports && !strcmp(rights, "rw mmio")) g.flags = PF_READ | PF_WRITE | PF_MMIO;
        else {
            grant_refuse(path, line, ports ? "rights are r or rw, not \"%s\"" : "rights are r or rw, or r mmio or rw mmio, not \"%s\"",
                         rights);
            break;
        }
        if (ports) {
            g.flags |= PF_PORTS;
            if (!grant_number(field[1], &g.first) || g.first > 65535) {
                grant_refuse(path, line, "the first port is a number from 0 to 65535, not \"%s\"", field[1]);
                break;
            }
            if (!grant_number(field[2], &g.length) || g.length == 0 || g.first + g.length > 65536) {
                grant_refuse(path, line, "the count of ports is a number from 1 that ends the range by port 65535, not \"%s\"",
                             field[2]);
                break;
            }
        } else if (!grant_number(field[1], &g.length) || g.length == 0 || g.length > ((uint64_t)1 << 40)) {
            grant_refuse(path, line, "the size is a number of bytes from 1, not \"%s\"", field[1]);
            break;
        }
        g.base = grant_map(path, line, dir, ports ? field[4] : field[3], g.length, (g.flags & PF_WRITE) != 0);
        if (!g.base) break;
        g.name = oom(strdup(name));
        g.nlen = strlen(name);
        granted = oom(realloc(granted, sizeof *granted * (size_t)(n + 1)));
        granted[n++] = g;
    }
    free(text);
    fclose(f);
    if (ngranted == 0) ngranted = n;
}

int pf_grants(const PfGrant **table, const char **error) {
    if (ngranted == -2) read_grants();
    *table = granted;
    if (ngranted < 0) *error = grant_error;
    return ngranted;
}

/* A port of a granted range is its byte in the backing file; wider accesses
 * take the next ports, little-endian, as the I/O instructions do. */
uint32_t pf_port_in(const PfGrant *range, uint64_t port, int size) {
    const volatile unsigned char *p = range->base + (port - range->first);
    uint32_t x = 0;
    for (int k = size - 1; k >= 0; k--) x = x << 8 | p[k];
    return x;
}

void pf_port_out(const PfGrant *range, uint64_t port, int size, uint32_t x) {
    volatile unsigned char *p = range->base + (port - range->first);
    for (int k = 0; k < size; k++) { p[k] = (unsigned char)x; x >>= 8; }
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
    machine_progress();
    return r;
}

/* Everything the machine has for the core: presence, space and letters. The
 * last return code of the core, or -1 when there was nothing. */
static int machine_events(World *w) {
    if (!machine) return -1;
    int last = -1;
    MachineBox *box = &machine->box[me];
    while (last < AMAE_EXIT_BASE && box->ans_tail != LOAD(&box->ans_head)) {
        MachineMail *m = &box->ans[box->ans_tail % BOX_ENTRIES];
        unsigned char answer[BOX_BYTES];
        uint32_t id = m->id, len = m->len <= BOX_BYTES ? m->len : 0;
        memcpy(answer, m->bytes, len);
        STORE(&box->ans_tail, box->ans_tail + 1);
        AmaeEvent e = {0};
        e.kind = AMAE_EVENT_ANSWER;
        e.time_ns = pf_monotonic_ns();
        e.number = id;
        e.bytes = (const char *)answer;
        e.n = len;
        last = amae_world_event(w, &e);
        machine_progress();
    }
    uint64_t now = pf_monotonic_ns();
    for (int j = 0; j < MACHINE_INSTANCES && last < AMAE_EXIT_BASE; j++) {
        if (j == me) continue;
        uint64_t epoch = LOAD(&machine->inst[j].epoch);
        if (!epoch) continue;
        uint64_t progress = LOAD(&machine->inst[j].progress);
        if (epoch != peer[j].epoch) {
            if (peer[j].epoch) {
                /* a new start of that instance: this writer resets its ring to it */
                MachineRing *out = &machine->ring[me][j];
                STORE(&out->waiting, 0);
                STORE(&out->head, 0);
                __atomic_add_fetch(&out->reset, 1, __ATOMIC_RELEASE);
                if (peer[j].full) { peer[j].full = 0; last = machine_event(w, AMAE_EVENT_SPACE, j, 0, NULL, 0); }
            }
            peer[j].epoch = epoch;
            peer[j].progress = progress;
            peer[j].changed = now;
            peer[j].corrupt = 0;
            peer[j].state = 1;
            if (last < AMAE_EXIT_BASE) last = machine_event(w, AMAE_EVENT_PRESENCE, j, 1, NULL, 0);
            continue;
        }
        if (progress != peer[j].progress) {
            peer[j].progress = progress;
            peer[j].changed = now;
            if (peer[j].state != 1 && !peer[j].corrupt) {
                peer[j].state = 1;
                last = machine_event(w, AMAE_EVENT_PRESENCE, j, 1, NULL, 0);
            }
        } else if (peer[j].state == 1 && now - peer[j].changed > pf_absence_ns()) {
            peer[j].state = 0;
            last = machine_event(w, AMAE_EVENT_PRESENCE, j, 0, NULL, 0);
        }
    }
    for (int j = 0; j < MACHINE_INSTANCES && last < AMAE_EXIT_BASE; j++) {
        if (j == me) continue;
        /* space: the reader drained and saw that this writer waited */
        MachineRing *out = &machine->ring[me][j];
        uint64_t space = LOAD(&out->space);
        if (space != peer[j].space) {
            peer[j].space = space;
            if (peer[j].full) {
                peer[j].full = 0;
                STORE(&out->waiting, 0);
                last = machine_event(w, AMAE_EVENT_SPACE, j, 0, NULL, 0);
            }
        }
        MachineRing *in = &machine->ring[j][me];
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
            memcpy(record, in->data + at, first);
            memcpy(record + first, in->data, 4 + len - first);
            if (LOAD(&in->reset) != reset) continue;    /* reset while it was read */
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

/* Hand the core what the open sources have said, without waiting: from each
 * source that holds no whole line, until one arrives or nothing more is
 * there. This runs before every round, so a soul that hears the world finds
 * every line that has already been written, as it did when it read the
 * source itself inside its step. */
static int hand_over_world(World *w, int *delivered) {
    for (size_t i = 0; i < w->nsrc; i++) {
        while (!w->src[i].closed && !(w->src[i].n && memchr(w->src[i].buf, '\n', w->src[i].n))) {
            struct pollfd p = {w->src[i].fd, POLLIN, 0};
            if (poll(&p, 1, 0) <= 0) break;
            /* The hosted platform owns one event pump. Keeping its input
             * buffer here avoids probing a 64-KiB stack frame every round,
             * including rounds with no readable source. world_said copies
             * the bytes before the next read. */
            static char buf[65536];
            ssize_t got = read(w->src[i].fd, buf, sizeof buf);
            if (got < 0 && errno == EINTR) continue;
            AmaeEvent e = {0};
            e.time_ns = pf_monotonic_ns();
            e.number = i;
            if (got <= 0) {
                if (w->src[i].fd > 2) close(w->src[i].fd);
                e.kind = AMAE_EVENT_WORLD_END;
            } else {
                e.kind = AMAE_EVENT_WORLD;
                e.bytes = buf;
                e.n = (size_t)got;
            }
            int r = amae_world_event(w, &e);
            *delivered = 1;
            if (r != AMAE_MORE) return r;
        }
    }
    return AMAE_MORE;
}

/* Sleep until a source has something to say, a timer is due or a signal
 * comes. Sources are watched only while a soul waits to hear the world. */
static void await_world(World *w) {
    int ms = -1;
    if (ntimers) {
        uint64_t soonest = timers[0];
        for (size_t i = 1; i < ntimers; i++) if (timers[i] < soonest) soonest = timers[i];
        uint64_t now = pf_monotonic_ns();
        uint64_t wait = soonest > now ? (soonest - now + 999999) / 1000000 : 0;
        ms = wait > 2147483647 ? 2147483647 : (int)wait;
    }
    if (machine) {
        /* the heartbeat: wake ten times per absence period, look and count, so
         * an absence is noticed within a tenth of the period after it is due */
        int beat = (int)(pf_absence_ns() / 10000000);
        if (beat < 1) beat = 1;
        if (ms < 0 || ms > beat) ms = beat;
    }
    struct pollfd *fds = oom(malloc((w->nsrc + 2) * sizeof *fds));
    nfds_t n = 0;
    if (wake_pipe[0] >= 0) fds[n++] = (struct pollfd){wake_pipe[0], POLLIN, 0};
    if (wake_fifo >= 0) fds[n++] = (struct pollfd){wake_fifo, POLLIN, 0};
    if (w->hearing) for (size_t i = 0; i < w->nsrc; i++) if (!w->src[i].closed)
        fds[n++] = (struct pollfd){w->src[i].fd, POLLIN, 0};
    if (!asked_to_go) poll(fds, n, ms);
    free(fds);
    if (machine) {
        char drain[64];
        if (wake_pipe[0] >= 0) while (read(wake_pipe[0], drain, sizeof drain) > 0) {}
        if (wake_fifo >= 0) while (read(wake_fifo, drain, sizeof drain) > 0) {}
        machine_progress();
    }
}

/* The next event after the core returned code: a signal, a due timer, or
 * continue. */
static AmaeEvent next_event(int code) {
    AmaeEvent e = {0};
    e.kind = AMAE_EVENT_CONTINUE;
    if (code == AMAE_WAIT && !asked_to_go) {
        uint64_t now = pf_monotonic_ns();
        size_t due = ntimers;
        for (size_t i = 0; i < ntimers; i++) if (timers[i] <= now && (due == ntimers || timers[i] < timers[due])) due = i;
        if (due < ntimers) {
            e.kind = AMAE_EVENT_TIMER;
            e.number = timers[due];
            timers[due] = timers[--ntimers];
        }
    }
    if (asked_to_go) {
        e.kind = AMAE_EVENT_TERM;
        e.number = asked_to_go == SIGTERM ? 0 : 128 + asked_to_go;
    }
    e.time_ns = pf_monotonic_ns();
    return e;
}

int amae_main(const Program *program, int argc, char **argv) {
    World *w;
    machine_open();
    int r = amae_world_start(&w, program, argc, argv, 1);
    while (r < AMAE_EXIT_BASE) {
        if (r != AMAE_WAIT && r != AMAE_MORE) {
            fprintf(stderr, "amae: the runtime refused an event (%d)\n", r);
            return 70;
        }
        int delivered = 0;
        int handed = hand_over_world(w, &delivered);
        if (handed != AMAE_MORE) { r = handed; continue; }
        /* A line or the end of a source handed over just now may be what a
         * waiting soul hears: run the rounds before sleeping, or a source
         * that ended here would never wake the world again. */
        if (delivered && r == AMAE_WAIT) r = AMAE_MORE;
        int got = machine_events(w);
        if (got >= 0) { r = got; continue; }
        if (r == AMAE_WAIT) await_world(w);
        if (r == AMAE_WAIT && !asked_to_go) {
            handed = hand_over_world(w, &delivered);
            if (handed != AMAE_MORE) { r = handed; continue; }
        }
        AmaeEvent e = next_event(r);
        r = amae_world_event(w, &e);
        machine_progress();
    }
    return finished_code;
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
