/* The cost of an allocation with a given number of live blocks, for
 * tests/test_alloc_cost.py: runtime/bare/alloc.c built with AMAE_ALLOC_STEPS
 * over a region of 64 MiB. It makes `live` blocks of mixed sizes, frees every
 * third and fills the holes with blocks of other sizes, so free fragments lie
 * between live blocks, then times `rounds` pairs of an allocation and a free
 * of mixed small sizes. Prints "<live> <steps per allocation> <ns per pair>". */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include "bare/alloc.h"

extern size_t amae_alloc_steps;
#define REGION (64u << 20)

static long long now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (long long)t.tv_sec * 1000000000LL + t.tv_nsec;
}

int main(int argc, char **argv) {
    long live = argc > 1 ? atol(argv[1]) : 10, rounds = argc > 2 ? atol(argv[2]) : 100000;
    void *region = malloc(REGION);
    void **blocks = calloc((size_t)live + 1, sizeof *blocks);
    if (!region || !blocks) return 2;
    bare_alloc_init(region, REGION);
    for (long i = 0; i < live; i++)
        if (!(blocks[i] = pf_alloc((size_t)(i * 37 % 200) + 1))) return 3;
    for (long i = 0; i < live; i += 3) { pf_free(blocks[i]); blocks[i] = NULL; }
    for (long i = 0; i < live; i++)     /* the holes are filled again: `live` blocks in all */
        if (!blocks[i] && !(blocks[i] = pf_alloc((size_t)(i * 53 % 300) + 1))) return 3;
    amae_alloc_steps = 0;
    long long best = -1;
    size_t steps = 0;
    for (int pass = 0; pass < 5; pass++) {
        size_t before = amae_alloc_steps;
        long long start = now_ns();
        for (long r = 0; r < rounds; r++) {
            void *p = pf_alloc((size_t)(r * 29 % 120) + 1);
            if (!p) return 4;
            pf_free(p);
        }
        long long took = now_ns() - start;
        if (best < 0 || took < best) best = took;
        steps = amae_alloc_steps - before;
    }
    printf("%ld %.3f %.3f\n", live, (double)steps / (double)rounds, (double)best / (double)rounds);
    return 0;
}
