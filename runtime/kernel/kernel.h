/* What kernel.c and pf.c of the kernel layer share (docs/design/kernel.md
 * 6.2). The layer exports only the symbols of tests/kernel/symbols.txt, so
 * the two files meet in two structures and not in symbols: the kernel's
 * (Kernel, one in the image) and each processor's (Cpu), which sits at the
 * thread pointer, %fs:0, above the processor's block of runtime state. */
#ifndef AMAE_KERNEL_H
#define AMAE_KERNEL_H
#include <stddef.h>
#include <stdint.h>
#include "so.h"
#include "../platform.h"

#define KL_CPUS 2
#define KL_GRANTS 48
#define KL_BOX 256              /* mailbox entries per processor (6.5) */
#define KL_ARMED 32             /* timers a world may have armed */
#define KL_TLS 16384            /* the runtime's thread-local state, at most */
#define KL_STACK 0x14000        /* a processor's stacks: 64 KiB, then #DF and NMI */
#define KL_STRIDE 0x15000       /* ... with an unmapped guard page beneath */
#define KL_BUDGET 64            /* rounds per pass between two drains */
#define KL_PIECE 65536          /* bytes of a copy or fill per step */
/* Where the kernel keeps its own memory inside its partition. */
#define KL_TABLES_OFFSET 0x800000   /* region "page tables", which Amae fills */
#define KL_TABLES_SIZE 0x800000
#define KL_HEAP_OFFSET 0x1000000    /* region "heap", split between the worlds */
#define KL_EXEC 32                  /* a grant's flag: the image's code */
/* Region "regions": one entry per grant, which lib/kernel/paging.amae maps. */
#define KL_DESC_SIZE 48
#define KL_DESC_BASE 0
#define KL_DESC_LENGTH 8
#define KL_DESC_FLAGS 16
#define KL_DESC_NAME 24
#define KL_DESC_NAME_SIZE 24
#define PF_READ_FLAG 1
#define PF_WRITE_FLAG 2
#define PF_MMIO_FLAG 4
#define PF_PORTS_FLAG 8
#define PF_KERNEL_FLAG 16
#define PF_EXEC_FLAG 32

enum { IRQ_TIMER, IRQ_LETTER, IRQ_WAKE, IRQ_COM3, IRQ_LOST, IRQ_NAMES };

typedef struct {                    /* a private ring from one world to the other */
    volatile uint64_t head, seq, waiting, space, tail, last;
    unsigned char data[0x10000];
} KlRing;

typedef struct Cpu {
    struct Cpu *self;               /* %fs:0 */
    struct Kernel *k;
    int slot, stamped, wedged, answering;
    uint32_t apic, answer[2];
    volatile uint64_t count[IRQ_NAMES], ticks, stamp, head;
    uint64_t tail, lost, answer_id;
    struct { uint32_t vector, count; uint64_t time; } box[KL_BOX];
    uint64_t pm_last, pm_ticks, armed[KL_ARMED];
    int narmed, peer_state, line_no;
    uint64_t peer_epoch, peer_progress, peer_changed, space_seen;
    unsigned char *heap_next, *heap_end;
    uint64_t *free[40];
    const char *soul;
    size_t nline;
    char line[256];
    uint32_t tss[26] __attribute__((aligned(16)));
    unsigned char letter[4096 + 64];
} Cpu;

typedef struct Kernel {
    const unsigned char *boot, *ptable;
    int id, ngrants, ncpus, tables;
    uint64_t base, size, lapic, root, ho_root;
    uint16_t com, pm;
    volatile uint32_t lock;
    volatile uint64_t release, *beat;
    uint32_t apic[KL_CPUS];
    struct { volatile uint64_t epoch, progress; } place[KL_CPUS];
    PfGrant grant[KL_GRANTS];
    char names[KL_GRANTS][KL_DESC_NAME_SIZE];
    unsigned char desc[KL_GRANTS][KL_DESC_SIZE];
    uint64_t ho[4][512] __attribute__((aligned(4096)));  /* the handoff's view: ours and the APIC */
    unsigned char tls[KL_CPUS][KL_TLS + sizeof(Cpu)] __attribute__((aligned(64)));
    KlRing ring[KL_CPUS];
} Kernel;

static inline Cpu *me(void) { Cpu *c; __asm__ volatile("mov %%fs:0, %0" : "=r"(c)); return c; }
static inline uint64_t kl_rd(const void *p, uint64_t off, int n) {
    uint64_t x = 0;
    for (int i = n - 1; i >= 0; i--) x = x << 8 | ((const unsigned char *)p)[off + (uint64_t)i];
    return x;
}
static inline void kl_wr(void *p, uint64_t off, int n, uint64_t x) {
    for (int i = 0; i < n; i++, x >>= 8) ((unsigned char *)p)[off + (uint64_t)i] = (unsigned char)x;
}
static inline uint64_t kl_irq_off(void) {
    uint64_t f;
    __asm__ volatile("pushfq; pop %0; cli" : "=r"(f) : : "memory");
    return f;
}
static inline void kl_irq_restore(uint64_t f) { __asm__ volatile("push %0; popfq" : : "r"(f) : "memory", "cc"); }

/* The kernel layer's functions (6.2), called by kernel.c and pf.c. */
void kl_load_idt(void);
int kl_load_cr3(uint64_t root);
void kl_invlpg(uint64_t address);
void kl_ho_lapic_enable(void);
uint32_t kl_ho_lapic_id(void);
void kl_ho_lapic_eoi(void);
void kl_ho_lapic_timer(uint32_t vector, uint32_t count, uint32_t periodic);
uint32_t kl_ho_lapic_timer_count(void);
int32_t kl_ho_send_ipi(uint32_t apic, uint32_t vector);
int32_t kl_ho_stop_cpus(const void *request);
int32_t kl_ho_start_partition(const void *request);
uint64_t kl_monotonic_ns(void);
uint32_t kl_port_in8(uint16_t port);
uint32_t kl_port_in16(uint16_t port);
uint32_t kl_port_in32(uint16_t port);
void kl_port_out8(uint16_t port, uint32_t x);
void kl_port_out16(uint16_t port, uint32_t x);
void kl_port_out32(uint16_t port, uint32_t x);
void kl_fault_report(uint64_t vector, uint64_t rip, uint64_t address);
#endif
