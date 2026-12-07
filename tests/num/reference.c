/* Deliberately a separate translation unit: this side always calls libc. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
void reference_text(double d, char out[40]) {
    if (isnan(d)) { strcpy(out, "nan"); return; }
    if (isinf(d)) { strcpy(out, d < 0 ? "-inf" : "inf"); return; }
    for (int p = 1; p <= 17; p++) {
        snprintf(out, 40, "%.*g", p, d);
        if (strtod(out, NULL) == d) break;
    }
    if (!strchr(out, '.') && !strchr(out, 'e') && !strchr(out, 'n')) strcat(out, ".0");
}
double reference_parse(const char *s, char **end) { return strtod(s, end); }
double reference_floor(double x) { return floor(x); }
double reference_mod(double x, double y) { return fmod(x, y); }
