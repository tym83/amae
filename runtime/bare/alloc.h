#ifndef AMAE_BARE_ALLOC_H
#define AMAE_BARE_ALLOC_H
#include <stddef.h>
/* The caller gives exclusive ownership of this region to the allocator. */
void bare_alloc_init(void *region, size_t size);
void *pf_alloc(size_t size);
void *pf_realloc(void *ptr, size_t size);
void pf_free(void *ptr);
#endif
