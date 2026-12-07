#include "../platform.h"
#include "../lib/fmt.h"
#include "io.h"
/* The exit record goes to COM4; the harness reads the code from it. */
_Noreturn void bare_exit(int code) {
    char record[16];
    int n = amae_snprintf(record, sizeof record, "exit %d\n", code & 255);
    pf_write(4, record, (size_t)n);
    /* QEMU's host status encodes its device protocol, not the program code. */
    __asm__ volatile("outl %0,%1" :: "a"(0), "Nd"((uint16_t)0xf4));
    for (;;) __asm__ volatile("cli; hlt");
}
