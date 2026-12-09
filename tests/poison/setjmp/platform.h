#ifndef AMAE_PLATFORM_H
#define AMAE_PLATFORM_H
#include <stddef.h>
#include <stdint.h>
#include "amae.h"
/* stage 1 */
void    *pf_alloc(size_t n);                 /* NULL when the region is exhausted */
void    *pf_realloc(void *p, size_t n);
void     pf_free(void *p);
uint64_t pf_monotonic_ns(void);
double   pf_wall_seconds(void);              /* for now; AMAE_CLOCK overrides */
void     pf_write(int stream, const char *s, size_t n);  /* 1 says, 2 complains, 3 logs */
_Noreturn void pf_exit(int code);
int      pf_wait(uint64_t deadline_ns);      /* sleep until an event or the deadline */
const char *pf_env(const char *name);        /* environment, or the boot command line */
int64_t  pf_runs(const char key[65]);        /* runs of this program so far, then +1 */
int      pf_args(char ***argv);
/* stage 1, the world's life on the platform */
void     pf_start(World *w, int argc, char **argv);  /* arguments, history, runs */
void     pf_end_world(World *w);                     /* records the run at the end */
void     pf_await_world(World *w, double seconds);   /* hosted: wait for a world line */
int      pf_world_line(World *w, Value *line);       /* hosted: read one world line */
uint64_t pf_entropy(void);                           /* seed for chance */
#endif
