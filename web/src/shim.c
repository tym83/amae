/* popen and pclose for the compiler when it runs in a browser.
 *
 * The compiler is build/tc-core, an ordinary hosted Amae program, built with
 * Emscripten. It asks the world exactly one thing: to make the directory of
 * its memory before it writes it (compiler.amae, ritual keep_memory). A
 * browser has no shell, so this file answers that one command itself, on the
 * in-memory file system, and refuses every other command the way a missing
 * shell would. Without it the compiler would say "the compiler could not
 * remember" after every program and forget its authors.
 *
 * Linked only into the browser build (web/build.sh); hosted builds keep the
 * C library's popen. */
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

static int make_parents(char *dir) {
    for (char *p = dir + 1; *p; p++) {
        if (*p != '/') continue;
        *p = 0;
        if (mkdir(dir, 0755) && errno != EEXIST) return -1;
        *p = '/';
    }
    if (mkdir(dir, 0755) && errno != EEXIST) return -1;
    return 0;
}

/* The runtime wraps the command as "{ <command>\n} <in 2>err"
 * (runtime/hosted.c, t_ask); the command is
 * mkdir -p "$(dirname '<path>')". */
FILE *popen(const char *command, const char *mode) {
    static const char head[] = "{ mkdir -p \"$(dirname '";
    (void)mode;
    if (strncmp(command, head, sizeof head - 1)) { errno = ENOSYS; return NULL; }
    const char *path = command + sizeof head - 1;
    const char *end = strstr(path, "')\"\n}");
    if (!end || end == path || (size_t)(end - path) >= 4096) { errno = ENOSYS; return NULL; }
    char dir[4096];
    memcpy(dir, path, (size_t)(end - path));
    dir[end - path] = 0;
    char *slash = strrchr(dir, '/');
    if (slash && slash != dir) {
        *slash = 0;
        if (make_parents(dir)) return NULL;
    }
    return tmpfile();   /* mkdir says nothing */
}

int pclose(FILE *f) {
    return fclose(f) ? -1 : 0;
}
