#include "../platform.h"
#include "../lib/mem.h"
#include "../lib/num.h"
#include "io.h"
/* Multiboot's command line includes the image name as argv[0]. Tokens may
 * use single/double quotes and backslash escapes, just like the harness. */
static char line[16384];
static char *args[256], *names[256];
static int argc, nenv;
void bare_cmdline_init(const char *source) {
    argc = nenv = 0;
    size_t n = amae_strlen(source);
    if (n >= sizeof line) { pf_write(2, "amae: boot command line too long\n", sizeof "amae: boot command line too long\n" - 1); bare_exit(64); }
    amae_memcpy(line, source, n + 1);
    char *read = line, *write = line;
    while (*read) {
        while (*read == ' ' || *read == '\t') read++;
        if (!*read) break;
        char *token = write; int quote = 0;
        while (*read) {
            char c = *read++;
            if (!quote && (c == ' ' || c == '\t')) break;
            if (c == '\\' && *read) { *write++ = *read++; continue; }
            if (c == '\'' || c == '"') {
                if (!quote) { quote = c; continue; }
                if (quote == c) { quote = 0; continue; }
            }
            *write++ = c;
        }
        *write++ = 0;
        if (quote || argc >= 255 || nenv >= 255) { pf_write(2, "amae: invalid boot command line\n", sizeof "amae: invalid boot command line\n" - 1); bare_exit(64); }
        if (argc && token[0] != '-' && amae_strchr(token, '=')) names[nenv++] = token;
        else args[argc++] = token;
    }
    if (!argc) args[argc++] = "amae";
    args[argc] = NULL;
}
const char *pf_env(const char *name) {
    const char *local = bare_env_local(name);
    if (local) return local;
    size_t n = amae_strlen(name);
    for (int i = nenv - 1; i >= 0; i--) if (!amae_strncmp(names[i], name, n) && names[i][n] == '=') return names[i] + n + 1;
    return NULL;
}
int64_t pf_runs(const char key[65]) {
    (void)key;
    const char *value = pf_env("amae.runs");
    if (!value) return 0;
    char *end; int64_t n = amae_strtoll(value, &end, 10);
    if (*end || n < 0) { pf_write(2, "amae: invalid amae.runs\n", sizeof "amae: invalid amae.runs\n" - 1); bare_exit(64); }
    return n;
}
int pf_args(char ***argv) { *argv = args; return argc; }
uint64_t pf_entropy(void) { return rdtsc(); }
