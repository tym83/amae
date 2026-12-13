/* Boundary tags with free lists by size class. Every block has a header and
 * a footer containing its aligned total size and an allocation bit; adjacent
 * free blocks are always coalesced. A free block also keeps the links of its
 * list in its payload, so no metadata is allocated outside the caller's
 * region. An allocation looks only at the free blocks of a fitting class and
 * takes the first that fits; in every class above it the first block fits.
 * Lists are last in, first out, so the same calls in the same order give the
 * same addresses on every platform and in every replay. Built with
 * AMAE_ALLOC_STEPS, the allocator counts the blocks and classes an allocation
 * looks at (tests/test_alloc_cost.py). */
#include "alloc.h"
#include <stdint.h>
#include "../lib/mem.h"
#include "../lib/local.h"
#define ALIGN 16u
#define TAG ALIGN
#define MIN_BLOCK (3 * ALIGN)   /* a header, the two links of a free block, a footer */
#define CLASSES 32
struct links { unsigned char *next, *prev; };
static AMAE_INSTANCE_LOCAL unsigned char *heap_begin, *heap_end;
static AMAE_INSTANCE_LOCAL unsigned char *bins[CLASSES];
#ifdef AMAE_ALLOC_STEPS
size_t amae_alloc_steps;
#define STEP() (amae_alloc_steps++)
#else
#define STEP() ((void)0)
#endif
static size_t block_size(const unsigned char *p) { return *(const size_t *)p & ~(size_t)(ALIGN - 1); }
static int allocated(const unsigned char *p) { return *(const size_t *)p & 1; }
static void tag(unsigned char *p, size_t size, int used) {
    *(size_t *)p = size | (size_t)used;
    *(size_t *)(p + size - TAG) = size | (size_t)used;
}
static struct links *links(unsigned char *p) { return (struct links *)(void *)(p + TAG); }
/* Class 0 holds the smallest blocks; each class above holds blocks up to
 * twice as large as the one below it. */
static unsigned class_of(size_t size) {
    unsigned c = 0;
    while (size > MIN_BLOCK && c < CLASSES - 1) { size >>= 1; c++; }
    return c;
}
static void unlink_free(unsigned char *p) {
    struct links *l = links(p);
    if (l->prev) links(l->prev)->next = l->next;
    else bins[class_of(block_size(p))] = l->next;
    if (l->next) links(l->next)->prev = l->prev;
}
static void insert_free(unsigned char *p, size_t size) {
    tag(p, size, 0);
    unsigned c = class_of(size);
    links(p)->next = bins[c];
    links(p)->prev = NULL;
    if (bins[c]) links(bins[c])->prev = p;
    bins[c] = p;
}
/* Frees the block at p of the given size, which may still be tagged as
 * allocated, and coalesces it with free neighbours. */
static void release_block(unsigned char *p, size_t size) {
    if (p + size < heap_end && !allocated(p + size)) {
        unlink_free(p + size);
        size += block_size(p + size);
    }
    if (p > heap_begin && !allocated(p - TAG)) {
        size_t prev = block_size(p - TAG);
        unlink_free(p - prev);
        p -= prev;
        size += prev;
    }
    insert_free(p, size);
}
void bare_alloc_init(void *region, size_t size) {
    uintptr_t base = (uintptr_t)region;
    size_t skip = (size_t)(-base) & (ALIGN - 1);
    heap_begin = heap_end = NULL;
    for (unsigned c = 0; c < CLASSES; c++) bins[c] = NULL;
    if (size < skip || size - skip < MIN_BLOCK) return;
    size = (size - skip) & ~(size_t)(ALIGN - 1);
    heap_begin = (unsigned char *)region + skip;
    heap_end = heap_begin + size;
    insert_free(heap_begin, size);
}
static size_t request(size_t n) {
    if (n > SIZE_MAX - 2 * TAG - (ALIGN - 1)) return 0;
    if (!n) n = 1;
    size_t r = ((n + ALIGN - 1) & ~(size_t)(ALIGN - 1)) + 2 * TAG;
    return r < MIN_BLOCK ? MIN_BLOCK : r;
}
/* Marks the first `wanted` bytes of the block at p, of `size` bytes and not
 * on any list, as allocated, and frees the rest when it can be a block. */
static void split(unsigned char *p, size_t size, size_t wanted) {
    if (size - wanted >= MIN_BLOCK) {
        tag(p, wanted, 1);
        insert_free(p + wanted, size - wanted);
    } else tag(p, size, 1);
}
static void *fit(size_t wanted) {
    unsigned c = class_of(wanted);
    for (unsigned char *p = bins[c]; p; p = links(p)->next) {
        STEP();
        if (block_size(p) >= wanted) {
            size_t size = block_size(p);
            unlink_free(p);
            split(p, size, wanted);
            return p + TAG;
        }
    }
    for (c++; c < CLASSES; c++) {
        STEP();
        unsigned char *p = bins[c];
        if (p) {    /* every block of a higher class is larger than any of class c */
            size_t size = block_size(p);
            unlink_free(p);
            split(p, size, wanted);
            return p + TAG;
        }
    }
    return NULL;
}
void *pf_alloc(size_t n) {
    size_t wanted = request(n);
    if (!wanted) return NULL;
    return fit(wanted);
}
void pf_free(void *ptr) {
    if (!ptr) return;
    unsigned char *p = (unsigned char *)ptr - TAG;
    release_block(p, block_size(p));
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
            release_block(p + wanted, size - wanted);
        }
        return ptr;
    }
    if (p + size < heap_end && !allocated(p + size)) {
        size_t combined = size + block_size(p + size);
        if (combined >= wanted) {
            unlink_free(p + size);
            split(p, combined, wanted);
            return ptr;
        }
    }
    void *next = pf_alloc(n);
    if (!next) return NULL;
    amae_memcpy(next, ptr, old_payload);
    pf_free(ptr);
    return next;
}
