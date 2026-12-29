/* The kernel layer (docs/design/kernel.md 6.2): the entry of the operating
 * system's spec section 5, the descriptor tables, the interrupt stubs, the
 * typed wrappers of the handoff entries, time from the PM timer, port I/O,
 * the check of the page tables Amae built, and the loop that hands one
 * processor's world its events. It decides nothing: rings, the heartbeat
 * letter, the page-table policy and every decision are Amae. */
#include "kernel.h"
#include "../core.h"
#include "../lib/fmt.h"

extern const Program *amae_program(void);
extern unsigned char kl_handoff[], kl_text_start[], kl_text_end[], kl_rodata_end[], kl_data_end[];
extern unsigned char kl_stacks[], kl_image_end[], kl_tls_start[], kl_tls_filesz[], kl_tls_memsz[];
static Kernel K;
static __attribute__((section(".tdata.0anchor"), used)) _Thread_local char anchor = 1;
static uint64_t gdt[9] = {0, 0x00AF9A000000FFFFULL, 0x00CF92000000FFFFULL};
static __attribute__((used)) struct __attribute__((packed)) { uint16_t n; void *at; } gdt_ptr =
        {sizeof gdt - 1, gdt};
static __attribute__((used, aligned(16))) uint64_t idt[512];
static __attribute__((used)) struct __attribute__((packed)) { uint16_t n; void *at; } idt_ptr =
        {sizeof idt - 1, idt};

/* _start (spec section 5): rdi the boot record, rsi the processor slot, rdx
 * the APIC ID. Our GDT, an early IDT of the 32 exceptions (they print the
 * vector and rip on COM3 and halt), the processor's stack, SSE, and
 * no-execute in IA32_EFER, the one MSR the layer writes. */
__asm__(".pushsection .text.start, \"ax\"\n.globl _start\n_start:\n cli\n mov %rdi, %r12\n"
        " mov %rsi, %r13\n mov %rdx, %r14\n lgdt gdt_ptr(%rip)\n pushq $8\n lea 1f(%rip), %rax\n"
        " push %rax\n lretq\n1: mov $16, %eax\n mov %eax, %ds\n mov %eax, %es\n mov %eax, %ss\n"
        " xor %eax, %eax\n mov %eax, %fs\n mov %eax, %gs\n lea idt(%rip), %rdi\n"
        " lea stubs(%rip), %rsi\n xor %ecx, %ecx\n2: mov %rsi, %rax\n mov %ax, (%rdi)\n"
        " movw $8, 2(%rdi)\n movw $0x8e00, 4(%rdi)\n shr $16, %rax\n mov %ax, 6(%rdi)\n"
        " shr $16, %rax\n mov %eax, 8(%rdi)\n movl $0, 12(%rdi)\n add $16, %rdi\n add $16, %rsi\n"
        " inc %ecx\n cmp $32, %ecx\n jb 2b\n lidt idt_ptr(%rip)\n cmp $2, %r13\n jae 3f\n"
        " lea kl_stacks(%rip), %rsp\n mov %r13, %rax\n imul $0x15000, %rax\n add %rax, %rsp\n"
        " add $0x11000, %rsp\n mov %cr0, %rax\n and $~4, %rax\n or $0x10002, %rax\n"
        " mov %rax, %cr0\n mov %cr4, %rax\n or $0x600, %rax\n mov %rax, %cr4\n"
        " mov $0xc0000080, %ecx\n mov $0xd00, %eax\n xor %edx, %edx\n wrmsr\n mov %r12, %rdi\n"
        " mov %r13, %rsi\n mov %r14, %rdx\n call kernel_main\n3: cli\n hlt\n jmp 3b\n"
        ".popsection\n");

/* The stubs, 16 bytes each: exceptions 0 to 31, then the timer, a letter,
 * the other processor's wake-up and the spurious vector. They save the
 * registers and the FP state and call isr with the frame. */
#define STUB(v, code) ".p2align 4\n" code "pushq $" #v "\n jmp common\n"
#define E(v) STUB(v, "")
#define N(v) STUB(v, "pushq $0\n")
__asm__(".pushsection .text\n.p2align 4\nstubs:\n"
        N(0) N(1) N(2) N(3) N(4) N(5) N(6) N(7) E(8) N(9) E(10) E(11) E(12) E(13) E(14) N(15)
        N(16) E(17) N(18) N(19) N(20) E(21) N(22) N(23) N(24) N(25) N(26) N(27) N(28) E(29) E(30)
        N(31) N(0x20) N(0xf0) N(0xf1) N(0xff)
        "common:\n push %rax\n push %rbx\n push %rcx\n push %rdx\n push %rsi\n push %rdi\n"
        " push %rbp\n push %r8\n push %r9\n push %r10\n push %r11\n push %r12\n push %r13\n"
        " push %r14\n push %r15\n mov %rsp, %rdi\n mov %rsp, %rbx\n and $-16, %rsp\n"
        " sub $512, %rsp\n fxsave (%rsp)\n call isr\n fxrstor (%rsp)\n mov %rbx, %rsp\n"
        " pop %r15\n pop %r14\n pop %r13\n pop %r12\n pop %r11\n pop %r10\n pop %r9\n pop %r8\n"
        " pop %rbp\n pop %rdi\n pop %rsi\n pop %rdx\n pop %rcx\n pop %rbx\n pop %rax\n"
        " add $16, %rsp\n iretq\n.popsection\n");
extern char stubs[];

static void gate(int v, int stub, int ist) {
    uint64_t a = (uint64_t)stubs + 16 * (uint64_t)stub;
    idt[2 * v] = (a & 0xFFFF) | 8 << 16 | (uint64_t)(0x8E00 | ist) << 32 | (a >> 16 & 0xFFFF) << 48;
    idt[2 * v + 1] = a >> 32;
}

void kl_load_idt(void) {
    gate(2, 2, 2);
    gate(8, 8, 1);
    gate(VEC_TIMER, 32, 0);
    gate(VEC_LETTER, 33, 0);
    gate(VEC_WAKE, 34, 0);
    gate(VEC_SPURIOUS, 35, 0);
    __asm__ volatile("lidt %0" : : "m"(idt_ptr));
}

void kl_invlpg(uint64_t address) { __asm__ volatile("invlpg (%0)" : : "r"(address) : "memory"); }

/* The one function that writes CR3 (the operating system's checker names
 * it): write protection on for the kernel too, then the tables. */
static __attribute__((noinline)) void paging_load(uint64_t root) {
    __asm__ volatile("mov %%cr0, %%rax; or $0x10000, %%rax; mov %%rax, %%cr0; mov %0, %%cr3"
                     : : "r"(root) : "rax", "memory");
}

/* The handoff entries run with the APIC page mapped, which Amae's tables
 * never map: in the handoff's view, with interrupts off. */
static inline __attribute__((always_inline)) uint64_t ho(int fn, uint64_t a, uint64_t b,
        uint64_t c) {
    uint64_t f = kl_irq_off(), old = 0, r;
    if (K.ho_root) { __asm__ volatile("mov %%cr3, %0" : "=r"(old)); paging_load(K.ho_root); }
    r = ((uint64_t (*)(uint64_t, uint64_t, uint64_t))(void *)(kl_handoff + fn))(a, b, c);
    if (old) paging_load(old);
    kl_irq_restore(f);
    return r;
}
void kl_ho_lapic_enable(void) { ho(HANDOFF_FN_LAPIC_ENABLE, 0, 0, 0); }
uint32_t kl_ho_lapic_id(void) { return (uint32_t)ho(HANDOFF_FN_LAPIC_ID, 0, 0, 0); }
void kl_ho_lapic_eoi(void) { ho(HANDOFF_FN_LAPIC_EOI, 0, 0, 0); }
void kl_ho_lapic_timer(uint32_t v, uint32_t n, uint32_t periodic) { ho(HANDOFF_FN_LAPIC_TIMER, v,
        n, periodic); }
uint32_t kl_ho_lapic_timer_count(void) { return (uint32_t)ho(HANDOFF_FN_LAPIC_TIMER_COUNT, 0, 0,
        0); }
int32_t kl_ho_send_ipi(uint32_t apic, uint32_t v) { return (int32_t)ho(HANDOFF_FN_SEND_IPI, apic,
        v, 0); }
__attribute__((noinline)) int32_t kl_ho_stop_cpus(const void *q) {
    return (int32_t)ho(HANDOFF_FN_STOP_CPUS, (uint64_t)q, 0, 0);
}
__attribute__((noinline)) int32_t kl_ho_start_partition(const void *q) {
    return (int32_t)ho(HANDOFF_FN_START_PARTITION, (uint64_t)q, 0, 0);
}

uint32_t kl_port_in8(uint16_t p) { uint8_t v; __asm__ volatile("inb %1, %0" : "=a"(v)
        : "Nd"(p)); return v; }
uint32_t kl_port_in16(uint16_t p) { uint16_t v; __asm__ volatile("inw %1, %0" : "=a"(v)
        : "Nd"(p)); return v; }
uint32_t kl_port_in32(uint16_t p) { uint32_t v; __asm__ volatile("inl %1, %0" : "=a"(v)
        : "Nd"(p)); return v; }
void kl_port_out8(uint16_t p, uint32_t x) { __asm__ volatile("outb %0, %1" : : "a"((uint8_t)x),
        "Nd"(p)); }
void kl_port_out16(uint16_t p, uint32_t x) { __asm__ volatile("outw %0, %1" : : "a"((uint16_t)x),
        "Nd"(p)); }
void kl_port_out32(uint16_t p, uint32_t x) { __asm__ volatile("outl %0, %1" : : "a"(x), "Nd"(p)); }

/* The PM timer the partition is granted (3.579545 MHz), extended past its
 * 24 bits on every reading; the timer interrupt reads it ten times a second. */
uint64_t kl_monotonic_ns(void) {
    Cpu *c = me();
    uint64_t f = kl_irq_off(), now = kl_port_in32(K.pm);
    c->pm_ticks += (now - c->pm_last) & 0xFFFFFF;
    c->pm_last = now;
    uint64_t t = c->pm_ticks;
    kl_irq_restore(f);
    return t / 3579545 * 1000000000ULL + t % 3579545 * 1000000000ULL / 3579545;
}

static void com3(const char *s, size_t n) {
    uint16_t port = K.com ? K.com : (uint16_t)COM_TABLE;
    for (size_t i = 0; i < n; i++) {
        while (!(kl_port_in8((uint16_t)(port + 5)) & 0x20)) __asm__ volatile("pause");
        kl_port_out8(port, (uint8_t)s[i]);
    }
}

/* A whole line on COM3 under the lock, which interrupts cannot break into. */
static void line(const char *s, size_t n) {
    uint64_t f = kl_irq_off();
    while (__atomic_exchange_n(&K.lock, 1, __ATOMIC_ACQUIRE)) __asm__ volatile("pause");
    com3(s, n);
    __atomic_store_n(&K.lock, 0, __ATOMIC_RELEASE);
    kl_irq_restore(f);
}

static int has_cpu(void) { uint16_t s; __asm__ volatile("mov %%fs, %0" : "=r"(s)); return s != 0; }

void kl_fault_report(uint64_t vector, uint64_t rip, uint64_t address) {
    char b[200];
    Cpu *c = has_cpu() ? me() : 0;
    int n = amae_snprintf(b, sizeof b,
            "FAULT kernel=relations cpu=%d vector=%llu rip=%llx address=%llx soul=%s line=%d%s%s\n",
                          c ? c->slot : -1, (unsigned long long)vector, (unsigned long long)rip,
                          (unsigned long long)address, c && c->soul ? c->soul : "-",
                                  c ? c->line_no : 0, c && c->line_file ? " file=" : "",
                                  c && c->line_file ? c->line_file : "");
    line(b, (size_t)n);
}

static _Noreturn void stop(const char *why) {
    char b[288];
    line(b, (size_t)amae_snprintf(b, sizeof b, "STOP kernel=relations cpu=%d %s\n",
            has_cpu() ? me()->slot : -1, why));
    for (;;) __asm__ volatile("cli; hlt");
}

/* Interrupts (6.5): count the vector, put an entry into the mailbox, let
 * processor 0's timer advance the beat word once a second while heart
 * keeps sending, and acknowledge every vector through the handoff code. */
static __attribute__((used, noinline, noclone)) void isr(uint64_t *f) {
    uint64_t v = f[15], cr2;
    if (v < 32) {
        __asm__ volatile("mov %%cr2, %0" : "=r"(cr2));
        kl_fault_report(v, f[17], cr2);
        for (;;) __asm__ volatile("cli; hlt");
    }
    Cpu *c = me();
    int n = v == VEC_TIMER ? IRQ_TIMER : v == VEC_LETTER ? IRQ_LETTER : v == VEC_WAKE
            ? IRQ_WAKE : -1;
    if (n >= 0) {
        uint64_t count = ++c->count[n];
        if (c->head - c->tail < KL_BOX) {
            c->box[c->head % KL_BOX].vector = (uint32_t)v;
            c->box[c->head % KL_BOX].count = (uint32_t)count;
            c->box[c->head % KL_BOX].time = kl_monotonic_ns();
            c->head++;
        } else {
            c->count[IRQ_LOST]++;
        }
    }
    if (n == IRQ_TIMER && c->slot == 0 && ++c->ticks % TICK_HZ == 0) {
        if (c->stamped && c->ticks - c->stamp <= WEDGE_TICKS) {
            __atomic_add_fetch(K.beat, 1, __ATOMIC_RELEASE);
            c->wedged = 0;
        } else if (c->stamped && !c->wedged) {
            char b[80];
            c->wedged = 1;
            line(b, (size_t)amae_snprintf(b, sizeof b, "WEDGE cpu=0 since=%llu\n",
                    (unsigned long long)*K.beat));
        }
    }
    if (v != VEC_SPURIOUS) kl_ho_lapic_eoi();
}

/* The page tables Amae built (6.4): every leaf inside one grant with at most
 * its rights, executable only in the image's code, table pages only in
 * region "page tables", which no leaf maps writable; nothing else, so
 * neither the APIC page nor another partition. */
static const PfGrant *covering(uint64_t lo, uint64_t len) {
    for (int i = 0; i < K.ngrants; i++) {
        const PfGrant *g = &K.grant[i];
        if (!(g->flags & PF_PORTS) && (uint64_t)g->base <= lo
                && lo + len <= (uint64_t)g->base + g->length) return g;
    }
    return 0;
}

static int walk(uint64_t table, int level) {
    if (covering(table, 4096) != &K.grant[K.tables]) return -1;
    const uint64_t *e = (const uint64_t *)table;
    for (int i = 0; i < 512; i++) {
        uint64_t x = e[i];
        if (!(x & 1)) continue;
        if (x & 4) return -1;
        if (level > 1 && !(x & 0x80)) {
            if (walk(x & 0x000FFFFFFFFFF000ULL, level - 1)) return -1;
            continue;
        }
        uint64_t len = 1ULL << (12 + 9 * (level - 1)), a = x & 0x000FFFFFFFFFF000ULL & ~(len - 1);
        const PfGrant *g = covering(a, len);
        if (!g || level == 4) return -1;
        int w = (x & 2) != 0, exec = !(x >> 63);
        if ((w && (!(g->flags & PF_WRITE) || g == &K.grant[K.tables] || (g->flags & KL_EXEC))) ||
            (exec && !(g->flags & KL_EXEC)))
            return -1;
    }
    return 0;
}

/* The handoff's view: a copy of the path to the APIC page, which maps it. */
static uint64_t ho_view(uint64_t root) {
    uint64_t a = K.lapic, *from = (uint64_t *)root;
    for (int l = 0; l < 4; l++) {
        int i = (int)(a >> (39 - 9 * l) & 511);
        for (int j = 0; j < 512; j++) K.ho[l][j] = from ? from[j] : 0;
        if (l == 3) { K.ho[3][i] = a | 0x1B | 1ULL << 63; break; }
        from = (K.ho[l][i] & 1)
                && !(K.ho[l][i] & 0x80) ? (uint64_t *)(K.ho[l][i] & 0x000FFFFFFFFFF000ULL) : 0;
        K.ho[l][i] = (uint64_t)K.ho[l + 1] | 3;
    }
    return (uint64_t)K.ho[0];
}

int kl_load_cr3(uint64_t root) {
    if (root & 4095 || walk(root, 4)) return -1;
    if (root != K.root || !K.ho_root) {
        K.ho_root = 0;
        K.ho_root = ho_view(root);
    }
    paging_load(root);
    K.root = root;
    return 0;
}

static void grant(const char *name, uint64_t base, uint64_t len, unsigned flags) {
    if (K.ngrants == KL_GRANTS || !len) return;
    int i = K.ngrants++;
    PfGrant *g = &K.grant[i];
    unsigned char *d = K.desc[i];
    size_t n = 0;
    for (; name[n]
            && n < KL_DESC_NAME_SIZE - 1; n++) K.names[i][n] = d[KL_DESC_NAME + n] =
                    (unsigned char)name[n];
    g->name = K.names[i];
    g->nlen = n;
    g->base = flags & PF_PORTS ? 0 : (unsigned char *)base;
    g->first = base;
    g->length = len;
    g->flags = flags;
    kl_wr(d, KL_DESC_BASE, 8, base);
    kl_wr(d, KL_DESC_LENGTH, 8, len);
    kl_wr(d, KL_DESC_FLAGS, 4, flags);
}

/* The boot record's version and bounds, then the grants of the partition
 * record (6.4): its regions by the spec's names, the ports of its devices,
 * and the kernel's own memory, which page tables map and `region` does not.
 * A refusal names each value it read beside the one it expected, so the
 * starter can tell a moved table from a changed magic or version. */
typedef unsigned long long Ull;
static char refusal[200];
static const char *setup(const unsigned char *b) {
    const unsigned char *t = (const unsigned char *)kl_rd(b, SO_BOOTINFO_PTABLE, 8);
    uint64_t bmagic = kl_rd(b, SO_BOOTINFO_MAGIC, 8), at = (uint64_t)t,
            bwant = (uint64_t)BOOTINFO_MAGIC_HI << 32 | BOOTINFO_MAGIC_LO,
            want = (uint64_t)PTABLE_MAGIC_HI << 32 | PTABLE_MAGIC_LO;
    if (bmagic != bwant) return amae_snprintf(refusal, sizeof refusal,
            "boot record without its magic: record=%llx magic=%llx want=%llx",
            (Ull)(uint64_t)b, (Ull)bmagic, (Ull)bwant), refusal;
    /* a record that names another table is not read through */
    uint64_t magic = at == PTABLE_ADDR ? kl_rd(t, SO_PTABLE_MAGIC, 8) : 0,
            version = at == PTABLE_ADDR ? kl_rd(t, SO_PTABLE_SPEC_VERSION, 4) : 0;
    if (at != PTABLE_ADDR || magic != want || version != SPEC_VERSION)
        return amae_snprintf(refusal, sizeof refusal, "partition table of another version: "
                "record=%llx table=%llx want=%llx magic=%llx want=%llx version=%llu want=%llu",
                (Ull)(uint64_t)b, (Ull)at, (Ull)PTABLE_ADDR, (Ull)magic, (Ull)want, (Ull)version,
                (Ull)SPEC_VERSION), refusal;
    int k = (int)kl_rd(b, SO_BOOTINFO_KERNEL, 4), nr = (int)kl_rd(t, SO_PTABLE_NREGION, 1);
    int nd = (int)kl_rd(t, SO_PTABLE_NDEVICE, 1);
    if (k >= (int)kl_rd(t, SO_PTABLE_NPART,
            1) || k > 2 || nr > 32 || nd > 8) return "partition table out of bounds";
    const unsigned char *p = t + SO_PTABLE_PARTS + (uint64_t)k * SIZEOF_SO_PARTITION;
    K.base = kl_rd(p, SO_PARTITION_BASE, 8);
    K.size = kl_rd(p, SO_PARTITION_SIZE, 8);
    K.ncpus = (int)kl_rd(b, SO_BOOTINFO_NCPUS, 4);
    if (K.base != kl_rd(b, SO_BOOTINFO_PART_BASE, 8) || K.size != kl_rd(b, SO_BOOTINFO_PART_SIZE,
            8) ||
        (uint64_t)b != K.base + PART_BOOTINFO_OFFSET || K.ncpus < 1 || K.ncpus > KL_CPUS ||
        (uint64_t)kl_text_start < K.base + PART_IMAGE_OFFSET
                || (uint64_t)kl_image_end > K.base + KL_TABLES_OFFSET ||
        K.size <= KL_HEAP_OFFSET + 0x1000000)
        return "boot record does not match the partition";
    K.boot = b;
    K.ptable = t;
    K.id = k;
    K.com = (uint16_t)kl_rd(p, SO_PARTITION_COM_PORT, 2);
    K.lapic = kl_rd(t, SO_PTABLE_LAPIC_BASE, 8);
    for (int i = 0; i < K.ncpus; i++) K.apic[i] = (uint32_t)kl_rd(b,
            SO_BOOTINFO_APIC_IDS + 4 * (uint64_t)i, 4);
    char nm[KL_DESC_NAME_SIZE];
    for (int i = 0; i < nr; i++) {
        const unsigned char *r = t + SO_PTABLE_REGIONS + (uint64_t)i * SIZEOF_SO_REGION;
        uint64_t type = kl_rd(r, SO_REGION_TYPE, 4), rb = kl_rd(r, SO_REGION_BASE, 8),
                rl = kl_rd(r, SO_REGION_SIZE, 8);
        int wr = (int)kl_rd(r, SO_REGION_WRITER, 1), s = (int)kl_rd(r, SO_REGION_SRC, 1);
        int d = (int)kl_rd(r, SO_REGION_DST, 1);
        unsigned f = wr == k || wr == (int)KERNEL_ALL ? PF_READ | PF_WRITE : kl_rd(r,
                SO_REGION_READERS, 1) >> k & 1 ? PF_READ : 0;
        if (type == REGION_PTABLE && kl_rd(t, SO_PTABLE_LEADER, 1) != (uint64_t)k) f &= PF_READ;
        if (!f || type == REGION_LAPIC || type == REGION_LOWPAGES) continue;
        if (type == REGION_PTABLE) grant("partition table", rb, rl, f);
        if (type == REGION_STATUS) {
            amae_snprintf(nm, sizeof nm, s == k ? "status page" : "status page %d", s);
            grant(nm, rb, rl, f);
            if (s == k) K.beat = (volatile uint64_t *)(rb + SO_STATUS_BEAT);
        }
        if (type == REGION_RING_PRODUCER) {
            grant((amae_snprintf(nm, sizeof nm, "ring %d to %d header", s, d), nm), rb, 0x1000, f);
            grant((amae_snprintf(nm, sizeof nm, "ring %d to %d data", s, d), nm),
                    rb + RING_DATA_OFFSET, RING_DATA_SIZE, f);
        }
        if (type == REGION_RING_CONSUMER) grant((amae_snprintf(nm, sizeof nm,
                "ring %d to %d consumer", s, d), nm), rb, rl, f);
        if (type == REGION_CONTEXT) grant((amae_snprintf(nm, sizeof nm,
                s == k ? "context" : "context %d", s), nm), rb, rl, f);
        if (type == REGION_IMAGES) grant("image store", rb, rl, f);
        if (type == REGION_BUILD) grant("build mailbox", rb, rl, f);
        if (type == REGION_DEVICE) grant("storage", rb, rl, f | PF_MMIO);
    }
    for (int i = 0; i < nd; i++) {
        const unsigned char *v = t + SO_PTABLE_DEVICES + (uint64_t)i * SIZEOF_SO_DEVICE;
        uint64_t type = kl_rd(v, SO_DEVICE_TYPE, 4), port = kl_rd(v, SO_DEVICE_PORT, 2),
                own = kl_rd(v, SO_DEVICE_OWNER, 1);
        int mine = own == (uint64_t)k || own == KERNEL_ALL;
        if (type == DEV_UART16550 && own == (uint64_t)k) grant("com3", port, 8,
                PF_PORTS | PF_READ | PF_WRITE);
        if (type == DEV_PMTIMER && mine) { K.pm = (uint16_t)port; grant("pm timer", port, 4,
                PF_PORTS | PF_READ); }
        if (type == DEV_RESET) grant("reset", port, 1, PF_PORTS | PF_READ | PF_WRITE);
        if (type == DEV_VIRTIO_BLK && own == (uint64_t)k) grant("pci", 0xCF8, 8,
                PF_PORTS | PF_READ | PF_WRITE);
    }
    if (!K.pm || !K.beat) return "partition record without a PM timer or a status page";
    grant("boot record", (uint64_t)b, 4096, PF_READ);
    K.tables = K.ngrants;
    grant("page tables", K.base + KL_TABLES_OFFSET, KL_TABLES_SIZE, PF_READ | PF_WRITE);
    grant("image text", (uint64_t)kl_text_start, (uint64_t)(kl_text_end - kl_text_start),
            PF_READ | PF_KERNEL | KL_EXEC);
    grant("image rodata", (uint64_t)kl_text_end, (uint64_t)(kl_rodata_end - kl_text_end),
            PF_READ | PF_KERNEL);
    grant("image data", (uint64_t)kl_rodata_end, (uint64_t)(kl_data_end - kl_rodata_end),
            PF_READ | PF_WRITE | PF_KERNEL);
    for (int i = 0; i < K.ncpus; i++)
        grant((amae_snprintf(nm, sizeof nm, "stack %d", i), nm),
                (uint64_t)kl_stacks + KL_STRIDE * (uint64_t)i + 4096,
              KL_STACK, PF_READ | PF_WRITE | PF_KERNEL);
    grant("scratch", K.base + PART_SCRATCH_OFFSET, PART_SCRATCH_SIZE,
            PF_READ | PF_WRITE | PF_KERNEL);
    grant("heap", K.base + KL_HEAP_OFFSET, K.size - KL_HEAP_OFFSET, PF_READ | PF_WRITE | PF_KERNEL);
    grant("regions", (uint64_t)K.desc, (uint64_t)(K.ngrants + 1) * KL_DESC_SIZE, PF_READ);
    return 0;
}

/* This processor's runtime state under %fs, its Cpu at the thread pointer,
 * its TSS with the #DF and NMI stacks, its half of the heap. */
static void processor(int slot, uint32_t apic) {
    size_t filesz = (size_t)kl_tls_filesz, memsz = (size_t)kl_tls_memsz;
    int64_t off;
    __asm__("movq $anchor@tpoff, %0" : "=r"(off));
    unsigned char *block = K.tls[slot];
    if (memsz > KL_TLS
            || (uint64_t)-off > KL_TLS) stop("the runtime's thread-local state outgrew its block");
    Cpu *c = (Cpu *)(block + KL_TLS);
    for (size_t i = 0; i < memsz; i++) block[KL_TLS + off + (int64_t)i] = i < filesz
            ? kl_tls_start[i] : 0;
    c->self = c;
    c->k = &K;
    c->slot = slot;
    c->apic = apic;
    uint64_t half = (K.size - KL_HEAP_OFFSET) / (uint64_t)K.ncpus,
            top = (uint64_t)kl_stacks + KL_STRIDE * (uint64_t)slot;
    c->heap_next = (unsigned char *)(K.base + KL_HEAP_OFFSET + half * (uint64_t)slot);
    c->heap_end = c->heap_next + half;
    kl_wr(c->tss, 36, 8, top + KL_STRIDE - 0x2000);
    kl_wr(c->tss, 44, 8, top + KL_STRIDE);
    kl_wr(c->tss, 102, 2, 104);
    uint64_t a = (uint64_t)c, t = (uint64_t)c->tss;
    gdt[3 + slot] = 0x00CF92000000FFFFULL | (a & 0xFFFFFF) << 16 | (a >> 24 & 0xFF) << 56;
    gdt[5 + 2 * slot] = 103 | (t & 0xFFFFFF) << 16 | 0x89ULL << 40 | (t >> 24 & 0xFF) << 56;
    gdt[6 + 2 * slot] = t >> 32;
    __asm__ volatile("mov %0, %%fs; ltr %1" : : "r"((uint16_t)(8 * (3 + slot))),
            "r"((uint16_t)(8 * (5 + 2 * slot))));
    K.place[slot].epoch = kl_rd(K.ptable,
            SO_PTABLE_PARTS + (uint64_t)K.id * SIZEOF_SO_PARTITION + SO_PARTITION_BOOTS, 4) + 1;
    c->pm_last = kl_port_in32(K.pm);
}

static int deliver(World *w, uint32_t kind, uint64_t number, uint32_t state, const void *b,
        size_t n) {
    AmaeEvent e = {kind, kl_monotonic_ns(), number, state, b, n};
    return amae_world_event(w, &e);
}

/* The other world of this kernel: presence by its progress, room again in
 * our ring, and its letters, framed as in spec section 2. */
static int peer(World *w, Cpu *c, int *r) {
    int other = 1 - c->slot, any = 0;
    uint64_t now = kl_monotonic_ns(), ep = __atomic_load_n(&K.place[other].epoch, __ATOMIC_ACQUIRE);
    uint64_t pr = __atomic_load_n(&K.place[other].progress, __ATOMIC_ACQUIRE);
    if (!ep || K.ncpus < 2) return 0;
    if (ep != c->peer_epoch || pr != c->peer_progress) {
        any = ep != c->peer_epoch || c->peer_state != 1;
        c->peer_epoch = ep;
        c->peer_progress = pr;
        c->peer_changed = now;
        if (any) { c->peer_state = 1; *r = deliver(w, AMAE_EVENT_PRESENCE, (uint64_t)other, 1, 0,
                0); }
    } else if (c->peer_state == 1 && now - c->peer_changed > AMAE_ABSENCE_NS) {
        c->peer_state = 0;
        *r = deliver(w, AMAE_EVENT_PRESENCE, (uint64_t)other, 0, 0, 0);
        any = 1;
    }
    uint64_t space = __atomic_load_n(&K.ring[c->slot].space, __ATOMIC_ACQUIRE);
    if (space != c->space_seen && *r < AMAE_EXIT_BASE) {
        c->space_seen = space;
        *r = deliver(w, AMAE_EVENT_SPACE, (uint64_t)other, 0, 0, 0);
        any = 1;
    }
    KlRing *in = &K.ring[other];
    int took = 0;
    while (*r < AMAE_EXIT_BASE && amae_world_takes(w, (uint32_t)other) &&
           in->tail < __atomic_load_n(&in->head, __ATOMIC_ACQUIRE)) {
        for (int i = 0; i < 32; i++) c->letter[i] =
                in->data[(in->tail + (uint64_t)i) % sizeof in->data];
        uint64_t n = kl_rd(c->letter, SO_LETTER_PAYLOAD_LEN, 4), seq = kl_rd(c->letter,
                SO_LETTER_SEQ, 8);
        if (kl_rd(c->letter, SO_LETTER_VERSION,
                2) != LETTER_VERSION || n > LETTER_MAX_PAYLOAD || seq != in->last + 1)
            stop("the private ring between the two worlds is corrupted");
        for (uint64_t i = 0; i < n; i++) c->letter[32 + i] =
                in->data[(in->tail + 32 + i) % sizeof in->data];
        in->last = seq;
        __atomic_store_n(&in->tail, in->tail + ((32 + n + 63) & ~63ULL), __ATOMIC_RELEASE);
        took = any = 1;
        *r = deliver(w, AMAE_EVENT_LETTER, (uint64_t)other, 1, c->letter + 32, (size_t)n);
    }
    if (took && __atomic_load_n(&in->waiting, __ATOMIC_ACQUIRE)) {
        __atomic_add_fetch(&in->space, 1, __ATOMIC_RELEASE);
        kl_ho_send_ipi(K.apic[other], VEC_WAKE);
    }
    return any;
}

/* One processor's world: a pass of rounds after every drain of the mailbox,
 * the other world's letters and the timers, and hlt
 * while every soul waits. A world that ends stops its processor. */
static _Noreturn void run(Cpu *c) {
    static char name[] = "relations", patience[] = "--patience=0";
    char *argv[] = {name, patience, 0};
    World *w;
    int r = amae_world_start(&w, amae_program(), 2, argv, KL_BUDGET);
    if (r < AMAE_EXIT_BASE) r = deliver(w, AMAE_EVENT_CONTINUE, 0, 0, 0, 0);
    for (;;) {
        if (r >= AMAE_EXIT_BASE) {
            char b[64];
            stop((amae_snprintf(b, sizeof b, "the world ended with %d", r - AMAE_EXIT_BASE), b));
        }
        __atomic_add_fetch(&K.place[c->slot].progress, 1, __ATOMIC_RELEASE);
        int any = r == AMAE_MORE;
        if (c->tail != c->head) { c->tail = c->head; any = 1; }
        if (c->count[IRQ_LOST] != c->lost) {
            char b[64];
            c->lost = c->count[IRQ_LOST];
            line(b, (size_t)amae_snprintf(b, sizeof b, "MAILBOX cpu=%d lost=%llu\n", c->slot,
                    (unsigned long long)c->lost));
        }
        any |= peer(w, c, &r);
        uint64_t now = kl_monotonic_ns();
        for (int i = 0; i < c->narmed && r < AMAE_EXIT_BASE; i++)
            if (c->armed[i] <= now) {
                uint64_t at = c->armed[i];
                c->armed[i--] = c->armed[--c->narmed];
                r = deliver(w, AMAE_EVENT_TIMER, at, 0, 0, 0);
                any = 1;
            }
        if (r >= AMAE_EXIT_BASE) continue;
        if (any) { r = deliver(w, AMAE_EVENT_CONTINUE, 0, 0, 0, 0); continue; }
        __asm__ volatile("cli");
        if (c->tail == c->head) __asm__ volatile("sti; hlt" : : : "memory");
        __asm__ volatile("sti");
    }
}

/* Entered on every processor of the partition (spec section 5). Processor 0
 * checks the boot record and makes the grants; processor 1 waits for the
 * release word, which processor 0 stores once its soul on entry has loaded
 * the page tables, and then loads the same tables. */
void kernel_main(const unsigned char *boot, uint64_t slot, uint64_t apic) {
    if (slot == 0) {
        const char *bad = setup(boot);
        if (bad) stop(bad);
    } else {
        while (!__atomic_load_n(&K.release, __ATOMIC_ACQUIRE)) __asm__ volatile("pause");
    }
    processor((int)slot, (uint32_t)apic);
    kl_load_idt();
    if (slot && kl_load_cr3(K.root)) stop("the page tables were refused on processor 1");
    kl_ho_lapic_enable();
    kl_ho_lapic_timer(VEC_TIMER | 0x10000, 0xFFFFFFFFu, 0);
    uint64_t t0 = kl_monotonic_ns();
    uint32_t c0 = kl_ho_lapic_timer_count();
    while (kl_monotonic_ns() - t0 < 50000000) __asm__ volatile("pause");
    uint32_t per_second = (c0 - kl_ho_lapic_timer_count()) * 20;
    kl_ho_lapic_timer(VEC_TIMER, per_second / TICK_HZ, 1);
    char b[96];
    line(b, (size_t)amae_snprintf(b, sizeof b, "CPU kernel=relations cpu=%d apic=%u timer=%u\n",
            (int)slot,
                                  (unsigned)apic, per_second));
    __asm__ volatile("sti");
    run(me());
}

/* C-call ABI: bytes is (pointer, length), whole is signed 64 bits. */
int64_t amae_c_kl_ho_stop_cpus(uint8_t *q, size_t n) {
    return n == SIZEOF_SO_HANDOFF_REQ ? kl_ho_stop_cpus(q) : -22;
}
int64_t amae_c_kl_ho_start_partition(uint8_t *q, size_t n) {
    return n == SIZEOF_SO_HANDOFF_REQ ? kl_ho_start_partition(q) : -22;
}
