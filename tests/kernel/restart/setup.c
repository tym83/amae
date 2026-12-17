/* The setup check of the kernel layer (runtime/kernel/kernel.c) on a
 * hosted process, for tests/kernel/test_restart.py: the boot record and the
 * partition table are mapped at the addresses the operating system uses,
 * the layer's setup() reads them, and its answer is printed.
 *
 *   setup SCENARIO      prints "setup: ok" or "setup: <the refusal>"
 *
 * Scenarios:
 *   intact     a table and a record as the leader writes them
 *   restart    intact, then a second start in the same partition: the image
 *              is loaded again (the layer's state is zero), the table is the
 *              same
 *   fixnum     a second start after the leader copied the table word by
 *              word through 63-bit fixnums, which sets bit 63 of a word
 *              from its bit 62 (the magic 4c42... becomes cc42...)
 *   moved      the record names a table at another address
 *   version    the table carries spec version 2
 *   record     the record's magic is wrong
 *
 * The image's linker symbols are absolute (--defsym), and _start is renamed
 * so the C library's entry stays the process's own. */
#define _DEFAULT_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include "kernel/kernel.c"

const Program *amae_program(void) { return 0; }
int amae_world_start(World **w, const Program *p, int argc, char **argv, uint32_t budget) {
    (void)w, (void)p, (void)argc, (void)argv, (void)budget;
    return 0;
}
int amae_world_event(World *w, const AmaeEvent *e) { (void)w, (void)e; return 0; }
int amae_world_takes(World *w, uint32_t instance) { (void)w, (void)instance; return 0; }

#define BASE 0x30000000ULL
#define SIZE 0x20000000ULL
#define ME 2

static unsigned char *page(uint64_t at, size_t n) {
    void *p = mmap((void *)at, n, PROT_READ | PROT_WRITE,
            MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    if (p != (void *)at) { perror("mmap"); exit(2); }
    return p;
}

static void write_table(unsigned char *t) {
    memset(t, 0, 8192);
    kl_wr(t, SO_PTABLE_MAGIC, 8, (uint64_t)PTABLE_MAGIC_HI << 32 | PTABLE_MAGIC_LO);
    kl_wr(t, SO_PTABLE_SPEC_VERSION, 4, SPEC_VERSION);
    kl_wr(t, SO_PTABLE_LEADER, 1, 1);
    kl_wr(t, SO_PTABLE_NPART, 1, 3);
    kl_wr(t, SO_PTABLE_NREGION, 1, 2);
    kl_wr(t, SO_PTABLE_NDEVICE, 1, 1);
    kl_wr(t, SO_PTABLE_LAPIC_BASE, 8, 0xFEE00000);
    unsigned char *p = t + SO_PTABLE_PARTS + ME * SIZEOF_SO_PARTITION;
    kl_wr(p, SO_PARTITION_BASE, 8, BASE);
    kl_wr(p, SO_PARTITION_SIZE, 8, SIZE);
    kl_wr(p, SO_PARTITION_COM_PORT, 2, 0x3E8);
    kl_wr(p, SO_PARTITION_BOOTS, 4, 1);
    unsigned char *r = t + SO_PTABLE_REGIONS;
    kl_wr(r, SO_REGION_TYPE, 4, REGION_PTABLE);
    kl_wr(r, SO_REGION_WRITER, 1, 1);
    kl_wr(r, SO_REGION_READERS, 1, 7);
    kl_wr(r, SO_REGION_BASE, 8, PTABLE_ADDR);
    kl_wr(r, SO_REGION_SIZE, 8, 0x1000);
    r += SIZEOF_SO_REGION;
    kl_wr(r, SO_REGION_TYPE, 4, REGION_STATUS);
    kl_wr(r, SO_REGION_WRITER, 1, ME);
    kl_wr(r, SO_REGION_SRC, 1, ME);
    kl_wr(r, SO_REGION_BASE, 8, PTABLE_ADDR + 0x1000);
    kl_wr(r, SO_REGION_SIZE, 8, 0x1000);
    unsigned char *d = t + SO_PTABLE_DEVICES;
    kl_wr(d, SO_DEVICE_TYPE, 4, DEV_PMTIMER);
    kl_wr(d, SO_DEVICE_OWNER, 1, ME);
    kl_wr(d, SO_DEVICE_PORT, 2, 0x608);
}

static void write_record(unsigned char *b, uint64_t table) {
    memset(b, 0, 4096);
    kl_wr(b, SO_BOOTINFO_MAGIC, 8, (uint64_t)BOOTINFO_MAGIC_HI << 32 | BOOTINFO_MAGIC_LO);
    kl_wr(b, SO_BOOTINFO_KERNEL, 4, ME);
    kl_wr(b, SO_BOOTINFO_PTABLE, 8, table);
    kl_wr(b, SO_BOOTINFO_PART_BASE, 8, BASE);
    kl_wr(b, SO_BOOTINFO_PART_SIZE, 8, SIZE);
    kl_wr(b, SO_BOOTINFO_NCPUS, 4, 2);
    kl_wr(b, SO_BOOTINFO_APIC_IDS, 4, 5);
    kl_wr(b, SO_BOOTINFO_APIC_IDS + 4, 4, 6);
}

/* What a copy through the graph kernel's %ld and %st does to each word:
 * shift left by one to tag it, arithmetic shift right by one to untag it. */
static void fixnum_copy(unsigned char *t, size_t n) {
    for (size_t i = 0; i + 8 <= n; i += 8) {
        uint64_t w = kl_rd(t, i, 8);
        kl_wr(t, i, 8, (uint64_t)((int64_t)(w << 1) >> 1));
    }
}

/* One start of the image: the loader zeroes its data, then setup runs. */
static void start(const unsigned char *b) {
    memset(&K, 0, sizeof K);
    const char *why = setup(b);
    printf("setup: %s\n", why ? why : "ok");
}

int main(int argc, char **argv) {
    const char *s = argc > 1 ? argv[1] : "intact";
    unsigned char *t = page(PTABLE_ADDR, 8192);
    unsigned char *b = page(BASE + PART_BOOTINFO_OFFSET, 4096);
    write_table(t);
    write_record(b, PTABLE_ADDR);
    if (!strcmp(s, "restart") || !strcmp(s, "fixnum")) {
        start(b);
        if (!strcmp(s, "fixnum")) fixnum_copy(t, 1472); /* sizeof so_ptable */
        write_record(b, PTABLE_ADDR);
    } else if (!strcmp(s, "moved")) {
        write_record(b, PTABLE_ADDR + 0x1000);
    } else if (!strcmp(s, "version")) {
        kl_wr(t, SO_PTABLE_SPEC_VERSION, 4, 2);
    } else if (!strcmp(s, "record")) {
        kl_wr(b, SO_BOOTINFO_MAGIC, 8, 0x1122334455667788ULL);
    } else if (strcmp(s, "intact")) {
        fprintf(stderr, "setup: unknown scenario %s\n", s);
        return 64;
    }
    start(b);
    return 0;
}
