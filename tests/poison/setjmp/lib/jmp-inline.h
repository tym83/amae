/* Generated from jmp.S: keep assembly and unity builds identical. */
/* Only callee-saved registers survive a C call. Save the return address and
 * caller's stack as well; longjmp(value=0) returns 1, as setjmp requires. */
#if defined(__APPLE__)
#define SYM(x) "_" #x
#else
#define SYM(x) #x
#endif
__asm__(".text" "\n");
#if defined(__x86_64__)
__asm__(".globl " SYM(amae_setjmp) "" "\n");
__asm__("" SYM(amae_setjmp) ":" "\n");
__asm__("    mov %rbx, 0(%rdi)" "\n");
__asm__("    mov %rbp, 8(%rdi)" "\n");
__asm__("    mov %r12, 16(%rdi)" "\n");
__asm__("    mov %r13, 24(%rdi)" "\n");
__asm__("    mov %r14, 32(%rdi)" "\n");
__asm__("    mov %r15, 40(%rdi)" "\n");
__asm__("    lea 8(%rsp), %rax" "\n");
__asm__("    mov %rax, 48(%rdi)" "\n");
__asm__("    mov (%rsp), %rax" "\n");
__asm__("    mov %rax, 56(%rdi)" "\n");
__asm__("    stmxcsr 64(%rdi)" "\n");
__asm__("    fnstcw 68(%rdi)" "\n");
__asm__("    xor %eax, %eax" "\n");
__asm__("    ret" "\n");
__asm__(".globl " SYM(amae_longjmp) "" "\n");
__asm__("" SYM(amae_longjmp) ":" "\n");
__asm__("    mov %esi, %eax" "\n");
__asm__("    test %eax, %eax" "\n");
__asm__("    jne 1f" "\n");
__asm__("    inc %eax" "\n");
__asm__("1:  mov 0(%rdi), %rbx" "\n");
__asm__("    mov 8(%rdi), %rbp" "\n");
__asm__("    mov 16(%rdi), %r12" "\n");
__asm__("    mov 24(%rdi), %r13" "\n");
__asm__("    mov 32(%rdi), %r14" "\n");
__asm__("    mov 40(%rdi), %r15" "\n");
__asm__("    ldmxcsr 64(%rdi)" "\n");
__asm__("    fldcw 68(%rdi)" "\n");
__asm__("    mov 48(%rdi), %rsp" "\n");
__asm__("    jmp *56(%rdi)" "\n");
#elif defined(__aarch64__)
__asm__(".globl " SYM(amae_setjmp) "" "\n");
__asm__(".p2align 2" "\n");
__asm__("" SYM(amae_setjmp) ":" "\n");
__asm__("    stp x19, x20, [x0, #0]" "\n");
__asm__("    stp x21, x22, [x0, #16]" "\n");
__asm__("    stp x23, x24, [x0, #32]" "\n");
__asm__("    stp x25, x26, [x0, #48]" "\n");
__asm__("    stp x27, x28, [x0, #64]" "\n");
__asm__("    stp x29, x30, [x0, #80]" "\n");
__asm__("    mov x1, sp" "\n");
__asm__("    str x1, [x0, #96]" "\n");
__asm__("    stp d8, d9, [x0, #104]" "\n");
__asm__("    stp d10, d11, [x0, #120]" "\n");
__asm__("    stp d12, d13, [x0, #136]" "\n");
__asm__("    stp d14, d15, [x0, #152]" "\n");
__asm__("    mrs x1, fpcr" "\n");
__asm__("    str x1, [x0, #168]" "\n");
__asm__("    mov w0, #0" "\n");
__asm__("    ret" "\n");
__asm__(".globl " SYM(amae_longjmp) "" "\n");
__asm__(".p2align 2" "\n");
__asm__("" SYM(amae_longjmp) ":" "\n");
__asm__("    ldp x19, x20, [x0, #0]" "\n");
__asm__("    ldp x21, x22, [x0, #16]" "\n");
__asm__("    ldp x23, x24, [x0, #32]" "\n");
__asm__("    ldp x25, x26, [x0, #48]" "\n");
__asm__("    ldp x27, x28, [x0, #64]" "\n");
__asm__("    ldp x29, x30, [x0, #80]" "\n");
__asm__("    ldr x2, [x0, #96]" "\n");
__asm__("    mov sp, x2" "\n");
__asm__("    ldp d8, d9, [x0, #104]" "\n");
__asm__("    ldp d10, d11, [x0, #120]" "\n");
__asm__("    ldp d12, d13, [x0, #136]" "\n");
__asm__("    ldp d14, d15, [x0, #152]" "\n");
__asm__("    ldr x2, [x0, #168]" "\n");
__asm__("    msr fpcr, x2" "\n");
__asm__("    cmp w1, #0" "\n");
__asm__("    csinc w0, w1, wzr, ne" "\n");
__asm__("    ret" "\n");
#else
#error Unsupported Amae unwinding ABI
#endif
#if !defined(__APPLE__)
__asm__(".section .note.GNU-stack,\"\",@progbits" "\n");
#endif

__asm__(".text\n");
