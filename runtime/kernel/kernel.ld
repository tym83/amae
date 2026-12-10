/* The relations kernel's image (docs/design/kernel.md 6.9): ELF64 linked at
 * partition 2's base + PART_IMAGE_OFFSET, identity mapped. Text and the
 * accepted handoff blob are the only executable bytes; read-only data,
 * data and stacks each get their own segment, so no segment is both
 * writable and executable. */
ENTRY(_start)
PHDRS {
    text PT_LOAD FLAGS(5);
    rodata PT_LOAD FLAGS(4);
    data PT_LOAD FLAGS(6);
    tls PT_TLS;
}
SECTIONS {
    . = 0x30100000;
    kl_text_start = .;
    .text : { KEEP(*(.text.start)) *(.text .text.*) } :text
    .handoff ALIGN(4096) : { kl_handoff = .; KEEP(*(.handoff)) } :text
    . = ALIGN(4096);
    kl_text_end = .;
    .rodata : { *(.rodata .rodata.*) } :rodata
    . = ALIGN(4096);
    kl_rodata_end = .;
    .data : { *(.data .data.*) } :data
    /* Each processor's world gets its own copy of this, under %fs (6.7). */
    .tdata ALIGN(64) : { KEEP(*(.tdata.0anchor)) *(.tdata .tdata.*) } :data :tls
    .tbss : { *(.tbss .tbss.*) *(.tcommon) } :data :tls
    kl_tls_start = ADDR(.tdata);
    kl_tls_filesz = SIZEOF(.tdata);
    kl_tls_memsz = ADDR(.tbss) + SIZEOF(.tbss) - ADDR(.tdata);
    .bss ALIGN(4096) : { *(COMMON) *(.bss .bss.*) } :data
    . = ALIGN(4096);
    kl_data_end = .;
    .stacks (NOLOAD) : { kl_stacks = .; . += 2 * 0x15000; } :data
    kl_image_end = .;
    ASSERT(kl_image_end <= 0x30800000, "the image runs into the page tables")
    /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) }
}
