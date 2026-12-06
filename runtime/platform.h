#ifndef AMAE_PLATFORM_H
#define AMAE_PLATFORM_H
#include <stddef.h>
#include <stdint.h>
#include "amae.h"
void *pf_alloc(size_t);
void *pf_realloc(void *, size_t);
void pf_free(void *);
uint64_t pf_monotonic_ns(void);
double pf_wall_seconds(void);
void pf_write(int, const char *, size_t);
_Noreturn void pf_exit(int);
int pf_wait(uint64_t deadline_ns);
const char *pf_env(const char *);
int64_t pf_runs(const char key[65]);
int pf_args(char ***);
/* Hosted facilities need lifecycle and line-source operations in addition
 * to the portable services. Bare has no line sources; its compiler rejects
 * the six instructions which require these hosted facilities. */
void pf_start(World *, int, char **);
void pf_finish(World *);
void pf_await_world(World *, double);
int pf_world_line(World *, Value *);
uint64_t pf_entropy(void);
#endif
