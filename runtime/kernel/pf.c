/* The platform functions of runtime/platform.h on the kernel platform
 * (docs/design/kernel.md 6.2, 6.4-6.7): over the kernel layer and the
 * processor's context, Cpu, at %fs:0. Each world has its own half of the
 * heap, its own line on COM3 and its own timers; the two worlds of the
 * kernel write each other letters through the private rings. */
#include "kernel.h"
#include "../lib/mem.h"
#include "../lib/machine.h"

/* A heap of power-of-two blocks with a free list per size, from this
 * world's half of region "heap". A 16-byte header keeps the size. */
void *pf_alloc(size_t n) {
    Cpu *c = me();
    unsigned k = 5;
    while (k < 40 && ((size_t)1 << k) < n + 16) k++;
    if (k == 40) return 0;
    uint64_t *h = c->free[k];
    if (h) {
        c->free[k] = (uint64_t *)h[1];
    } else {
        if ((size_t)(c->heap_end - c->heap_next) < ((size_t)1 << k)) return 0;
        h = (uint64_t *)c->heap_next;
        c->heap_next += (size_t)1 << k;
    }
    h[0] = k;
    return h + 2;
}

void pf_free(void *p) {
    if (!p) return;
    Cpu *c = me();
    uint64_t *h = (uint64_t *)p - 2;
    h[1] = (uint64_t)c->free[h[0]];
    c->free[h[0]] = h;
}

void *pf_realloc(void *p, size_t n) {
    if (!p) return pf_alloc(n);
    size_t have = ((size_t)1 << ((uint64_t *)p)[-2]) - 16;
    if (n <= have) return p;
    void *q = pf_alloc(n);
    if (q) { amae_memcpy(q, p, have); pf_free(p); }
    return q;
}

_Noreturn void pf_out_of_memory(void) {
    kl_fault_report(0x100, 0, (uint64_t)me()->heap_next);
    for (;;) __asm__ volatile("cli; hlt");
}

uint64_t pf_monotonic_ns(void) { return kl_monotonic_ns(); }
double pf_wall_seconds(void) { return (double)kl_monotonic_ns() / 1e9; }
uint64_t pf_entropy(void) { uint32_t lo, hi; __asm__ volatile("rdtsc" : "=a"(lo), "=d"(hi)); return (uint64_t)hi << 32 ^ lo; }

/* Every stream goes to COM3, the partition's one port, a whole line at a
 * time under the kernel's lock. */
static void flush(Cpu *c) {
    Kernel *k = c->k;
    uint64_t f = kl_irq_off();
    while (__atomic_exchange_n(&k->lock, 1, __ATOMIC_ACQUIRE)) __asm__ volatile("pause");
    for (size_t i = 0; i < c->nline; i++) {
        while (!(kl_port_in8((uint16_t)(k->com + 5)) & 0x20)) __asm__ volatile("pause");
        kl_port_out8(k->com, (uint8_t)c->line[i]);
    }
    __atomic_store_n(&k->lock, 0, __ATOMIC_RELEASE);
    kl_irq_restore(f);
    c->nline = 0;
}

void pf_write(int stream, const char *s, size_t n) {
    Cpu *c = me();
    (void)stream;
    for (size_t i = 0; i < n; i++) {
        c->line[c->nline++] = s[i];
        if (s[i] == '\n' || c->nline == sizeof c->line) flush(c);
    }
}

const char *pf_env(const char *name) { (void)name; return 0; }
int64_t pf_runs(const char key[65]) {
    (void)key;
    Kernel *k = me()->k;
    uint64_t boots = kl_rd(k->ptable, SO_PTABLE_PARTS + (uint64_t)k->id * SIZEOF_SO_PARTITION + SO_PARTITION_BOOTS, 4);
    return boots ? (int64_t)boots - 1 : 0;
}
int pf_args(char ***argv) { *argv = 0; return 0; }
void pf_start(World *w, int argc, char **argv) { (void)w; (void)argc; (void)argv; }
void pf_end_world(World *w) { (void)w; Cpu *c = me(); if (c->nline) flush(c); }
void pf_finish(int code) { (void)code; }
uint64_t pf_epoch(void) { Cpu *c = me(); return c->k->place[c->slot].epoch; }
uint64_t pf_absence_ns(void) { return AMAE_ABSENCE_NS; }

int pf_timer_set(uint64_t deadline_ns) {
    Cpu *c = me();
    for (int i = 0; i < c->narmed; i++) if (c->armed[i] == deadline_ns) return 0;
    if (c->narmed == KL_ARMED) return -12;
    c->armed[c->narmed++] = deadline_ns;
    return 0;
}

/* A letter to the other world of this kernel through its private ring,
 * framed as in spec section 2 with the CRC left zero (the layer computes no
 * CRC, 6.2); its sequence numbers catch a lost or repeated letter. */
int pf_letter_send(int to, const void *msg, size_t n) {
    Cpu *c = me();
    Kernel *k = c->k;
    if (k->ncpus < 2) return -38;
    if (to != 1 - c->slot || n > LETTER_MAX_PAYLOAD) return -22;
    KlRing *r = &k->ring[c->slot];
    uint64_t rec = (32 + n + 63) & ~63ULL, head = r->head;
    if (head + rec - __atomic_load_n(&r->tail, __ATOMIC_ACQUIRE) > sizeof r->data) {
        __atomic_store_n(&r->waiting, 1, __ATOMIC_RELEASE);
        if (head + rec - __atomic_load_n(&r->tail, __ATOMIC_ACQUIRE) > sizeof r->data) return 0;
        __atomic_store_n(&r->waiting, 0, __ATOMIC_RELEASE);
    }
    unsigned char h[32] = {0};
    kl_wr(h, SO_LETTER_VERSION, 2, LETTER_VERSION);
    kl_wr(h, SO_LETTER_SRC, 1, (uint64_t)c->slot);
    kl_wr(h, SO_LETTER_DST, 1, (uint64_t)to);
    kl_wr(h, SO_LETTER_KIND, 1, 1);
    kl_wr(h, SO_LETTER_PAYLOAD_LEN, 4, n);
    kl_wr(h, SO_LETTER_EPOCH, 4, k->place[c->slot].epoch);
    kl_wr(h, SO_LETTER_SEQ, 8, ++r->seq);
    for (uint64_t i = 0; i < 32 + n; i++)
        r->data[(head + i) % sizeof r->data] = i < 32 ? h[i] : ((const unsigned char *)msg)[i - 32];
    __atomic_store_n(&r->head, head + rec, __ATOMIC_RELEASE);
    kl_ho_send_ipi(k->apic[to], VEC_WAKE);
    return 1;
}

/* The machine (6.5): stopping and starting a partition through the handoff
 * code, which may take 10 s and therefore belongs on processor 1; the
 * lineage has no service on this platform yet. The answer comes as an
 * event: the status and the processors that reached the trampoline. */
static int32_t handoff(int start, int64_t slot, int64_t gen) {
    Kernel *k = me()->k;
    const unsigned char *t = k->ptable, *p = t + SO_PTABLE_PARTS + (uint64_t)slot * SIZEOF_SO_PARTITION, *im = 0;
    if (slot < 0 || slot >= (int64_t)kl_rd(t, SO_PTABLE_NPART, 1) || slot == k->id) return -22;
    for (uint64_t i = 0; start && i < kl_rd(t, SO_PTABLE_NIMAGE, 1); i++) {
        const unsigned char *e = t + SO_PTABLE_IMAGES + i * SIZEOF_SO_IMAGE;
        if (kl_rd(e, SO_IMAGE_KERNEL, 1) == (uint64_t)slot && kl_rd(e, SO_IMAGE_GENERATION, 4) == (uint64_t)gen) im = e;
    }
    if (start && !im) return -2;
    unsigned char q[SIZEOF_SO_HANDOFF_REQ] = {0};
    uint64_t n = kl_rd(p, SO_PARTITION_NCPUS, 1);
    kl_wr(q, SO_HANDOFF_REQ_KERNEL, 4, (uint64_t)slot);
    kl_wr(q, SO_HANDOFF_REQ_PART_BASE, 8, kl_rd(p, SO_PARTITION_BASE, 8));
    kl_wr(q, SO_HANDOFF_REQ_PART_SIZE, 8, kl_rd(p, SO_PARTITION_SIZE, 8));
    kl_wr(q, SO_HANDOFF_REQ_TRAMP_PAGE, 8, TRAMP_BASE + 0x1000 * (uint64_t)slot);
    kl_wr(q, SO_HANDOFF_REQ_PARK_PAGE, 8, PARK_PAGE);
    kl_wr(q, SO_HANDOFF_REQ_SCRATCH, 8, k->base + PART_SCRATCH_OFFSET);
    kl_wr(q, SO_HANDOFF_REQ_PMTIMER_PORT, 4, k->pm);
    kl_wr(q, SO_HANDOFF_REQ_BSP_APIC, 4, kl_rd(t, SO_PTABLE_BSP_APIC, 1));
    kl_wr(q, SO_HANDOFF_REQ_NCPUS, 4, n);
    kl_wr(q, SO_HANDOFF_REQ_GENERATION, 4, (uint64_t)gen);
    kl_wr(q, SO_HANDOFF_REQ_REASON, 4, BOOT_BY_SUCCESSOR);
    kl_wr(q, SO_HANDOFF_REQ_STARTER, 4, (uint64_t)k->id);
    kl_wr(q, SO_HANDOFF_REQ_PTABLE, 8, PTABLE_ADDR);
    for (uint64_t i = 0; i < n && i < 8; i++)
        kl_wr(q, SO_HANDOFF_REQ_APIC_IDS + 4 * i, 4, kl_rd(p, SO_PARTITION_APIC_IDS + i, 1));
    if (!start) return kl_ho_stop_cpus(q);
    uint64_t base = kl_rd(im, SO_IMAGE_BASE, 8);
    kl_wr(q, SO_HANDOFF_REQ_IMAGE_ADDR, 8, base);
    kl_wr(q, SO_HANDOFF_REQ_IMAGE_SIZE, 8, kl_rd(im, SO_IMAGE_SIZE, 8));
    kl_wr(q, SO_HANDOFF_REQ_ENTRY, 8, kl_rd((const void *)base, 24, 8));
    return kl_ho_start_partition(q);
}

int pf_machine(uint32_t request_id, const char *json, size_t n) {
    Cpu *c = me();
    AmaeMachineCommand m;
    if (!amae_machine_command(json, n, &m)) return -22;
    if (m.op != AMAE_MC_STOP && m.op != AMAE_MC_START) return -38;
    if (c->answering) return -11;
    int32_t r = handoff(m.op == AMAE_MC_START, m.slot, m.gen);
    c->answer[0] = (uint32_t)(r < 0 ? r : 0);
    c->answer[1] = (uint32_t)(r < 0 ? 0 : r);
    c->answer_id = request_id;
    c->answering = 1;
    return 0;
}

/* Grants: the table kernel_main made from the partition record (6.4). */
int pf_grants(const PfGrant **table, const char **error) {
    (void)error;
    *table = me()->k->grant;
    return me()->k->ngrants;
}

uint32_t pf_port_in(const PfGrant *range, uint64_t port, int size) {
    (void)range;
    return size == 1 ? kl_port_in8((uint16_t)port) : size == 2 ? kl_port_in16((uint16_t)port) : kl_port_in32((uint16_t)port);
}

void pf_port_out(const PfGrant *range, uint64_t port, int size, uint32_t x) {
    (void)range;
    if (size == 1) kl_port_out8((uint16_t)port, x);
    else if (size == 2) kl_port_out16((uint16_t)port, x);
    else kl_port_out32((uint16_t)port, x);
}

/* The processor's world and its interrupts (6.5, 6.7). "space" notices
 * come on the letter vector, as the spec sends both on VEC_LETTER. */
int pf_cpu(void) { return me()->slot; }

int64_t pf_interrupts(const char *name, size_t n) {
    static const char *const names[] = {"timer", "letter", "wake", "com3", "mailbox", "space"};
    Cpu *c = me();
    for (int i = 0; i < 6; i++)
        if (amae_strlen(names[i]) == n && !amae_memcmp(names[i], name, n)) return (int64_t)c->count[i == 5 ? IRQ_LETTER : i];
    return -1;
}

/* The soul on entry has ended on processor 0: the page tables it wrote
 * into region "page tables" are checked and loaded, the region becomes
 * read-only, and processor 1 is released. A table that fails stops us. */
void pf_entered(World *w) {
    (void)w;
    Cpu *c = me();
    Kernel *k = c->k;
    if (c->slot) return;
    PfGrant *g = &k->grant[k->tables];
    if (kl_load_cr3((uint64_t)g->base)) {
        kl_fault_report(0x101, 0, (uint64_t)g->base);
        for (;;) __asm__ volatile("cli; hlt");
    }
    g->flags &= ~(unsigned)PF_WRITE;
    kl_wr(k->desc[k->tables], KL_DESC_FLAGS, 4, g->flags);
    __atomic_store_n(&k->release, 1, __ATOMIC_RELEASE);
}

/* heart has sent (6.5): the tick the timer interrupt compares with. */
void pf_beat(void) {
    Cpu *c = me();
    c->stamp = c->ticks;
    c->stamped = 1;
}

/* A release store into a ring publishes a letter or room: wake the kernel
 * at the other end through the handoff code (spec section 2). */
void pf_released(const PfGrant *g, uint64_t offset) {
    Kernel *k = me()->k;
    int s, d, to;
    (void)offset;
    if (g->nlen < 6 || amae_memcmp(g->name, "ring ", 5)) return;
    s = g->name[5] - '0';
    d = g->name[10] - '0';
    to = amae_memcmp(g->name + g->nlen - 8, "consumer", 8) ? d : s;
    if (to == k->id || to < 0 || to > 2) return;
    const unsigned char *p = k->ptable + SO_PTABLE_PARTS + (uint64_t)to * SIZEOF_SO_PARTITION;
    if (kl_rd(p, SO_PARTITION_STATE, 1) == PART_RUNNING) kl_ho_send_ipi((uint32_t)kl_rd(p, SO_PARTITION_WAKE_APIC, 1), VEC_LETTER);
}

size_t pf_bulk_piece(void) { return KL_PIECE; }
void pf_step(const char *soul, int line) { Cpu *c = me(); c->soul = soul; c->line_no = line; }
