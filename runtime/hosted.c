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

int t_read(World *w, Soul *s, int slot, Value file) {
    if (w->poisoned) return 0;
    needs_word(w, "read", file);
    if (w->poisoned) return 0;
    FILE *f = fopen(cs(file), "rb");
    if (!f) { t_fail(w, "there is no reading %s: %s", cs(file), strerror(errno)); return 0; }
    Text t = {0};
    char buf[65536];
    size_t got;
    while ((got = fread(buf, 1, sizeof buf, f)) > 0) text_add(&t, buf, got);
    fclose(f);
    store(&s->mem[slot], text_value(&t), s->step);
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
void pf_write(int stream, const char *s, size_t n) {
    FILE *f = stream == 1 ? stdout : stderr;
    if (stream != 1) fflush(stdout);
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

/* Hand the core what the open sources have said, without waiting: from each
 * source that holds no whole line, until one arrives or nothing more is
 * there. This runs before every round, so a soul that hears the world finds
 * every line that has already been written, as it did when it read the
 * source itself inside its step. */
static int hand_over_world(World *w) {
    for (size_t i = 0; i < w->nsrc; i++) {
        while (!w->src[i].closed && !(w->src[i].n && memchr(w->src[i].buf, '\n', w->src[i].n))) {
            struct pollfd p = {w->src[i].fd, POLLIN, 0};
            if (poll(&p, 1, 0) <= 0) break;
            char buf[65536];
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
    struct pollfd *fds = oom(malloc((w->nsrc + 1) * sizeof *fds));
    nfds_t n = 0;
    if (wake_pipe[0] >= 0) fds[n++] = (struct pollfd){wake_pipe[0], POLLIN, 0};
    if (w->hearing) for (size_t i = 0; i < w->nsrc; i++) if (!w->src[i].closed)
        fds[n++] = (struct pollfd){w->src[i].fd, POLLIN, 0};
    if (!asked_to_go) poll(fds, n, ms);
    free(fds);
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
    int r = amae_world_start(&w, program, argc, argv, 1);
    while (r < AMAE_EXIT_BASE) {
        if (r != AMAE_WAIT && r != AMAE_MORE) {
            fprintf(stderr, "amae: the runtime refused an event (%d)\n", r);
            return 70;
        }
        int handed = hand_over_world(w);
        if (handed != AMAE_MORE) { r = handed; continue; }
        if (r == AMAE_WAIT) await_world(w);
        if (r == AMAE_WAIT && !asked_to_go) {
            handed = hand_over_world(w);
            if (handed != AMAE_MORE) { r = handed; continue; }
        }
        AmaeEvent e = next_event(r);
        r = amae_world_event(w, &e);
    }
    return finished_code;
}
