/* Only callee-saved registers survive a C call. Save the return address and
 * caller's stack as well; longjmp(value=0) returns 1, as setjmp requires. */
#if defined(__APPLE__)
#define SYM(x) _##x
#else
#define SYM(x) x
#endif
.text
#if defined(__x86_64__)
.globl SYM(amae_setjmp)
SYM(amae_setjmp):
    mov %rbx, 0(%rdi)
    mov %rbp, 8(%rdi)
    mov %r12, 16(%rdi)
    mov %r13, 24(%rdi)
    mov %r14, 32(%rdi)
    mov %r15, 40(%rdi)
    lea 8(%rsp), %rax
    mov %rax, 48(%rdi)
    mov (%rsp), %rax
    mov %rax, 56(%rdi)
    stmxcsr 64(%rdi)
    fnstcw 68(%rdi)
    xor %eax, %eax
    ret
.globl SYM(amae_longjmp)
SYM(amae_longjmp):
    mov %esi, %eax
    test %eax, %eax
    jne 1f
    inc %eax
1:  mov 0(%rdi), %rbx
    mov 8(%rdi), %rbp
    mov 16(%rdi), %r12
    mov 24(%rdi), %r13
    mov 32(%rdi), %r14
    mov 40(%rdi), %r15
    ldmxcsr 64(%rdi)
    fldcw 68(%rdi)
    mov 48(%rdi), %rsp
    jmp *56(%rdi)
#elif defined(__aarch64__)
.globl SYM(amae_setjmp)
.p2align 2
SYM(amae_setjmp):
    stp x19, x20, [x0, #0]
    stp x21, x22, [x0, #16]
    stp x23, x24, [x0, #32]
    stp x25, x26, [x0, #48]
    stp x27, x28, [x0, #64]
    stp x29, x30, [x0, #80]
    mov x1, sp
    str x1, [x0, #96]
    stp d8, d9, [x0, #104]
    stp d10, d11, [x0, #120]
    stp d12, d13, [x0, #136]
    stp d14, d15, [x0, #152]
    mrs x1, fpcr
    str x1, [x0, #168]
    mov w0, #0
    ret
.globl SYM(amae_longjmp)
.p2align 2
SYM(amae_longjmp):
    ldp x19, x20, [x0, #0]
    ldp x21, x22, [x0, #16]
    ldp x23, x24, [x0, #32]
    ldp x25, x26, [x0, #48]
    ldp x27, x28, [x0, #64]
    ldp x29, x30, [x0, #80]
    ldr x2, [x0, #96]
    mov sp, x2
    ldp d8, d9, [x0, #104]
    ldp d10, d11, [x0, #120]
    ldp d12, d13, [x0, #136]
    ldp d14, d15, [x0, #152]
    ldr x2, [x0, #168]
    msr fpcr, x2
    cmp w1, #0
    csinc w0, w1, wzr, ne
    ret
#else
#error Unsupported Amae unwinding ABI
#endif
#if !defined(__APPLE__)
.section .note.GNU-stack,"",@progbits
#endif
