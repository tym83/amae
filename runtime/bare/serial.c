#include "../platform.h"
#include "../lib/fmt.h"
#include "io.h"
static const uint16_t ports[] = {0x3f8, 0x2f8, 0x3e8, 0x2e8};
/* One lock for the whole machine, shared by every instance. */
static unsigned serial_lock;
void bare_serial_init(void) {
    for (int i = 0; i < 4; i++) {
        uint16_t p = ports[i];
        outb(p + 1, 0); outb(p + 3, 0x80); outb(p, 1); outb(p + 1, 0);
        outb(p + 3, 3); outb(p + 2, 0xc7); outb(p + 4, 0x0b);
    }
}
static void put(int stream, const char *s, size_t n) {
    uint16_t p = ports[stream - 1];
    for (size_t i = 0; i < n; i++) {
        while (!(inb(p + 5) & 0x20)) __asm__ volatile("pause");
        outb(p, (uint8_t)s[i]);
    }
}
/* With several instances, what each says, complains and logs is gathered
 * into lines and written whole, after the instance's number. */
#define LINE 4096
static char lines[4][3][LINE];
static size_t used[4][3];
static void line_out(int me, int stream) {
    char prefix[24];
    int n = amae_snprintf(prefix, sizeof prefix, stream == 3 ? "instance %d: " : "%d: ", me);
    put(stream, prefix, (size_t)n);
    put(stream, lines[me][stream - 1], used[me][stream - 1]);
    used[me][stream - 1] = 0;
}
void pf_write(int stream, const char *s, size_t n) {
    if (stream < 1 || stream > 4) return;
    while (__atomic_exchange_n(&serial_lock, 1, __ATOMIC_ACQUIRE)) __asm__ volatile("pause");
    if (bare_instances <= 1 || stream == 4) put(stream, s, n);
    else {
        int me = bare_me();
        for (size_t i = 0; i < n; i++) {
            lines[me][stream - 1][used[me][stream - 1]++] = s[i];
            if (s[i] == '\n' || used[me][stream - 1] == LINE) line_out(me, stream);
        }
    }
    __atomic_store_n(&serial_lock, 0, __ATOMIC_RELEASE);
}
void bare_flush_lines(void) {
    if (bare_instances <= 1) return;
    while (__atomic_exchange_n(&serial_lock, 1, __ATOMIC_ACQUIRE)) __asm__ volatile("pause");
    int me = bare_me();
    for (int stream = 1; stream <= 3; stream++)
        if (used[me][stream - 1]) {
            lines[me][stream - 1][used[me][stream - 1]++] = '\n';
            line_out(me, stream);
        }
    __atomic_store_n(&serial_lock, 0, __ATOMIC_RELEASE);
}
