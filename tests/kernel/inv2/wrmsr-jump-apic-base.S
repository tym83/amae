/* a jump into an allowed wrmsr after loading IA32_APIC_BASE (docs/design/kernel.md 6.2): check-inv2.sh must reject it */
    .section .text
    .globl _start
_start:
    movl $0x1b, %ecx
    xorl %eax, %eax
    xorl %edx, %edx
    jmp 1f
    movl $0xc0000080, %ecx
1:  wrmsr
    hlt
    .section .handoff, "ax"
    .incbin HANDOFF_BIN
