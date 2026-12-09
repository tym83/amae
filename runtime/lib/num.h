#ifndef AMAE_NUM_H
#define AMAE_NUM_H
#include <stdint.h>
#include "local.h"
extern AMAE_INSTANCE_LOCAL int amae_num_range;
double amae_strtod(const char *, char **);
double amae_floor(double);
double amae_fmod(double, double);
void amae_decimal_text(double, char out[40]);
int amae_general(double, int precision, char *out);
int64_t amae_strtoll(const char *, char **, int);
uint64_t amae_strtoull(const char *, char **, int);
#endif
