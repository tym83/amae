ENTRY(_start)
SECTIONS {
    . = 0x100000;
    .multiboot : { KEEP(*(.multiboot)) }
    .text ALIGN(4096) : { *(.text.boot) *(.text .text.*) }
    .rodata ALIGN(4096) : { *(.rodata .rodata.*) *(.rodata.trampoline) }
    .data ALIGN(4096) : { *(.data .data.*) }
    /* Each instance gets its own copy of this, under %fs (runtime/lib/local.h). */
    .tdata ALIGN(64) : { KEEP(*(.tdata.0anchor)) *(.tdata .tdata.*) }
    .tbss : { *(.tbss .tbss.*) *(.tcommon) }
    bare_tls_start = ADDR(.tdata);
    bare_tls_filesz = SIZEOF(.tdata);
    bare_tls_memsz = ADDR(.tbss) + SIZEOF(.tbss) - ADDR(.tdata);
    .bss ALIGN(4096) : { *(COMMON) *(.bss .bss.*) }
    kernel_end = .;
    ASSERT(kernel_end < 0x800000, "kernel overlaps guarded stack")
    /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) }
}
