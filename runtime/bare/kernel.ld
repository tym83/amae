ENTRY(_start)
SECTIONS {
    . = 0x100000;
    .multiboot : { KEEP(*(.multiboot)) }
    .text ALIGN(4096) : { *(.text.boot) *(.text .text.*) }
    .rodata ALIGN(4096) : { *(.rodata .rodata.*) }
    .data ALIGN(4096) : { *(.data .data.*) }
    .bss ALIGN(4096) : { *(COMMON) *(.bss .bss.*) }
    kernel_end = .;
    ASSERT(kernel_end < 0x800000, "kernel overlaps guarded stack")
    /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) }
}
