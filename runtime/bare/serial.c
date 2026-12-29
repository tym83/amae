#include "../platform.h"
#include "../lib/fmt.h"
#include "io.h"
static const uint16_t ports[] = {0x3f8, 0x2f8, 0x3e8, 0x2e8};
/* One lock for the whole machine, shared by every instance. It holds the
 * local APIC id of its owner plus one, so that the machine can let go of the
 * lock of a CPU it stopped. */
static unsigned serial_lock;
static unsigned owner(void) { return (*(volatile uint32_t *)0xfee00020 >> 24) + 1; }
static void lock(void) {
    unsigned me = owner();
    for (;;) {
        unsigned free_lock = 0;
        if (__atomic_compare_exchange_n(&serial_lock, &free_lock, me, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) return;
        __asm__ volatile("pause");
    }
}
void bare_serial_init(void) {
    for (int i = 0; i < 4; i++) {
        uint16_t p = ports[i];
        outb(p + 1, 0); outb(p + 3, 0x80); outb(p, 1); outb(p + 1, 0);
        /* COM1 keeps its FIFOs off: turning them on clears what the world
         * has already sent (bare_world_read), and without them the line
         * holds the next byte back until the last one is read */
        outb(p + 3, 3); outb(p + 2, i ? 0xc7 : 0); outb(p + 4, 0x0b);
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
    lock();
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
    lock();
    int me = bare_me();
    for (int stream = 1; stream <= 3; stream++)
        if (used[me][stream - 1]) {
            lines[me][stream - 1][used[me][stream - 1]++] = '\n';
            line_out(me, stream);
        }
    __atomic_store_n(&serial_lock, 0, __ATOMIC_RELEASE);
}

/* The world on COM1's receive line, up to the end-of-transmission byte. */
__attribute__((weak)) long bare_world_read(char *buf, size_t cap) {
    static int ended;
    size_t n = 0;
    while (!ended && n < cap && (inb(ports[0] + 5) & 1)) {
        uint8_t c = inb(ports[0]);
        if (c == 4) ended = 1;
        else buf[n++] = (char)c;
    }
    if (!n && ended) return -1;
    return (long)n;
}

void bare_log_line(const char *s, size_t n) {
    lock();
    put(3, s, n);
    __atomic_store_n(&serial_lock, 0, __ATOMIC_RELEASE);
}
void bare_serial_release(uint32_t apic, int instance) {
    unsigned held = apic + 1;
    __atomic_compare_exchange_n(&serial_lock, &held, 0, 0, __ATOMIC_RELEASE, __ATOMIC_RELAXED);
    for (int stream = 0; stream < 3; stream++) used[instance][stream] = 0;
}
