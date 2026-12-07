#ifndef AMAE_MEM_H
#define AMAE_MEM_H
#include <stddef.h>
void *amae_memcpy(void *, const void *, size_t);
void *amae_memmove(void *, const void *, size_t);
void *amae_memset(void *, int, size_t);
int amae_memcmp(const void *, const void *, size_t);
size_t amae_strlen(const char *);
char *amae_strchr(const char *, int);
void *amae_memchr(const void *, int, size_t);
int amae_strcmp(const char *, const char *);
int amae_strncmp(const char *, const char *, size_t);
char *amae_strcpy(char *, const char *);
char *amae_strcat(char *, const char *);
#endif
