/* Inspect the real boot mappings and exercise an APIC event, without adding
 * test hooks to the kernel or weakening the production wait implementation. */
#include "platform.h"
#include "bare/io.h"
static uint64_t entry(uintptr_t address) {
    uintptr_t cr3;
    __asm__ volatile("mov %%cr3,%0" : "=r"(cr3));
    uint64_t *table = (uint64_t *)(cr3 & ~(uintptr_t)4095);
    for (int shift = 39; shift >= 12; shift -= 9) {
        uint64_t e = table[(address >> shift) & 511];
        if (!(e & 1) || shift == 12 || (e & 128)) return e;
        table = (uint64_t *)(uintptr_t)(e & UINT64_C(0x000ffffffffff000));
    }
    return 0;
}
static int check(World *w, Soul *s) {
    uintptr_t cr0, cr4; uint32_t mxcsr;
    __asm__ volatile("mov %%cr0,%0" : "=r"(cr0));
    __asm__ volatile("mov %%cr4,%0" : "=r"(cr4));
    __asm__ volatile("stmxcsr %0" : "=m"(mxcsr));
    if ((cr0 & 12) || (cr4 & 0x620) != 0x620 || (mxcsr & ~63u) != 0x1f80) bare_exit(7);
    if (entry(0x800000) & 1) bare_exit(1);
    if (!(entry(0x801000) & 1) || !(entry(0x840000) & 1)) bare_exit(2);
    if (!(entry(0xfffff000) & 1) || (entry(UINT64_C(0x100000000)) & 1)) bare_exit(3);
    volatile uint32_t *apic = (volatile uint32_t *)0xfee00000;
    while (apic[0x300 / 4] & (1 << 12)) {}
    apic[0x300 / 4] = (1 << 18) | 0xf1; /* Send an IPI to this CPU. */
    if (bare_wait(pf_monotonic_ns() + 1000000000) != 1) bare_exit(4);
    __asm__ volatile("cli" ::: "memory");
    while (apic[0x300 / 4] & (1 << 12)) {}
    apic[0x300 / 4] = (1 << 18) | 0xf1;
    if (bare_wait(UINT64_MAX) != 1 || apic[0x380 / 4] != 0) bare_exit(6);
    uint64_t start = pf_monotonic_ns();
    if (bare_wait(start + 20000000) != 0 || pf_monotonic_ns() - start < 20000000) bare_exit(5);
    pf_write(1, "kernel checks passed\n", 21);
    return t_goodbye(w, s);
}
static const Ins instructions[] = {{.op=OP_GOODBYE, .line=1}};
static const Unit units[] = {{.decl=D_SOUL, .name="kernel-check", .nins=1, .ins=instructions, .step=check}};
static const Program program = {.nunits=1, .units=units, .source="kernel-check", .deterministic=1};
const Program *amae_program(void) { return &program; }
