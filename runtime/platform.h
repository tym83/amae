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
/* memory regions and port ranges granted to the program (kernel.md 6.4).
 * Hosted reads them from the file AMAE_REGIONS names, the kernel platform
 * from its partition record; bare and wasm grant none. The table lives as
 * long as the program; pf_grants returns how many grants it holds, or -1
 * with a message when the grants cannot be read. The runtime checks every
 * port against the grants before it calls pf_port_in or pf_port_out. */
enum { PF_READ = 1, PF_WRITE = 2, PF_MMIO = 4, PF_PORTS = 8 };
typedef struct PfGrant {
    const char *name;
    size_t nlen;
    unsigned char *base;    /* a region: where its memory is mapped */
    uint64_t first;         /* a port range: its first port */
    uint64_t length;        /* bytes of a region, ports of a range */
    unsigned flags;         /* PF_ rights, PF_MMIO for a device's registers, PF_PORTS for a port range */
} PfGrant;
int      pf_grants(const PfGrant **table, const char **error);
uint32_t pf_port_in(const PfGrant *range, uint64_t port, int size);
void     pf_port_out(const PfGrant *range, uint64_t port, int size, uint32_t x);
/* Grants the kernel maps for itself (its image, stacks and heap): page
 * tables see them, `region` does not bind them. */
enum { PF_KERNEL = 16 };
/* The kernel platform (docs/design/kernel.md 6.4-6.7); elsewhere processor
 * 0, no interrupts, nothing to load, nothing to stamp and no pieces. */
int      pf_cpu(void);                               /* the processor whose world runs */
int64_t  pf_interrupts(const char *name, size_t n);  /* the exact count of the named interrupt, -1 for none */
void     pf_entered(World *w);                       /* the soul on entry has ended, or there is none */
void     pf_beat(void);                              /* the soul heart has sent its letter */
void     pf_released(const PfGrant *region, uint64_t offset);  /* a release store into a region */
void     pf_step(const char *soul, int line);       /* the soul about to step, for a fault report */
size_t   pf_bulk_piece(void);                        /* bytes a copy or fill moves in one step, 0 for all */
#endif
