#ifndef AMAE_BARE_IO_H
#define AMAE_BARE_IO_H
#include <stddef.h>
#include <stdint.h>
static inline void outb(uint16_t port, uint8_t value) { __asm__ volatile("outb %0,%1" :: "a"(value), "Nd"(port)); }
static inline uint8_t inb(uint16_t port) { uint8_t v; __asm__ volatile("inb %1,%0" : "=a"(v) : "Nd"(port)); return v; }
static inline uint64_t rdtsc(void) { uint32_t lo, hi; __asm__ volatile("lfence; rdtsc" : "=a"(lo), "=d"(hi)); return ((uint64_t)hi << 32) | lo; }
void bare_serial_init(void);
void bare_time_init(void);
void bare_cmdline_init(const char *);
/* Sleep until an interrupt or the deadline: 1 woken by an IPI, 0 at the deadline. */
int bare_wait(uint64_t deadline_ns);
uint64_t bare_next_timer(void);             /* the earliest armed deadline, or UINT64_MAX */
void bare_timer_fired(uint64_t deadline_ns);
_Noreturn void bare_exit(int code);
void bare_time_init_ap(void);
/* Several instances in one image (design 6.4): how many, and which one this
 * CPU runs. Their lines are prefixed with the instance on COM1 to COM3. */
extern int bare_instances;
int bare_me(void);
void bare_flush_lines(void);
/* The machine of slots (design 6.5): the boot CPU's own log line on COM3,
 * a stopped CPU's hold on the serial lock and its half-written lines, and
 * what a slot's program reads with world (NULL: the command line's). */
void bare_log_line(const char *s, size_t n);      /* a whole line to COM3, under the lock */
void bare_serial_release(uint32_t apic, int instance);
const char *bare_env_local(const char *name);
/* The world a bare program hears with `hear world`, the event-to-world hook
 * of the bare platform: up to cap bytes the board has received, 0 when
 * nothing more has come yet, -1 once the world has fallen silent for good.
 * The kernel asks before every event it hands the world and, while a soul
 * waits to hear, once a millisecond. The default (serial.c) reads COM1 and
 * takes byte 0x04, end of transmission, as the end of the world; a board
 * that links its own bare_world_read replaces it. Only an image of one
 * instance has a world; with several, or with slots, the world is silent. */
long bare_world_read(char *buf, size_t cap);
#endif
