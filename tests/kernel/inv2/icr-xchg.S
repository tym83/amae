/* the ICR written with xchg (docs/design/kernel.md 6.2): check-inv2.sh must reject it */
    .section .text
    .globl _start
_start:
    movq 0x30020000, %rbx
    movl $0x4500, %eax
    xchgl %eax, 0x300(%rbx)
    hlt
    .section .handoff, "ax"
    .incbin HANDOFF_BIN
