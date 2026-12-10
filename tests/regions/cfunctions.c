/* C functions for the `use c function` tests (docs/design/kernel.md 6.3):
 * one of each signature the bridge allows. Freestanding, so the same
 * source links into the hosted program and the bare image. */
#include <stddef.h>
#include <stdint.h>

static int64_t tallied;

void amae_c_tally(int64_t x) { tallied += x; }
int64_t amae_c_tallied(void) { return tallied; }
int64_t amae_c_add(int64_t a, int64_t b) { return a + b; }
double amae_c_half(double x) { return x / 2; }

int64_t amae_c_sum(uint8_t *p, size_t n) {
    int64_t s = 0;
    for (size_t i = 0; i < n; i++) s += p[i];
    return s;
}

/* Write into the bytes they are given: the change is seen through the
 * variable that holds them. */
int64_t amae_c_stamp(int64_t x, uint8_t *p, size_t n) {
    for (size_t i = 0; i < n; i++) p[i] = (uint8_t)(x + (int64_t)i);
    return (int64_t)n;
}

void amae_c_wipe(uint8_t *p, size_t n) {
    for (size_t i = 0; i < n; i++) p[i] = 0;
}

double amae_c_mix(int64_t a, double d, uint8_t *p, size_t n) {
    return (double)a + d + (double)n + (n ? p[0] : 0);
}
