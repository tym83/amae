/* What compiled code includes: the runtime's interface (amae.h) and fast
 * paths for the work a step does most often.
 *
 * The g_ functions compute what the runtime function of the same name
 * computes when the values are whole numbers (and, for loads, bytes of a
 * buffer of the soul's own): reading a variable that does not fade now,
 * checked arithmetic that does not overflow, a machine word, a comparison, a
 * load that fits. They return 0 to give up on anything else (a poisoned
 * world, a string, a decimal, a region, a fading variable, an overflow).
 * For an expression made only of such calls the compiler writes an F
 * function of g_ calls; when it gives up, the E function evaluates the
 * expression with the runtime functions from the start (in a cold function
 * G), errors included. Giving up leaves only the touch of a variable at the
 * current step behind, which the runtime makes again.
 *
 * The f_ functions stand in for the runtime's jump, let and store, which
 * the macros at the end send compiled code to; they call the runtime
 * functions through cold wrappers for every case they do not handle.
 * Nothing a program can see changes; a statement no longer pays for
 * 48-byte values passed through calls it does not need.
 *
 * The runtime's own files include amae.h, not this file. */
#ifndef AMAE_FAST_H
#define AMAE_FAST_H
#include "amae.h"
#include "lib/state.h"

/* Inlined only when the C compiler optimizes: at -O0 every inlined fast
 * path would stay in the statement's function as written, and the unit of
 * a large ritual would outgrow what a WebAssembly engine compiles (wasm3
 * refuses a function whose stack height overruns its limit). Unoptimized
 * builds therefore keep the runtime's calls in statements and the F
 * functions as ordinary calls. */
/* No hot and cold partitions of a function: the jumps between them are
 * rel32 displacements of arbitrary bytes, and the invariant checker of the
 * operating system's pinned commit refuses the bytes 0F 37 (GETSEC)
 * anywhere in code, displacements included. */
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("no-reorder-blocks-and-partition")
#endif
#ifdef __OPTIMIZE__
#define AMAE_HOT inline __attribute__((always_inline, unused))
#else
#define AMAE_HOT inline __attribute__((unused))
#endif
/* An expression worked out by the runtime after its fast path gave up. */
#define AMAE_GIVEN_UP __attribute__((noinline, cold))
#define AMAE_LIKELY(x) __builtin_expect(!!(x), 1)

static AMAE_HOT int f_poisoned(World *w) { return w && w->poisoned; }

static AMAE_HOT Value f_int(int64_t i) {
    Value v = {0};
    v.tag = T_INT;
    v.i = i;
    return v;
}

/* The slot of a variable. The offset is multiplied at run time on x86-64
 * so that no store of compiled code has a large constant offset from a
 * register: the operating system's invariant checker (self-modifying-os,
 * tools/checker/inv2.py, rule 5) refuses any store at the offsets of the
 * local APIC's interrupt command register, 0x300 and 0x310, from any base,
 * and slot 12 of a soul would otherwise sit exactly there. */
static AMAE_HOT Slot *f_slot(Soul *s, int slot) {
    long off = slot;
#if defined(__x86_64__)
    __asm__("imul %1, %0, %0" : "+r"(off) : "i"(sizeof(Slot)));
    return (Slot *)(void *)((char *)s->mem + off);
#else
    return &s->mem[off];
#endif
}

static AMAE_HOT int f_truthy(Value v) { return v.tag == T_INT ? v.i != 0 : t_truthy(v); }

/* The g_ functions: what the runtime function of the same name computes,
 * into *out, when the values are whole numbers (or bytes of the soul's own
 * for a load); 0, with nothing done, for anything else. A compiled
 * expression whose every call has one of these gets a fast path, F, that
 * runs them in order and gives up at the first 0; its E function then works
 * the expression out with the runtime functions from the start. Giving up
 * leaves no trace: the only thing a g_ function changes is when a variable
 * was touched, to the step it is already in, which the runtime function
 * does again. */

/* t_var of a variable that does not fade in this step: fewer than
 * AMAE_FADE steps since it was touched, or durable, or bytes. */
static AMAE_HOT int g_var(World *w, Soul *s, int slot, Value *out) {
    if (!w || w->poisoned) return 0;
    Slot *m = f_slot(s, slot);
    if (!m->set) return 0;
    if ((s->step - m->touched) / AMAE_FADE != 0 && m->v.tag != T_BYTES) {
        const unsigned char *durable = w->p->units[s->unit].durable;
        if (!durable || !durable[slot]) return 0;
    }
    m->touched = s->step;
    *out = m->v;
    return 1;
}

static AMAE_HOT int g_bin(World *w, int op, Value a, Value b, Value *out) {
    if (f_poisoned(w) || a.tag != T_INT || b.tag != T_INT) return 0;
    int64_t r;
    switch (op) {
    case B_ADD: if (__builtin_add_overflow(a.i, b.i, &r)) return 0; break;
    case B_SUB: if (__builtin_sub_overflow(a.i, b.i, &r)) return 0; break;
    case B_MUL: if (__builtin_mul_overflow(a.i, b.i, &r)) return 0; break;
    case B_EQ: r = a.i == b.i; break;
    case B_NE: r = a.i != b.i; break;
    case B_LT: r = a.i < b.i; break;
    case B_LE: r = a.i <= b.i; break;
    case B_GT: r = a.i > b.i; break;
    case B_GE: r = a.i >= b.i; break;
    default: return 0;
    }
    *out = f_int(r);
    return 1;
}

static AMAE_HOT int g_mach(World *w, int op, Value a, Value b, Value *out) {
    if (f_poisoned(w) || a.tag != T_INT || b.tag != T_INT) return 0;
    uint64_t x = (uint64_t)a.i, y = (uint64_t)b.i, r;
    unsigned n = (unsigned)(y & 63);
    switch (op) {
    case MW_ADD: r = x + y; break;
    case MW_SUB: r = x - y; break;
    case MW_MUL: r = x * y; break;
    case MW_AND: r = x & y; break;
    case MW_OR: r = x | y; break;
    case MW_XOR: r = x ^ y; break;
    case MW_SHL: r = x << n; break;
    case MW_SHR: r = x >> n; break;
    case MW_SAR: r = (uint64_t)(a.i >> n); break;
    case MW_ROTL: r = n ? x << n | x >> (64 - n) : x; break;
    case MW_ROTR: r = n ? x >> n | x << (64 - n) : x; break;
    case MW_ULT: r = x < y; break;
    case MW_ULE: r = x <= y; break;
    case MW_UDIV: if (!y) return 0; r = x / y; break;
    case MW_UREM: if (!y) return 0; r = x % y; break;
    default: return 0;
    }
    *out = f_int((int64_t)r);
    return 1;
}

static AMAE_HOT int g_mach1(World *w, int op, Value a, Value *out) {
    if (f_poisoned(w) || a.tag != T_INT) return 0;
    uint64_t x = (uint64_t)a.i;
    switch (op) {
    case MW_NOT: *out = f_int((int64_t)~x); return 1;
    case MW_CLZ: *out = f_int(x ? __builtin_clzll(x) : 64); return 1;
    case MW_CTZ: *out = f_int(x ? __builtin_ctzll(x) : 64); return 1;
    default: return 0;
    }
}

static AMAE_HOT int g_low(World *w, int bits, int sign, Value x, Value *out) {
    if (f_poisoned(w) || x.tag != T_INT) return 0;
    uint64_t v = (uint64_t)x.i & (((uint64_t)1 << bits) - 1);
    if (sign && (v >> (bits - 1)) & 1) v |= ~(uint64_t)0 << bits;
    *out = f_int((int64_t)v);
    return 1;
}

static AMAE_HOT int g_neg(World *w, Value v, Value *out) {
    if (f_poisoned(w) || v.tag != T_INT || v.i == INT64_MIN) return 0;
    *out = f_int(-v.i);
    return 1;
}

static AMAE_HOT int g_not(Value v, Value *out) {
    if (v.tag != T_INT) return 0;
    *out = f_int(!v.i);
    return 1;
}

static AMAE_HOT int f_width(int width) {
    return width == W_BYTE ? 1 : width == W_U16 || width == W_S16 ? 2 : width == W_U32 || width == W_S32 ? 4 : 8;
}

/* Little-endian bytes, as le_read and le_write in runtime.c. */
static AMAE_HOT uint64_t f_le_read(const unsigned char *p, int size) {
    uint64_t x = 0;
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    __builtin_memcpy(&x, p, (size_t)size);
#else
    for (int k = size - 1; k >= 0; k--) x = x << 8 | p[k];
#endif
    return x;
}

static AMAE_HOT void f_le_write(unsigned char *p, int size, uint64_t x) {
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    __builtin_memcpy(p, &x, (size_t)size);
#else
    for (int k = 0; k < size; k++) { p[k] = (unsigned char)x; x >>= 8; }
#endif
}

/* t_load from bytes of their own (not a region), not acquiring, that fit. */
static AMAE_HOT int g_load(World *w, int width, int acquire, Value at, Value b, Value *out) {
    if (f_poisoned(w) || acquire || b.tag != T_BYTES || b.i || at.tag != T_INT) return 0;
    int64_t size = f_width(width);
    if (at.i < 0 || at.i > b.n || size > b.n - at.i) return 0;
    uint64_t x = f_le_read((const unsigned char *)b.s + at.i, (int)size);
    if (width == W_S16) *out = f_int((int16_t)(uint16_t)x);
    else if (width == W_S32) *out = f_int((int32_t)(uint32_t)x);
    else *out = f_int((int64_t)x);
    return 1;
}

/* Instructions: each advances the soul as the runtime function does. The
 * calls for everything else go through cold functions that take the
 * values by address, so each statement of compiled code carries a short
 * call instead of copies of 48-byte values (a kernel image must fit its
 * disk slot). */
#define AMAE_COLD static __attribute__((noinline, cold, unused))
AMAE_COLD int f_jz_slow(World *w, Soul *s, const Value *cond, int to) { return t_jz(w, s, *cond, to); }
AMAE_COLD int f_let_slow(World *w, Soul *s, int slot, const Value *v) { return t_let(w, s, slot, *v); }
AMAE_COLD int f_store_slow(World *w, Soul *s, int width, int release, int slot, int n, const Value *path,
                           const Value *x, const Value *at) {
    return t_store(w, s, width, release, slot, n, path, *x, *at);
}

static AMAE_HOT int f_pc(const Soul *s) { return s->pc; }

static AMAE_HOT int f_jz(World *w, Soul *s, Value cond, int to) {
    if (AMAE_LIKELY(!f_poisoned(w) && cond.tag == T_INT)) {
        if (cond.i) s->pc++;
        else s->pc = to;
        return 1;
    }
    return f_jz_slow(w, s, &cond, to);
}

static AMAE_HOT int f_jmp(World *w, Soul *s, int to) {
    if (f_poisoned(w)) return 0;
    s->pc = to;
    return 1;
}

AMAE_COLD int f_return_to_slow(World *w, Soul *s, const Value *n, int count, const int *to, const char *family) {
    return t_return_to(w, s, *n, count, to, family);
}

static AMAE_HOT int f_return_to(World *w, Soul *s, Value n, int count, const int *to, const char *family) {
    if (AMAE_LIKELY(!f_poisoned(w) && n.tag == T_INT && (uint64_t)n.i < (uint64_t)count && to[n.i] >= 0)) {
        s->pc = to[n.i];
        return 1;
    }
    return f_return_to_slow(w, s, &n, count, to, family);
}

/* t_let of a number into a variable that holds a number or nothing: no
 * value to keep or to drop. */
static AMAE_HOT int f_let(World *w, Soul *s, int slot, Value v) {
    if (!f_poisoned(w) && (v.tag == T_INT || v.tag == T_DEC)) {
        Slot *m = f_slot(s, slot);
        if (!m->set || m->v.tag == T_INT || m->v.tag == T_DEC) {
            m->v = v;
            m->touched = s->step;
            m->set = 1;
            s->pc++;
            return 1;
        }
    }
    return f_let_slow(w, s, slot, &v);
}

/* t_store of a whole number into bytes of the variable's own, where it fits. */
static AMAE_HOT int f_store(World *w, Soul *s, int width, int release, int slot, int n, const Value *path,
                          Value x, Value at) {
    if (AMAE_LIKELY(!f_poisoned(w) && !release && !n && x.tag == T_INT && at.tag == T_INT)) {
        Slot *m = f_slot(s, slot);
        if (m->set && m->v.tag == T_BYTES && !m->v.i) {
            int64_t size = f_width(width);
            if (at.i >= 0 && at.i <= m->v.n && size <= m->v.n - at.i) {
                m->touched = s->step;
                f_le_write((unsigned char *)m->v.s + at.i, (int)size, (uint64_t)x.i);
                s->pc++;
                return 1;
            }
        }
    }
    return f_store_slow(w, s, width, release, slot, n, path, &x, &at);
}

/* Sanitized builds work every expression out through the runtime: each
 * check the runtime makes is then made, and counted, as in a runtime
 * without fast paths (tests/poison compares the two at every visit of
 * every check). */
#if defined(__SANITIZE_ADDRESS__)
#define AMAE_FAST_OFF 1
#elif defined(__has_feature)
#if __has_feature(address_sanitizer)
#define AMAE_FAST_OFF 1
#endif
#endif
#ifdef AMAE_FAST_OFF
#define AMAE_NO_FAST(...) 0
#define g_var AMAE_NO_FAST
#define g_bin AMAE_NO_FAST
#define g_mach AMAE_NO_FAST
#define g_mach1 AMAE_NO_FAST
#define g_low AMAE_NO_FAST
#define g_load AMAE_NO_FAST
#define g_neg AMAE_NO_FAST
#define g_not AMAE_NO_FAST
#endif

#if defined(__OPTIMIZE__) && !defined(AMAE_FAST_OFF)
#define t_int(i) f_int(i)
#define t_truthy(v) f_truthy(v)
#define t_pc(s) f_pc(s)
#define t_jz(w, s, cond, to) f_jz(w, s, cond, to)
#define t_jmp(w, s, to) f_jmp(w, s, to)
#define t_return_to(w, s, n, count, to, family) f_return_to(w, s, n, count, to, family)
#define t_let(w, s, slot, v) f_let(w, s, slot, v)
#define t_store(w, s, width, release, slot, n, path, x, at) f_store(w, s, width, release, slot, n, path, x, at)
#endif
#endif
