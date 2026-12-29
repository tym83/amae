/* Byte operations shared by hosted and freestanding builds. */
#include "mem.h"
#include <stdint.h>
/* Eight bytes at a time where both sides are aligned to eight: a list of
 * values or the memory of a WebAssembly instance is copied in an eighth of
 * the steps, which counts under emulation. The stores are volatile, as the
 * byte stores are, so that the compiler does not turn the loop into a call
 * of memcpy, which is this function. Forwards, as before: memmove relies on
 * it when the target lies below the source. */
typedef uint64_t __attribute__((may_alias)) amae_word;
void *amae_memcpy(void *dst, const void *src, size_t n) {
    volatile unsigned char *d = dst; const unsigned char *s = src;
    if (n >= 16 && !(((uintptr_t)dst | (uintptr_t)src) & 7)) {
        volatile amae_word *dw = dst; const amae_word *sw = src;
        size_t words = n / 8;
        for (size_t i = 0; i < words; i++) dw[i] = sw[i];
        d += words * 8; s += words * 8; n -= words * 8;
    }
    for (size_t i = 0; i < n; i++) d[i] = s[i];
    return dst;
}
void *amae_memmove(void *dst, const void *src, size_t n) {
    volatile unsigned char *d = dst; const unsigned char *s = src;
    if ((uintptr_t)d < (uintptr_t)s) return amae_memcpy(dst, src, n);
    while (n) { n--; d[n] = s[n]; }
    return dst;
}
void *amae_memset(void *dst, int c, size_t n) {
    volatile unsigned char *d = dst;
    if (n >= 16 && !((uintptr_t)dst & 7)) {
        volatile amae_word *dw = dst;
        amae_word x = (unsigned char)c * (amae_word)0x0101010101010101ULL;
        size_t words = n / 8;
        for (size_t i = 0; i < words; i++) dw[i] = x;
        d += words * 8; n -= words * 8;
    }
    for (size_t i = 0; i < n; i++) d[i] = (unsigned char)c;
    return dst;
}
int amae_memcmp(const void *a, const void *b, size_t n) {
    const unsigned char *x = a, *y = b;
    for (size_t i = 0; i < n; i++) if (x[i] != y[i]) return x[i] - y[i];
    return 0;
}
size_t amae_strlen(const char *s) { const volatile char *p = s; size_t n = 0; while (p[n]) n++; return n; }
char *amae_strchr(const char *s, int c) {
    do { if (*s == (char)c) return (char *)s; } while (*s++);
    return NULL;
}
void *amae_memchr(const void *s, int c, size_t n) {
    const unsigned char *p = s;
    for (size_t i = 0; i < n; i++) if (p[i] == (unsigned char)c) return (void *)(p + i);
    return NULL;
}
int amae_strcmp(const char *a, const char *b) {
    while (*a && *a == *b) { a++; b++; }
    return (unsigned char)*a - (unsigned char)*b;
}
int amae_strncmp(const char *a, const char *b, size_t n) {
    for (size_t i = 0; i < n; i++) {
        if (a[i] != b[i]) return (unsigned char)a[i] - (unsigned char)b[i];
        if (!a[i]) break;
    }
    return 0;
}
char *amae_strcpy(char *d, const char *s) {
    size_t i = 0; do { d[i] = s[i]; } while (s[i++]); return d;
}
char *amae_strcat(char *d, const char *s) { amae_strcpy(d + amae_strlen(d), s); return d; }

/* Compilers may emit these ABI names for structure copies even under
 * -ffreestanding. They resolve to the same implementation on both platforms. */
#define AMAE_STRING_(x) #x
#define AMAE_STRING(x) AMAE_STRING_(x)
void *amae_abi_memcpy(void *, const void *, size_t) __asm__(AMAE_STRING(__USER_LABEL_PREFIX__) "memcpy");
void *amae_abi_memmove(void *, const void *, size_t) __asm__(AMAE_STRING(__USER_LABEL_PREFIX__) "memmove");
void *amae_abi_memset(void *, int, size_t) __asm__(AMAE_STRING(__USER_LABEL_PREFIX__) "memset");
int amae_abi_memcmp(const void *, const void *, size_t) __asm__(AMAE_STRING(__USER_LABEL_PREFIX__) "memcmp");
size_t amae_abi_strlen(const char *) __asm__(AMAE_STRING(__USER_LABEL_PREFIX__) "strlen");
void *amae_abi_memcpy(void *d, const void *s, size_t n) { return amae_memcpy(d, s, n); }
void *amae_abi_memmove(void *d, const void *s, size_t n) { return amae_memmove(d, s, n); }
void *amae_abi_memset(void *d, int c, size_t n) { return amae_memset(d, c, n); }
int amae_abi_memcmp(const void *a, const void *b, size_t n) { return amae_memcmp(a, b, n); }
size_t amae_abi_strlen(const char *s) { return amae_strlen(s); }
