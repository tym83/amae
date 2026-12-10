/* a 16-bit mov at offset 0x300 from a register (docs/design/kernel.md 6.2): check-inv2.sh must reject it */
    .section .text
    .globl _start
_start:
    movq 0x30020000, %rbx
    movw $0x4500, %ax
    movw %ax, 0x300(%rbx)
    hlt
    .section .handoff, "ax"
    .incbin HANDOFF_BIN
