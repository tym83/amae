#include "fmt.h"
#include "num.h"
#include "mem.h"
#include "../platform.h"
typedef struct { char *p; size_t cap, n; } Output;
static void emit(Output *o, char c) { if (o->n + 1 < o->cap) o->p[o->n] = c; o->n++; }
int amae_vsnprintf(char *dst, size_t cap, const char *fmt, va_list args) {
    Output out = {dst, cap, 0}; va_list ap; va_copy(ap, args);
    for (; *fmt; fmt++) {
        if (*fmt != '%') { emit(&out, *fmt); continue; }
        fmt++;
        if (*fmt == '%') { emit(&out, '%'); continue; }
        int zero = *fmt == '0', width = 0, precision = -1;
        while (*fmt >= '0' && *fmt <= '9') width = width * 10 + *fmt++ - '0';
        if (*fmt == '.') {
            fmt++; precision = 0;
            if (*fmt == '*') { precision = va_arg(ap, int); fmt++; }
            else while (*fmt >= '0' && *fmt <= '9') precision = precision * 10 + *fmt++ - '0';
        }
        int length = 0;
        if (*fmt == 'z') { length = 3; fmt++; }
        else if (*fmt == 'l') { length = 1; fmt++; if (*fmt == 'l') { length = 2; fmt++; } }
        char buf[64]; const char *s = buf; size_t n = 0;
        if (*fmt == 's') {
            s = va_arg(ap, const char *); if (!s) s = "(null)";
            while (s[n] && (precision < 0 || n < (size_t)precision)) n++;
            zero = 0;
        } else if (*fmt == 'c') { buf[0] = (char)va_arg(ap, int); n = 1; }
        else if (*fmt == 'g') n = (size_t)amae_general(va_arg(ap, double), precision < 0 ? 6 : precision, buf);
        else if (*fmt == 'd' || *fmt == 'i' || *fmt == 'u' || *fmt == 'x') {
            uint64_t v; int neg = 0;
            if (*fmt == 'd' || *fmt == 'i') {
                int64_t x = length == 2 ? va_arg(ap, long long) : length == 1 ? va_arg(ap, long) : length == 3 ? va_arg(ap, ptrdiff_t) : va_arg(ap, int);
                neg = x < 0; v = neg ? -(uint64_t)x : (uint64_t)x;
            } else v = length == 2 ? va_arg(ap, unsigned long long) : length == 1 ? va_arg(ap, unsigned long) : length == 3 ? va_arg(ap, size_t) : va_arg(ap, unsigned);
            unsigned base = *fmt == 'x' ? 16 : 10; char reverse[32]; int k = 0;
            do { reverse[k++] = "0123456789abcdef"[v % base]; v /= base; } while (v);
            if (neg) buf[n++] = '-';
            while (k) buf[n++] = reverse[--k];
        } else { va_end(ap); if (cap) dst[0] = 0; return -1; }
        size_t skip = 0;
        if (zero && n && s[0] == '-') { emit(&out, '-'); skip = 1; }
        for (int i = (int)n; i < width; i++) emit(&out, zero ? '0' : ' ');
        for (size_t i = skip; i < n; i++) emit(&out, s[i]);
    }
    va_end(ap);
    if (cap) dst[out.n < cap ? out.n : cap - 1] = 0;
    return (int)out.n;
}
int amae_snprintf(char *dst, size_t cap, const char *fmt, ...) {
    va_list ap; va_start(ap, fmt); int n = amae_vsnprintf(dst, cap, fmt, ap); va_end(ap); return n;
}
int amae_printf(int stream, const char *fmt, ...) {
    va_list ap; va_start(ap, fmt); int n = amae_vsnprintf(NULL, 0, fmt, ap); va_end(ap);
    if (n < 0) return n;
    char *s = pf_alloc((size_t)n + 1);
    if (!s) { pf_write(2, "amae: out of memory\n", sizeof "amae: out of memory\n" - 1); pf_out_of_memory(); }
    va_start(ap, fmt); amae_vsnprintf(s, (size_t)n + 1, fmt, ap); va_end(ap);
    pf_write(stream, s, (size_t)n); pf_free(s); return n;
}
void amae_puts(int stream, const char *s) { pf_write(stream, s, amae_strlen(s)); }
