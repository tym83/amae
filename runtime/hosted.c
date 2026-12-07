#include "platform.h"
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

static int take_line(Source *src, Value *line, int partial) {
    char *nl = src->n ? memchr(src->buf, '\n', src->n) : NULL;
    size_t len;
    if (nl) len = (size_t)(nl - src->buf);
    else if (partial && src->n) len = src->n;
    else return 0;
    size_t used = nl ? len + 1 : len;
    size_t keepn = len;
    while (keepn > 0 && (src->buf[keepn - 1] == '\r' || src->buf[keepn - 1] == '\n')) keepn--;
    *line = fresh(src->buf, (int64_t)keepn);
    memmove(src->buf, src->buf + used, src->n - used);
    src->n -= used;
    return 1;
}

static void listen_once(Source *src) {
    struct pollfd p = {src->fd, POLLIN, 0};
    if (poll(&p, 1, 0) <= 0) return;
    if (src->cap - src->n < 65536) {
        src->cap = src->n + 65536 * 2;
        src->buf = oom(realloc(src->buf, src->cap));
    }
    ssize_t got = read(src->fd, src->buf + src->n, 65536);
    if (got <= 0) { src->closed = 1; if (src->fd > 2) close(src->fd); }
    else src->n += (size_t)got;
}

/* 1 and a line, 0 if the world has nothing to say yet, -1 once it has
 * fallen silent for good. */
int pf_world_line(World *w, Value *line) {
    for (size_t i = 0; i < w->nsrc; i++) if (take_line(&w->src[i], line, 0)) return 1;
    for (size_t i = 0; i < w->nsrc; i++) if (!w->src[i].closed) listen_once(&w->src[i]);
    for (size_t i = 0; i < w->nsrc; i++) if (take_line(&w->src[i], line, 0)) return 1;
    int open = 0;
    for (size_t i = 0; i < w->nsrc; i++) {
        if (w->src[i].closed && take_line(&w->src[i], line, 1)) return 1;
        if (!w->src[i].closed) open = 1;
    }
    return open ? 0 : -1;
}

/* Wait until a source has something to say or the earliest sleeper wakes. */
void pf_await_world(World *w, double timeout) {
    (void)w;
    uint64_t deadline = timeout < 0 ? UINT64_MAX : pf_monotonic_ns() + (uint64_t)(timeout * 1e9) + 1000000;
    pf_wait(deadline);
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

static World *the_world;

static void asked_to_go(int sig) {
    World *w = the_world;
    if (w) for (size_t i = 0; i < w->nsrc; i++) if (w->src[i].pid > 0) kill(-w->src[i].pid, SIGTERM);
    if (w) for (size_t i = 0; i < w->nsrc; i++) if (w->src[i].pid > 0)
        while (waitpid(w->src[i].pid, NULL, 0) < 0 && errno == EINTR) {}
    _exit(sig == SIGTERM ? 0 : 128 + sig);
}


static int hosted_argc;
static char **hosted_argv;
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
_Noreturn void pf_exit(int code) { exit(code); }
int pf_args(char ***argv) { *argv = hosted_argv; return hosted_argc; }
int pf_wait(uint64_t deadline) {
    int ms = -1;
    if (deadline != UINT64_MAX) {
        uint64_t now = pf_monotonic_ns();
        uint64_t wait = deadline > now ? (deadline - now + 999999) / 1000000 : 0;
        ms = wait > 2147483647 ? 2147483647 : (int)wait;
    }
    World *w = the_world;
    struct pollfd *fds = malloc((w && w->nsrc ? w->nsrc : 1) * sizeof *fds);
    if (!fds) pf_exit(1);
    nfds_t n = 0;
    if (w && w->hearing) for (size_t i = 0; i < w->nsrc; i++) if (!w->src[i].closed)
        fds[n++] = (struct pollfd){w->src[i].fd, POLLIN, 0};
    int result = poll(fds, n, ms);
    free(fds); return result;
}
void pf_start(World *w, int argc, char **argv) {
    static char out_buffer[1 << 16];
    setvbuf(stdout, out_buffer, _IOLBF, sizeof out_buffer);
    hosted_argc = argc; hosted_argv = argv;
    add_source(w, 0); the_world = w;
    signal(SIGTERM, asked_to_go); signal(SIGINT, asked_to_go);
}
void pf_end_world(World *w) {
    for (size_t i = 0; i < w->nsrc; i++) if (w->src[i].pid > 0) {
        kill(-w->src[i].pid, SIGTERM);
        while (waitpid(w->src[i].pid, NULL, 0) < 0 && errno == EINTR) {}
    }
    fflush(stdout);
}
