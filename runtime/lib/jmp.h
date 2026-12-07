#ifndef AMAE_JMP_H
#define AMAE_JMP_H
#include <stdint.h>
/* Large enough for either ABI; the assembly owns the layout. */
typedef uint64_t amae_jmp_buf[24];
int amae_setjmp(amae_jmp_buf) __attribute__((returns_twice));
_Noreturn void amae_longjmp(amae_jmp_buf, int);
#endif
