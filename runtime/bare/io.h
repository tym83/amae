#ifndef AMAE_BARE_IO_H
#define AMAE_BARE_IO_H
#include <stdint.h>
static inline void outb(uint16_t port, uint8_t value) { __asm__ volatile("outb %0,%1" :: "a"(value), "Nd"(port)); }
static inline uint8_t inb(uint16_t port) { uint8_t v; __asm__ volatile("inb %1,%0" : "=a"(v) : "Nd"(port)); return v; }
static inline uint64_t rdtsc(void) { uint32_t lo, hi; __asm__ volatile("lfence; rdtsc" : "=a"(lo), "=d"(hi)); return ((uint64_t)hi << 32) | lo; }
void bare_serial_init(void);
void bare_time_init(void);
void bare_cmdline_init(const char *);
#endif
