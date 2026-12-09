/* TSC and LAPIC share one PIT channel-2 calibration interval. The CMOS is
 * sampled consistently at boot; wall time thereafter advances monotonically. */
#include "../platform.h"
#include "io.h"
#include "../lib/local.h"
static volatile uint32_t *const apic = (volatile uint32_t *)0xfee00000;
static uint64_t boot_tsc, tsc_interval;
static uint32_t apic_interval;
static double epoch;
AMAE_INSTANCE_LOCAL volatile uint32_t bare_wakeup;
struct Gate { uint16_t low, selector; uint8_t ist, flags; uint16_t middle; uint32_t high, reserved; } __attribute__((packed));
static struct Gate idt[256];
extern void bare_timer_interrupt(void), bare_spurious_interrupt(void), bare_ipi_interrupt(void);
static void gate(int vector, void (*handler)(void)) {
    uintptr_t p = (uintptr_t)handler;
    idt[vector] = (struct Gate){(uint16_t)p, 8, 0, 0x8e, (uint16_t)(p >> 16), (uint32_t)(p >> 32), 0};
}
static uint8_t cmos(uint8_t index) { outb(0x70, index | 0x80); return inb(0x71); }
static unsigned decoded(unsigned n, unsigned binary) { return binary ? n : (n & 15) + (n >> 4) * 10; }
static double rtc(void) {
    unsigned raw[8], check[8];
    static const uint8_t regs[8] = {0, 2, 4, 7, 8, 9, 0xb, 0x32};
    for (;;) {
        while (cmos(0xa) & 0x80) {}
        for (int i = 0; i < 8; i++) raw[i] = cmos(regs[i]);
        while (cmos(0xa) & 0x80) {}
        int same = 1;
        for (int i = 0; i < 8; i++) { check[i] = cmos(regs[i]); if (check[i] != raw[i]) same = 0; }
        if (same) break;
    }
    unsigned binary = raw[6] & 4;
    unsigned sec = decoded(raw[0], binary), min = decoded(raw[1], binary);
    unsigned hour = decoded(raw[2] & 0x7f, binary);
    if (!(raw[6] & 2)) hour = hour % 12 + (raw[2] & 0x80 ? 12 : 0);
    unsigned day = decoded(raw[3], binary), month = decoded(raw[4], binary);
    unsigned century = decoded(raw[7], binary);
    unsigned year = (century >= 19 && century <= 99 ? century * 100 : 2000) + decoded(raw[5], binary);
    int64_t days = 0;
    for (unsigned y = 1970; y < year; y++) days += 365 + (y % 4 == 0 && (y % 100 != 0 || y % 400 == 0));
    static const unsigned months[] = {31,28,31,30,31,30,31,31,30,31,30,31};
    for (unsigned m = 1; m < month; m++) days += months[m - 1] + (m == 2 && year % 4 == 0 && (year % 100 != 0 || year % 400 == 0));
    days += day - 1;
    outb(0x70, 0); /* Re-enable NMI. */
    return (double)(days * 86400 + hour * 3600 + min * 60 + sec);
}
void bare_time_init(void) {
    outb(0x21, 0xff); outb(0xa1, 0xff); /* Legacy PIC remains masked. */
    gate(0x40, bare_timer_interrupt); gate(0xff, bare_spurious_interrupt);
    gate(0xf1, bare_ipi_interrupt);
    struct { uint16_t size; uintptr_t base; } __attribute__((packed)) desc = {sizeof idt - 1, (uintptr_t)idt};
    __asm__ volatile("lidt %0" :: "m"(desc));
    uint32_t lo, hi;
    __asm__ volatile("rdmsr" : "=a"(lo), "=d"(hi) : "c"(0x1b));
    lo |= 0x800;
    __asm__ volatile("wrmsr" :: "a"(lo), "d"(hi), "c"(0x1b));
    apic[0xf0 / 4] = 0x1ff;
    apic[0x3e0 / 4] = 3; /* Divide by 16. */
    apic[0x320 / 4] = 0x10040; /* Masked one-shot during calibration. */
    uint8_t original = inb(0x61);
    outb(0x61, original & ~3);
    outb(0x43, 0xb0); /* PIT channel 2, mode 0, 11932 ticks. */
    outb(0x42, 11932 & 255); outb(0x42, 11932 >> 8);
    apic[0x380 / 4] = 0xffffffff;
    uint64_t start = rdtsc();
    outb(0x61, (original & ~2) | 1);
    while (!(inb(0x61) & 0x20)) __asm__ volatile("pause");
    tsc_interval = rdtsc() - start;
    apic_interval = 0xffffffff - apic[0x390 / 4];
    outb(0x61, original);
    apic[0x380 / 4] = 0;
    apic[0x320 / 4] = 0x40;
    epoch = rtc(); boot_tsc = rdtsc();
    __asm__ volatile("sti");
}
/* An application processor: the BSP's interrupt table and calibration, its
 * own local APIC. */
void bare_time_init_ap(void) {
    struct { uint16_t size; uintptr_t base; } __attribute__((packed)) desc = {sizeof idt - 1, (uintptr_t)idt};
    __asm__ volatile("lidt %0" :: "m"(desc));
    apic[0xf0 / 4] = 0x1ff;
    apic[0x3e0 / 4] = 3;
    apic[0x380 / 4] = 0;
    apic[0x320 / 4] = 0x40;
}
uint64_t pf_monotonic_ns(void) {
    uint64_t ticks = rdtsc() - boot_tsc;
    /* Quotient/remainder avoids overflow without a libgcc 128-bit divide. */
    const uint64_t interval_ns = UINT64_C(11932) * 1000000000 / 1193182;
    return ticks / tsc_interval * interval_ns + ticks % tsc_interval * interval_ns / tsc_interval;
}
double pf_wall_seconds(void) { return epoch + (double)pf_monotonic_ns() / 1e9; }
int bare_wait(uint64_t deadline) {
    for (;;) {
        __asm__ volatile("cli" ::: "memory");
        if (bare_wakeup) { bare_wakeup = 0; __asm__ volatile("sti"); return 1; }
        uint64_t now = pf_monotonic_ns();
        if (deadline != UINT64_MAX && now >= deadline) { __asm__ volatile("sti"); return 0; }
        if (deadline == UINT64_MAX) {
            apic[0x380 / 4] = 0;
            __asm__ volatile("sti; hlt" ::: "memory");
            continue;
        }
        uint64_t ns = deadline - now;
        if (ns > 1000000000) ns = 1000000000;
        uint64_t ticks = ns * apic_interval / (UINT64_C(11932) * 1000000000 / 1193182);
        if (!ticks) ticks = 1;
        if (ticks > UINT32_MAX) ticks = UINT32_MAX;
        apic[0x380 / 4] = (uint32_t)ticks;
        __asm__ volatile("sti; hlt" ::: "memory");
    }
}
/* Timers the core asked for. A few suffice: the core arms one only when no
 * earlier one is owed. */
static AMAE_INSTANCE_LOCAL uint64_t armed[64];
static AMAE_INSTANCE_LOCAL int narmed;
int pf_timer_set(uint64_t deadline) {
    if (narmed == (int)(sizeof armed / sizeof *armed)) return -11;
    armed[narmed++] = deadline;
    return 0;
}
uint64_t bare_next_timer(void) {
    uint64_t soonest = UINT64_MAX;
    for (int i = 0; i < narmed; i++) if (armed[i] < soonest) soonest = armed[i];
    return soonest;
}
void bare_timer_fired(uint64_t deadline) {
    for (int i = 0; i < narmed; i++) if (armed[i] == deadline) { armed[i] = armed[--narmed]; return; }
}
