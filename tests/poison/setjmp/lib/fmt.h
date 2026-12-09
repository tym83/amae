#ifndef AMAE_FMT_H
#define AMAE_FMT_H
#include <stddef.h>
#include <stdarg.h>
int amae_vsnprintf(char *, size_t, const char *, va_list);
int amae_snprintf(char *, size_t, const char *, ...);
int amae_printf(int stream, const char *, ...);
void amae_puts(int stream, const char *);
#endif
