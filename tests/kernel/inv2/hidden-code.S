/* machine code in a non-executable section that the linker, run with
   -z noseparate-code, places in the executable segment (docs/design/kernel.md
   6.2): check-inv2.sh must reject it */
    .section .text
    .globl _start
_start:
    jmp hidden
    .section .rodata.hidden, "a"
hidden:
    movl $0x1b, %ecx
    xorl %eax, %eax
    xorl %edx, %edx
    wrmsr
    hlt
    .section .handoff, "ax"
    .incbin HANDOFF_BIN
