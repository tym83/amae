#ifndef AMAE_PLATFORM_H
#define AMAE_PLATFORM_H
/* What platforms provide to the core. The core's round loop is driven by
 * events the platform hands it through runtime/core.h. */
#include <stddef.h>
#include <stdint.h>
#include "amae.h"
void    *pf_alloc(size_t n);                 /* NULL when the region is exhausted */
void    *pf_realloc(void *p, size_t n);
void     pf_free(void *p);
uint64_t pf_monotonic_ns(void);              /* the clock of events and timers */
double   pf_wall_seconds(void);              /* for now; AMAE_CLOCK overrides */
void     pf_write(int stream, const char *s, size_t n);  /* 1 says, 2 complains, 3 logs */
const char *pf_env(const char *name);        /* environment, boot command line, or start event */
int64_t  pf_runs(const char key[65]);        /* runs of this program so far, then +1 */
int      pf_args(char ***argv);
/* the world's life on the platform */
void     pf_start(World *w, int argc, char **argv);  /* world sources, signals */
void     pf_end_world(World *w);                     /* what ends with the world: processes, output */
uint64_t pf_entropy(void);                           /* seed for chance */
/* events */
int      pf_timer_set(uint64_t deadline_ns);         /* a timer event at the deadline; negative on error */
void     pf_finish(int code);                        /* the world ended with this code; returns */
_Noreturn void pf_out_of_memory(void);               /* after "amae: out of memory": exit 1, halt, or trap */
/* letters between instances (design 6.4) */
int      pf_letter_send(int instance, const void *msg, size_t n);  /* 1 sent, 0 when full (a space event follows), negative on error */
uint64_t pf_epoch(void);                             /* this start of the instance; later starts are larger */
uint64_t pf_absence_ns(void);                        /* how long a silent neighbour is waited for */
/* the machine (design 6.5): a command as canonical JSON; 0 when accepted, its
 * answer comes later as an answer event with the same request; negative when
 * refused at once (-38: there is no machine here) */
int      pf_machine(uint32_t request_id, const char *json, size_t n);
#endif
