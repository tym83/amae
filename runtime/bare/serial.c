#include "../platform.h"
#include "io.h"
static const uint16_t ports[] = {0x3f8, 0x2f8, 0x3e8, 0x2e8};
/* One lock for the whole machine; later instances share this same location. */
static unsigned serial_lock;
void bare_serial_init(void) {
    for (int i = 0; i < 4; i++) {
        uint16_t p = ports[i];
        outb(p + 1, 0); outb(p + 3, 0x80); outb(p, 1); outb(p + 1, 0);
        outb(p + 3, 3); outb(p + 2, 0xc7); outb(p + 4, 0x0b);
    }
}
void pf_write(int stream, const char *s, size_t n) {
    if (stream < 1 || stream > 4) return;
    while (__atomic_exchange_n(&serial_lock, 1, __ATOMIC_ACQUIRE)) __asm__ volatile("pause");
    uint16_t p = ports[stream - 1];
    for (size_t i = 0; i < n; i++) {
        while (!(inb(p + 5) & 0x20)) __asm__ volatile("pause");
        outb(p, (uint8_t)s[i]);
    }
    __atomic_store_n(&serial_lock, 0, __ATOMIC_RELEASE);
}
