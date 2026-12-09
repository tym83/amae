/* First-fit boundary tags. Every block has a header and a footer containing
 * its aligned total size and an allocation bit. No metadata is allocated
 * outside the caller's region. Adjacent free blocks are always coalesced. */
#include "alloc.h"
#include <stdint.h>
#include "../lib/mem.h"
#include "../lib/local.h"
#define ALIGN 16u
#define TAG ALIGN
#define MIN_BLOCK (3 * ALIGN)
static AMAE_INSTANCE_LOCAL unsigned char *heap_begin, *heap_end;
static size_t block_size(const unsigned char *p) { return *(const size_t *)p & ~(size_t)(ALIGN - 1); }
static int allocated(const unsigned char *p) { return *(const size_t *)p & 1; }
static void tag(unsigned char *p, size_t size, int used) {
    *(size_t *)p = size | (size_t)used;
    *(size_t *)(p + size - TAG) = size | (size_t)used;
}
void bare_alloc_init(void *region, size_t size) {
    uintptr_t base = (uintptr_t)region;
    size_t skip = (size_t)(-base) & (ALIGN - 1);
    heap_begin = heap_end = NULL;
    if (size < skip || size - skip < MIN_BLOCK) return;
    size = (size - skip) & ~(size_t)(ALIGN - 1);
    heap_begin = (unsigned char *)region + skip;
    heap_end = heap_begin + size;
    tag(heap_begin, size, 0);
}
static size_t request(size_t n) {
    if (n > SIZE_MAX - 2 * TAG - (ALIGN - 1)) return 0;
    if (!n) n = 1;
    return ((n + ALIGN - 1) & ~(size_t)(ALIGN - 1)) + 2 * TAG;
}
static void split(unsigned char *p, size_t size, size_t wanted) {
    if (size - wanted >= MIN_BLOCK) {
        tag(p, wanted, 1);
        tag(p + wanted, size - wanted, 0);
    } else tag(p, size, 1);
}
void *pf_alloc(size_t n) {
    size_t wanted = request(n);
    if (!wanted) return NULL;
    for (unsigned char *p = heap_begin; p && p < heap_end; p += block_size(p)) {
        size_t size = block_size(p);
        if (!allocated(p) && size >= wanted) { split(p, size, wanted); return p + TAG; }
    }
    return NULL;
}
void pf_free(void *ptr) {
    if (!ptr) return;
    unsigned char *p = (unsigned char *)ptr - TAG;
    size_t size = block_size(p);
    if (p + size < heap_end && !allocated(p + size)) size += block_size(p + size);
    if (p > heap_begin && !allocated(p - TAG)) {
        size_t prev = block_size(p - TAG);
        p -= prev;
        size += prev;
    }
    tag(p, size, 0);
}
void *pf_realloc(void *ptr, size_t n) {
    if (!ptr) return pf_alloc(n);
    if (!n) { pf_free(ptr); return NULL; }
    size_t wanted = request(n);
    if (!wanted) return NULL;
    unsigned char *p = (unsigned char *)ptr - TAG;
    size_t size = block_size(p);
    size_t old_payload = size - 2 * TAG;
    if (wanted <= size) {
        /* Coalesce the new tail with the existing successor. */
        if (size - wanted >= MIN_BLOCK) {
            tag(p, wanted, 1);
            tag(p + wanted, size - wanted, 1);
            pf_free(p + wanted + TAG);
        }
        return ptr;
    }
    if (p + size < heap_end && !allocated(p + size)) {
        size_t combined = size + block_size(p + size);
        if (combined >= wanted) { split(p, combined, wanted); return ptr; }
    }
    void *next = pf_alloc(n);
    if (!next) return NULL;
    amae_memcpy(next, ptr, old_payload);
    pf_free(ptr);
    return next;
}
