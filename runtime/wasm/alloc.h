#ifndef AMAE_WASM_ALLOC_H
#define AMAE_WASM_ALLOC_H
#include <stddef.h>
#include <stdint.h>
void wasm_alloc_init(void);
void wasm_alloc_limit(uint32_t pages);   /* total pages the memory may reach */
size_t wasm_memory_pages(void);
void *pf_alloc(size_t n);
void *pf_realloc(void *p, size_t n);
void pf_free(void *p);
#endif
