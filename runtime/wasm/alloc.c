/* The heap of a module: the boundary-tag allocator of the bare platform, with
 * its free lists by size class, over linear memory from __heap_base, grown
 * with memory.grow when no free block fits. Growth stops at the memory limit of the start event (total pages,
 * stack and data included), so a module runs out of memory at the same point
 * in every engine and in every replay; memory.grow past the limit is never
 * attempted. */
#define pf_alloc wasm_fit_alloc
#define pf_realloc wasm_fit_realloc
#define pf_free wasm_fit_free
#define bare_alloc_init wasm_fit_init
#include "../bare/alloc.c"
#undef pf_alloc
#undef pf_realloc
#undef pf_free
#undef bare_alloc_init
#include "alloc.h"

#define PAGE 65536u
extern unsigned char __heap_base;
static uint32_t limit_pages;     /* 0 until the start event gives one */

void wasm_alloc_limit(uint32_t pages) { limit_pages = pages; }
size_t wasm_memory_pages(void) { return __builtin_wasm_memory_size(0); }

static int extend(size_t wanted) {
    size_t pages = (wanted + PAGE - 1) / PAGE;
    size_t have = __builtin_wasm_memory_size(0);
    if (!pages || (limit_pages && pages > limit_pages - (have < limit_pages ? have : limit_pages))) return 0;
    if (__builtin_wasm_memory_grow(0, pages) == (size_t)-1) return 0;
    unsigned char *old_end = (unsigned char *)(have * PAGE);
    if (!heap_begin) {
        wasm_fit_init(&__heap_base, (size_t)(old_end + pages * PAGE - &__heap_base));
        return heap_begin != NULL;
    }
    if (old_end != heap_end) return 0;      /* the heap always ends where memory does */
    size_t add = pages * PAGE;
    tag(old_end, add, 1);
    heap_end = old_end + add;
    wasm_fit_free(old_end + TAG);           /* coalesces with a free last block */
    return 1;
}

void wasm_alloc_init(void) {
    if (heap_begin) return;
    unsigned char *end = (unsigned char *)(__builtin_wasm_memory_size(0) * PAGE);
    if (end > &__heap_base) wasm_fit_init(&__heap_base, (size_t)(end - &__heap_base));
}

void *pf_alloc(size_t n) {
    for (;;) {
        void *p = wasm_fit_alloc(n);
        if (p || !extend(request(n))) return p;
    }
}
void *pf_realloc(void *p, size_t n) {
    if (!p || !n) return p ? wasm_fit_realloc(p, n) : pf_alloc(n);
    for (;;) {
        void *q = wasm_fit_realloc(p, n);
        if (q || !extend(request(n))) return q;
    }
}
void pf_free(void *p) { wasm_fit_free(p); }
