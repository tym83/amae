/* Multiboot 1 starts in protected mode. The first 4 GiB are identity mapped;
 * the 8 MiB stack area uses 4 KiB PTEs so its first page is a real guard. */
.section .multiboot,"a"
.align 4
.long 0x1badb002
.long 3
.long -(0x1badb002 + 3)
.section .text.boot,"ax"
.code32
.globl _start
_start:
    cli
    mov %ebx, %esi
    mov $0x841000, %esp
    mov $pml4, %edi
    xor %eax, %eax
    mov $(7*4096/4), %ecx
    rep stosl
    mov $(pdpt + 3), %eax
    mov %eax, pml4
    mov $(pd + 3), %eax
    mov $pdpt, %edi
    mov $4, %ecx
1:  mov %eax, (%edi)
    add $4096, %eax
    add $8, %edi
    loop 1b
    mov $pd, %edi
    mov $0x83, %eax
    mov $2048, %ecx
2:  mov %eax, (%edi)
    add $0x200000, %eax
    add $8, %edi
    loop 2b
    mov $(stack_pt + 3), %eax
    mov %eax, pd + 4*8
    mov $(stack_pt + 8), %edi
    mov $0x801003, %eax
    mov $511, %ecx
3:  mov %eax, (%edi)
    add $4096, %eax
    add $8, %edi
    loop 3b
    mov $0x620, %eax
    mov %eax, %cr4
    mov $pml4, %eax
    mov %eax, %cr3
    mov $0xc0000080, %ecx
    rdmsr
    or $0x100, %eax
    wrmsr
    lgdt gdt_ptr
    mov %cr0, %eax
    and $~12, %eax
    or $0x80000023, %eax
    mov %eax, %cr0
    ljmp $8, $long_entry
.code64
long_entry:
    mov $16, %eax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %ss
    xor %eax, %eax
    mov %ax, %fs
    mov %ax, %gs
    fninit
    ldmxcsr boot_mxcsr(%rip)
    mov %esi, %edi
    call bare_main
4:  cli
    hlt
    jmp 4b
/* An application processor arrives here from the trampoline, in long mode
 * with the BSP's page tables, and runs its instance on the stack the BSP
 * chose for it. */
.globl ap_long
ap_long:
    mov $16, %eax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %ss
    xor %eax, %eax
    mov %ax, %fs
    mov %ax, %gs
    mov ap_stack(%rip), %rsp
    fninit
    ldmxcsr boot_mxcsr(%rip)
    mov ap_cpu(%rip), %edi
    call bare_ap_main
5:  cli
    hlt
    jmp 5b
/* Where the harness sends a CPU to hang (wedge: interrupts still arrive) or
 * to stop (loss), through QEMU's gdbstub. */
.globl bare_wedge
bare_wedge:
    sti
6:  jmp 6b
.globl bare_loss
bare_loss:
    cli
7:  hlt
    jmp 7b
.globl stack_pt
.globl bare_timer_interrupt
bare_timer_interrupt:
    push %rax
    mov $0xfee000b0, %eax
    movl $0, (%rax)
    pop %rax
    iretq
.globl bare_ipi_interrupt
bare_ipi_interrupt:
    push %rax
    movl $1, %fs:bare_wakeup@tpoff
    mov $0xfee000b0, %eax
    movl $0, (%rax)
    pop %rax
    iretq
.globl bare_spurious_interrupt
bare_spurious_interrupt:
    iretq
.align 4
boot_mxcsr: .long 0x1f80
.align 8
gdt:
.quad 0
.quad 0x00af9a000000ffff
.quad 0x00cf92000000ffff
.quad 0x00cf9a000000ffff
gdt_end:
gdt_ptr:
.word gdt_end - gdt - 1
.long gdt
/* The INIT-SIPI trampoline, copied to 0x8000 before the BSP wakes a CPU:
 * real mode, then protected mode with the kernel's GDT, then long mode. */
.section .rodata.trampoline,"a"
.globl ap_trampoline, ap_trampoline_end
.code16
ap_trampoline:
    cli
    cld
    xor %ax, %ax
    mov %ax, %ds
    lgdtl (ap_gdt_ptr - ap_trampoline + 0x8000)
    mov %cr0, %eax
    or $1, %eax
    mov %eax, %cr0
    ljmpl $0x18, $(ap_protected - ap_trampoline + 0x8000)
.code32
ap_protected:
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %ss
    mov $0x620, %eax
    mov %eax, %cr4
    mov $pml4, %eax
    mov %eax, %cr3
    mov $0xc0000080, %ecx
    rdmsr
    or $0x100, %eax
    wrmsr
    mov %cr0, %eax
    and $~12, %eax
    or $0x80000023, %eax
    mov %eax, %cr0
    ljmp $8, $ap_long
.align 8
ap_gdt_ptr:
.word gdt_end - gdt - 1
.long gdt
ap_trampoline_end:
.code64
.section .bss,"aw",@nobits
.align 4096
pml4: .skip 4096
pdpt: .skip 4096
pd: .skip 16384
stack_pt: .skip 4096
.section .note.GNU-stack,"",@progbits
