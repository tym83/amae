#!/usr/bin/env python3
"""Builds lib/wasm.amae from the pieces next to this file.

The interpreter's run loop is one `if` tree over the handler number of each
predecoded instruction. The handlers are written here once, as Amae
statements, with a weight that says how often the instruction runs in the
shared/wasm mix and the golden programs; they are numbered from the most
frequent, and the tree splits them so that each side carries about half the
weight, so a frequent instruction is found after few comparisons. The
pieces *.amae.in name handlers as {{NAME}} and the tree as {{DISPATCH}}.

    python3 tools/wasm-interp/build.py            writes lib/wasm.amae
    python3 tools/wasm-interp/build.py --check    fails if lib/wasm.amae differs
"""
from pathlib import Path
import re
import sys

SP = '(ps band 1048575)'
PC = '(ps shr 20)'
A = '(u32 ((ps shr 20) + 4) of code)'
B = '(u32 ((ps shr 20) + 8) of code)'
C = '(u32 ((ps shr 20) + 12) of code)'
B64 = '(u64 ((ps shr 20) + 8) of code)'
K = '((u32 (ps shr 20) of code) shr 8)'
T1 = '(u64 ((ps band 1048575) - 8) of stk)'
T2 = '(u64 ((ps band 1048575) - 16) of stk)'
T3 = '(u64 ((ps band 1048575) - 24) of stk)'
CHARGE = f'fuel = fuel - {K} - 0 * (byte ((fuel < {K}) * 64) of tb)'
NEXT = {0: 'ps = ps + 16777216', 1: 'ps = ps + 16777224', -1: 'ps = ps + 16777208',
        -2: 'ps = ps + 16777200', -3: 'ps = ps + 16777192'}
SIGN = '(1 shl 63)'
ABS = '9223372036854775807'
OVF = '9223372036854775807'


def D(x):
    return f'(decimal of bits {x})'


def bin_(expr):
    """pop 2 push 1; X is the first operand, Y the second."""
    e = expr.replace('X', T2).replace('Y', T1)
    return [f'put u64 ({e}) at ({SP} - 16) in stk', NEXT[-1]]


def un(expr):
    e = expr.replace('X', T1)
    return [f'put u64 ({e}) at ({SP} - 8) in stk', NEXT[0]]


def load(expr):
    e = expr.replace('ADDR', f'({T1} + {A})')
    return [f'put u64 ({e}) at ({SP} - 8) in stk', NEXT[0]]


def store(width):
    return [f'put {width} {T1} at ({T2} + {A}) in mem', NEXT[-2]]


H = []   # (name, weight, body lines)


def h(name, weight, body):
    H.append((name, weight, body))


# ---- locals, globals, constants
h('LGET', 10700, [f'put u64 (u64 (fp + {A}) of stk) at {SP} in stk', NEXT[1]])
h('LSET', 2200, [f'put u64 {T1} at (fp + {A}) in stk', NEXT[-1]])
h('LTEE', 1600, [f'put u64 {T1} at (fp + {A}) in stk', NEXT[0]])
h('CONST', 8600, [f'put u64 {B64} at {SP} in stk', NEXT[1]])
h('GGET', 300, [f'put u64 (u64 {A} of globals) at {SP} in stk', NEXT[1]])
h('GSET', 300, [f'put u64 {T1} at {A} in globals', NEXT[-1]])
# fused: local.get X; i32.const C; i32.add  -> push low32(local + C)
h('LGETADD', 3000, [f'put u64 (low 32 of ((u64 (fp + {A}) of stk) +% {B})) at {SP} in stk', NEXT[1]])
# fused: i32.const C; i32.add
h('ADDC', 1000, [f'put u64 (low 32 of ({T1} +% {B})) at ({SP} - 8) in stk', NEXT[0]])
# fused: local.get X; i32.load offset  /  local.get X; i64.load offset
h('LGETL32', 800, [f'put u64 (u32 ((u64 (fp + {B}) of stk) + {A}) of mem) at {SP} in stk', NEXT[1]])
h('LGETL64', 700, [f'put u64 (u64 ((u64 (fp + {B}) of stk) + {A}) of mem) at {SP} in stk', NEXT[1]])

# Fused assignments keep the original validation and segment fuel charges,
# but do not round-trip the result through a temporary operand-stack slot.
h('CONSTSET', 1000, [f'put u64 {B64} at (fp + {A}) in stk', NEXT[0]])
h('LGETSET', 400, [f'put u64 (u64 (fp + {A}) of stk) at (fp + {B}) in stk', NEXT[0]])
h('LGETADDSET', 400, [f'put u64 (low 32 of ((u64 (fp + {A}) of stk) +% {B})) at (fp + {C}) in stk', NEXT[0]])
h('LGETL32SET', 400, [f'put u64 (u32 ((u64 (fp + {B}) of stk) + {A}) of mem) at (fp + {C}) in stk', NEXT[0]])
h('LGETL64SET', 200, [f'put u64 (u64 ((u64 (fp + {B}) of stk) + {A}) of mem) at (fp + {C}) in stk', NEXT[0]])

# ---- control
h('HALT', 1, ['return to halted'])
h('SEG', 1500, [CHARGE, NEXT[0]])
h('CNT', 1, [f'put u32 ((u32 ({A} * 4) of counts) + 1) at ({A} * 4) in counts', NEXT[0]])
h('JMP', 400, [CHARGE, f'ps = {A} * 1048576 + {SP}'])
h('BR0', 100, [CHARGE, f'ps = {A} * 1048576 + fp + {B}'])
h('BR1', 60, [CHARGE, f'put u64 {T1} at (fp + {B}) in stk', f'ps = {A} * 1048576 + fp + {B} + 8'])
h('BRIF', 1900, [CHARGE, f'if {T1} == 0', NEXT[-1], 'return to next', 'end',
                  f'ps = {A} * 1048576 + {SP} - 8'])
h('BRIF0', 60, [CHARGE, f'if {T1} == 0', NEXT[-1], 'return to next', 'end',
                 f'ps = {A} * 1048576 + fp + {B}'])
h('BRIF1', 30, [CHARGE, f'if {T1} == 0', NEXT[-1], 'return to next', 'end',
                 f'put u64 {T2} at (fp + {B}) in stk', f'ps = {A} * 1048576 + fp + {B} + 8'])
h('IFZ', 400, [CHARGE, f'if {T1} == 0', f'ps = {A} * 1048576 + {SP} - 8', 'return to next', 'end', NEXT[-1]])
h('BRTABLE', 40, [CHARGE,
                  f'brt = {PC} + 16 + 16 * ((({T1} < {A}) * {T1}) + (({T1} >= {A}) * {A}))',
                  'if u32 (brt + 12) of code == 0',
                  'ps = (u32 (brt + 4) of code) * 1048576 + fp + u32 (brt + 8) of code',
                  'return to next', 'end',
                  f'put u64 {T2} at (fp + u32 (brt + 8) of code) in stk',
                  'ps = (u32 (brt + 4) of code) * 1048576 + fp + u32 (brt + 8) of code + 8'])
RET_TAIL = ['fp = (u64 (depth * 8) of frames) band 4294967295']
h('RET0', 500, [CHARGE, 'depth = depth - 1', 'ps = ((u64 (depth * 8) of frames) shr 32) * 1048576 + fp'] + RET_TAIL)
h('RET1', 400, [CHARGE, f'put u64 {T1} at fp in stk', 'depth = depth - 1',
                'ps = ((u64 (depth * 8) of frames) shr 32) * 1048576 + fp + 8'] + RET_TAIL)
h('CALL', 870, [CHARGE,
                f'if depth >= 1024 or {SP} - {B} + u32 ({C} * 32 + 24) of funcs > 262144',
                'return to exhausted', 'end',
                f'put u64 (({PC} + 16) * 4294967296 + fp) at (depth * 8) in frames',
                'depth = depth + 1',
                f'fp = {SP} - {B}',
                f'fill stk at {SP} with 0 for u32 ({C} * 32 + 20) of funcs',
                f'ps = {A} * 1048576 + {SP} + u32 ({C} * 32 + 20) of funcs'])
h('CALLIMP', 5, [CHARGE, f'aux = {A}', f'ps = ps + 16777216 - {B}', 'return to suspended'])
h('CALLI', 15, [CHARGE,
                f'callee = {T1}',
                'if callee >= tsize', 'return to undefined', 'end',
                'callee = u32 (callee * 4) of table',
                'if callee == 4294967295', 'return to uninitialized', 'end',
                f'if u32 (callee * 32 + 4) of funcs != {A}', 'return to mismatch', 'end',
                'ps = ps - 8',
                'if u32 (callee * 32 + 28) of funcs == 1',
                'aux = u32 (callee * 32 + 16) of funcs',
                f'ps = ps + 16777216 - {C}', 'return to suspended', 'end',
                f'if depth >= 1024 or {SP} - {C} + u32 (callee * 32 + 24) of funcs > 262144',
                'return to exhausted', 'end',
                f'put u64 (({PC} + 16) * 4294967296 + fp) at (depth * 8) in frames',
                'depth = depth + 1',
                f'fp = {SP} - {C}',
                f'fill stk at {SP} with 0 for u32 (callee * 32 + 20) of funcs',
                f'ps = (u32 (callee * 32 + 16) of funcs) * 1048576 + {SP} + u32 (callee * 32 + 20) of funcs'])
h('UNREACHABLE', 1, ['return to unreachable'])
h('DROP', 120, [NEXT[-1]])
h('NOP', 90, [NEXT[0]])
h('SELECT', 160, [f'put u64 (({T3} band (0 -% ({T1} != 0))) bor ({T2} band (0 -% ({T1} == 0)))) at ({SP} - 24) in stk',
                  NEXT[-2]])

# ---- memory
h('L32', 1530, load('u32 ADDR of mem'))
h('L64', 1250, load('u64 ADDR of mem'))
h('L8U', 300, load('byte ADDR of mem'))
h('L16U', 20, load('u16 ADDR of mem'))
h('L8S32', 10, load('low 32 of (signed 8 of (byte ADDR of mem))'))
h('L16S32', 10, load('low 32 of (s16 ADDR of mem)'))
h('L8S64', 5, load('signed 8 of (byte ADDR of mem)'))
h('L16S64', 5, load('s16 ADDR of mem'))
h('L32S64', 10, load('s32 ADDR of mem'))
h('S32', 780, store('u32'))
h('S64', 1600, store('u64'))
h('S8', 123, store('byte'))
h('S16', 10, store('u16'))
h('MSIZE', 5, [f'put u64 pages at {SP} in stk', NEXT[1]])
h('MGROW', 5, ['return to grow'])
h('MCOPY', 5, ['return to memcopy'])
h('MFILL', 5, ['return to memfill'])
h('MINIT', 2, ['return to meminit'])
h('DDROP', 2, [f'put byte 1 at {A} in dropped', NEXT[0]])
h('TINIT', 2, ['return to tableinit'])
h('EDROP', 2, [f'put byte 1 at (ndata + {A}) in dropped', NEXT[0]])
h('TCOPY', 2, ['return to tablecopy'])

# ---- i32
h('EQZ32', 500, un('X == 0'))
h('EQ32', 134, bin_('X == Y'))
h('NE32', 268, bin_('X != Y'))
h('LTS32', 111, bin_('(signed 32 of X) < (signed 32 of Y)'))
h('LTU32', 125, bin_('X < Y'))
h('GTS32', 30, bin_('(signed 32 of X) > (signed 32 of Y)'))
h('GTU32', 104, bin_('X > Y'))
h('LES32', 15, bin_('(signed 32 of X) <= (signed 32 of Y)'))
h('LEU32', 33, bin_('X <= Y'))
h('GES32', 21, bin_('(signed 32 of X) >= (signed 32 of Y)'))
h('GEU32', 70, bin_('X >= Y'))
h('CLZ32', 3, un('(clz of X) - 32'))
h('CTZ32', 3, un('ctz of (X bor 4294967296)'))
h('POPCNT32', 2, un('popcount of X'))
h('ADD32', 5078, bin_('low 32 of (X +% Y)'))
h('SUB32', 136, bin_('low 32 of (X -% Y)'))
h('MUL32', 190, bin_('low 32 of (X *% Y)'))
h('DIVS32', 5, [f'sx = signed 32 of {T2}', f'sy = signed 32 of {T1}',
                 f'put u64 (low 32 of (((sx * (1 - 2 * (sx < 0))) udiv (sy * (1 - 2 * (sy < 0)))) * '
                 f'(1 - 2 * ((sx < 0) bxor (sy < 0))) + 0 * ({OVF} + ((sx == -2147483648) * (sy == -1))))) '
                 f'at ({SP} - 16) in stk', NEXT[-1]])
h('DIVU32', 5, bin_('X udiv Y'))
h('REMS32', 5, [f'sx = signed 32 of {T2}', f'sy = signed 32 of {T1}',
                 f'put u64 (low 32 of (((sx * (1 - 2 * (sx < 0))) urem (sy * (1 - 2 * (sy < 0)))) * '
                 f'(1 - 2 * (sx < 0)))) at ({SP} - 16) in stk', NEXT[-1]])
h('REMU32', 5, bin_('X urem Y'))
h('AND32', 351, bin_('X band Y'))
h('OR32', 69, bin_('X bor Y'))
h('XOR32', 72, bin_('X bxor Y'))
h('SHL32', 230, bin_('low 32 of (X shl (Y band 31))'))
h('SHRS32', 15, bin_('low 32 of ((signed 32 of X) sar (Y band 31))'))
h('SHRU32', 33, bin_('X shr (Y band 31)'))
h('ROTL32', 3, bin_('low 32 of ((X shl (Y band 31)) bor (X shr ((32 - (Y band 31)) band 31)))'))
h('ROTR32', 3, bin_('low 32 of ((X shr (Y band 31)) bor (X shl ((32 - (Y band 31)) band 31)))'))

# ---- i64
h('EQZ64', 41, un('X == 0'))
h('EQ64', 22, bin_('X == Y'))
h('NE64', 86, bin_('X != Y'))
h('LTS64', 44, bin_('X < Y'))
h('LTU64', 43, bin_('X ult Y'))
h('GTS64', 39, bin_('X > Y'))
h('GTU64', 20, bin_('Y ult X'))
h('LES64', 10, bin_('X <= Y'))
h('LEU64', 10, bin_('X ule Y'))
h('GES64', 19, bin_('X >= Y'))
h('GEU64', 21, bin_('Y ule X'))
h('CLZ64', 3, un('clz of X'))
h('CTZ64', 3, un('ctz of X'))
h('POPCNT64', 2, un('popcount of X'))
h('ADD64', 237, bin_('X +% Y'))
h('SUB64', 84, bin_('X -% Y'))
h('MUL64', 54, bin_('X *% Y'))
h('DIVS64', 14, [f'sx = 0 -% ({T2} < 0)', f'sy = 0 -% ({T1} < 0)',
                  f'put u64 ((((({T2} bxor sx) -% sx) udiv (({T1} bxor sy) -% sy)) bxor (sx bxor sy)) -% (sx bxor sy) + '
                  f'0 * ({OVF} + (({T2} == (1 shl 63)) * ({T1} == -1)))) at ({SP} - 16) in stk', NEXT[-1]])
h('DIVU64', 5, bin_('X udiv Y'))
h('REMS64', 5, [f'sx = 0 -% ({T2} < 0)', f'sy = 0 -% ({T1} < 0)',
                 f'put u64 ((((({T2} bxor sx) -% sx) urem (({T1} bxor sy) -% sy)) bxor sx) -% sx) '
                 f'at ({SP} - 16) in stk', NEXT[-1]])
h('REMU64', 5, bin_('X urem Y'))
h('AND64', 70, bin_('X band Y'))
h('OR64', 34, bin_('X bor Y'))
h('XOR64', 14, bin_('X bxor Y'))
h('SHL64', 30, bin_('X shl Y'))
h('SHRS64', 10, bin_('X sar Y'))
h('SHRU64', 52, bin_('X shr Y'))
h('ROTL64', 3, bin_('X rotl Y'))
h('ROTR64', 3, bin_('X rotr Y'))

# ---- f32 (bit patterns; arithmetic through the kernel layer's kl_fp_*)
NAN32X = '((X band 2147483647) > 2139095040)'
NAN32Y = '((Y band 2147483647) > 2139095040)'
KEYX = '((X band 2147483647) * (1 - 2 * (X shr 31)))'
KEYY = '((Y band 2147483647) * (1 - 2 * (Y shr 31)))'
h('EQF32', 3, bin_(f'(1 - {NAN32X}) * (1 - {NAN32Y}) * ({KEYX} == {KEYY})'))
h('NEF32', 3, bin_(f'1 - (1 - {NAN32X}) * (1 - {NAN32Y}) * ({KEYX} == {KEYY})'))
h('LTF32', 3, bin_(f'(1 - {NAN32X}) * (1 - {NAN32Y}) * ({KEYX} < {KEYY})'))
h('GTF32', 3, bin_(f'(1 - {NAN32X}) * (1 - {NAN32Y}) * ({KEYX} > {KEYY})'))
h('LEF32', 3, bin_(f'(1 - {NAN32X}) * (1 - {NAN32Y}) * ({KEYX} <= {KEYY})'))
h('GEF32', 3, bin_(f'(1 - {NAN32X}) * (1 - {NAN32Y}) * ({KEYX} >= {KEYY})'))
h('ABSF32', 3, un('X band 2147483647'))
h('NEGF32', 3, un('X bxor 2147483648'))
h('COPYSIGNF32', 3, bin_('(X band 2147483647) bor (Y band 2147483648)'))
h('ADDF32', 3, bin_('kl_fp_f32_add of X, Y'))
h('SUBF32', 3, bin_('kl_fp_f32_sub of X, Y'))
h('MULF32', 3, bin_('kl_fp_f32_mul of X, Y'))
h('DIVF32', 3, bin_('kl_fp_f32_div of X, Y'))
h('SQRTF32', 3, un('kl_fp_f32_sqrt of X'))
# rounding of f32 through f64: exact, since every f32 is an f64 and an integral result fits back
WIDE = [f'perform wasm_f32_wide with {T1} into wide']
WIDE2 = [f'perform wasm_f32_wide with {T2} into wide', f'perform wasm_f32_wide with {T1} into wide2']
h('NEARESTF32', 3, WIDE + [f'put u64 (kl_fp_f32_round of (kl_fp_nearest of wide)) at ({SP} - 8) in stk', NEXT[0]])
h('MINF32', 3, WIDE2 + [f'put u64 (kl_fp_f32_round of (kl_fp_min of wide, wide2)) at ({SP} - 16) in stk', NEXT[-1]])
h('MAXF32', 3, WIDE2 + [f'put u64 (kl_fp_f32_round of (kl_fp_max of wide, wide2)) at ({SP} - 16) in stk', NEXT[-1]])

# ---- f64 (Amae decimals are IEEE doubles)
NAN64X = f'((X band {ABS}) > 9218868437227405312)'
NAN64Y = f'((Y band {ABS}) > 9218868437227405312)'
h('EQF64', 17, bin_(f'(1 - {NAN64X}) * (1 - {NAN64Y}) * ({D("X")} == {D("Y")})'))
h('NEF64', 5, bin_(f'1 - (1 - {NAN64X}) * (1 - {NAN64Y}) * ({D("X")} == {D("Y")})'))
h('LTF64', 17, bin_(f'{D("X")} < {D("Y")}'))
h('GTF64', 10, bin_(f'{D("X")} > {D("Y")}'))
h('LEF64', 5, bin_(f'({D("X")} < {D("Y")}) bor ({D("X")} == {D("Y")})'))
h('GEF64', 5, bin_(f'({D("X")} > {D("Y")}) bor ({D("X")} == {D("Y")})'))
h('ABSF64', 5, un(f'X band {ABS}'))
h('NEGF64', 5, un(f'X bxor {SIGN}'))
h('COPYSIGNF64', 3, bin_(f'(X band {ABS}) bor (Y band {SIGN})'))
h('ADDF64', 10, bin_(f'bits of ({D("X")} + {D("Y")})'))
h('SUBF64', 10, bin_(f'bits of ({D("X")} - {D("Y")})'))
h('MULF64', 10, bin_(f'bits of ({D("X")} * {D("Y")})'))
# a zero divisor is replaced by one, and the result by the IEEE answer for x / 0
ZY = f'(({T1} band {ABS}) == 0)'
h('DIVF64', 10, [f'sx = bits of ({D(T2)} / ({D(T1)} + {ZY}))',
                 f'sy = (((({T2} band {ABS}) == 0) bor (({T2} band {ABS}) > 9218868437227405312)) * 9221120237041090560) + '
                 f'((1 - ((({T2} band {ABS}) == 0) bor (({T2} band {ABS}) > 9218868437227405312))) * '
                 f'(9218868437227405312 bor (({T2} bxor {T1}) band {SIGN})))',
                 f'put u64 ((sx band ({ZY} - 1)) bor (sy band (0 -% {ZY}))) at ({SP} - 16) in stk', NEXT[-1]])
h('SQRTF64', 3, [f'perform wasm_f64_sqrt with {T1} into wide', f'put u64 wide at ({SP} - 8) in stk', NEXT[0]])
h('MINF64', 3, bin_('kl_fp_min of X, Y'))
h('MAXF64', 3, bin_('kl_fp_max of X, Y'))


def big(x):
    return f'(((({x} shr 52) band 2047) >= 1075) * (0 -% 1))'


def keep(x):
    """|x| >= 2^52, an infinity or a NaN (made quiet) stays as it is."""
    return f'(({x} bor ((({x} band {ABS}) > 9218868437227405312) * 2251799813685248)) band {big(x)})'


def floor_e(x):
    return f'{keep(x)} bor ((bits of ((whole of {D(x)}) + 0.0) bor ({x} band {SIGN})) band (bnot {big(x)}))'


def ceil_e(x):
    return f'{keep(x)} bor (((bits of (0.0 - (whole of (0.0 - {D(x)})))) bor ({x} band {SIGN})) band (bnot {big(x)}))'


def trunc_e(x):
    return f'{keep(x)} bor ((bits of ((whole of {D("(" + x + " band " + ABS + ")")}) + 0.0) bor ({x} band {SIGN})) band (bnot {big(x)}))'


h('FLOORF64', 3, un(floor_e('X')))
h('CEILF64', 3, un(ceil_e('X')))
h('TRUNCF64', 3, un(trunc_e('X')))
h('CEILF32', 3, WIDE + [f'put u64 (kl_fp_f32_round of ({ceil_e("wide")})) at ({SP} - 8) in stk', NEXT[0]])
h('FLOORF32', 3, WIDE + [f'put u64 (kl_fp_f32_round of ({floor_e("wide")})) at ({SP} - 8) in stk', NEXT[0]])
h('TRUNCF32', 3, WIDE + [f'put u64 (kl_fp_f32_round of ({trunc_e("wide")})) at ({SP} - 8) in stk', NEXT[0]])
h('NEARESTF64', 3, un('kl_fp_nearest of X'))

# ---- conversions
h('WRAP', 74, un('low 32 of X'))
h('EXTS', 20, un('signed 32 of X'))
h('EXTU', 84, [NEXT[0]])
TRAPCONV = '0 * (byte (((byte 0 of flag) == 1) * 72) of tb) + 0 * (' + OVF + ' + ((byte 0 of flag) == 2))'
for name, fn, src, low in (('I32TRUNCF32S', 'kl_fp_trunc_i32', 32, True), ('I32TRUNCF32U', 'kl_fp_trunc_u32', 32, True),
                           ('I32TRUNCF64S', 'kl_fp_trunc_i32', 64, True), ('I32TRUNCF64U', 'kl_fp_trunc_u32', 64, True),
                           ('I64TRUNCF32S', 'kl_fp_trunc_i64', 32, False), ('I64TRUNCF32U', 'kl_fp_trunc_u64', 32, False),
                           ('I64TRUNCF64S', 'kl_fp_trunc_i64', 64, False), ('I64TRUNCF64U', 'kl_fp_trunc_u64', 64, False)):
    pre = WIDE if src == 32 else [f'wide = {T1}']
    val = f'{fn} of wide, flag'
    if low:
        val = f'low 32 of ({val})'
    h(name, 3, pre + [f'put u64 (({val}) + {TRAPCONV}) at ({SP} - 8) in stk', NEXT[0]])
h('F32CONVI32S', 3, un('kl_fp_f32_round of (bits of ((signed 32 of X) + 0.0))'))
h('F32CONVI32U', 3, un('kl_fp_f32_round of (bits of (X + 0.0))'))
h('F32CONVI64S', 3, [f'perform wasm_i64_f32 with {T1}, 0 into wide', f'put u64 wide at ({SP} - 8) in stk', NEXT[0]])
h('F32CONVI64U', 3, [f'perform wasm_i64_f32 with {T1}, 1 into wide', f'put u64 wide at ({SP} - 8) in stk', NEXT[0]])
h('F64CONVI32S', 5, un('bits of ((signed 32 of X) + 0.0)'))
h('F64CONVI32U', 5, un('bits of (X + 0.0)'))
h('F64CONVI64S', 5, un('bits of (X + 0.0)'))
NEGX = '(0 -% (X < 0))'
h('F64CONVI64U', 5, un(f'((bits of (((X shr 1) bor (X band 1)) * 2.0)) band {NEGX}) bor ((bits of (X + 0.0)) band (bnot {NEGX}))'))
h('DEMOTE', 3, un('kl_fp_f32_round of X'))
h('PROMOTE', 3, WIDE + [f'put u64 wide at ({SP} - 8) in stk', NEXT[0]])

NAMES = [n for n, _, _ in H]
assert len(NAMES) == len(set(NAMES))


def numbering():
    """Handlers numbered from the most frequent."""
    order = sorted(H, key=lambda x: -x[1])
    return {name: i for i, (name, _, _) in enumerate(order)}, order


def tree(order, lo, hi, indent):
    """Dispatch over handler numbers lo..hi-1: a split that puts about half
    the weight on each side, so frequent handlers sit near the top."""
    pad = '    ' * indent
    if hi - lo == 1:
        name, _, body = order[lo]
        out = [f'{pad}# {name}']
        out += [pad + line for line in body]
        if body[-1] not in ('return to halted',) and not body[-1].startswith('return to '):
            out.append(pad + 'return to next')
        elif body[-1] == 'return to halted':
            pass
        return out
    total = sum(w for _, w, _ in order[lo:hi])
    acc, split = 0, lo + 1
    for i in range(lo, hi - 1):
        acc += order[i][1]
        split = i + 1
        if acc * 2 >= total:
            break
    out = []
    if split - lo == 1:
        out.append(f'{pad}if byte (ps shr 20) of code == {lo}')
    else:
        out.append(f'{pad}if byte (ps shr 20) of code < {split}')
    out += tree(order, lo, split, indent + 1)
    out.append(f'{pad}end')
    out += tree(order, split, hi, indent)
    return out


HERE = Path(__file__).resolve().parent
TARGET = HERE.parent.parent / 'lib' / 'wasm.amae'


def bounded_leb(text):
    """Read common single-byte immediates in place; copy at most ten bytes.

    Ritual arguments have value semantics. Passing an owned module buffer
    to wasm_leb copies the entire module for each immediate, unlike passing
    a granted region. Keep the public decoder and its malformed/overflow
    checks, but give its multi-byte path only the bytes it can inspect.
    """
    for name in ('wasm_load', 'wasm_const', 'wasm_code'):
        text = re.sub(r'(?m)^(ritual ' + name + r'[^\n]*\n)',
                      r'\1    durable leb_at = 0\n'
                      r'    durable leb_byte = 0\n'
                      r'    durable leb_len = 0\n'
                      r'    durable leb_small = bytes 0\n', text)

    def expand(match):
        indent, origin, width, sign = match.groups()
        maximum = (int(width) + 6) // 7
        value = 'leb_byte - 128 * (leb_byte >= 64)' if sign == '1' else 'leb_byte'
        lines = [
            f'leb_at = {origin}',
            'if leb_at >= length of bin',
            '    r = [0, -1]',
            'else',
            '    leb_byte = byte leb_at of bin',
            '    if leb_byte < 128',
            f'        r = [{value}, leb_at + 1]',
            '    else',
            f'        leb_len = {maximum}',
            '        if leb_at + leb_len > length of bin',
            '            leb_len = length of bin - leb_at',
            '        end',
            '        leb_small = bytes leb_len',
            '        copy leb_len from bin at leb_at to leb_small at 0',
            f'        perform wasm_leb with leb_small, 0, {width}, {sign} into r',
            '        if r[2] >= 0',
            '            r[2] = r[2] + leb_at',
            '        end',
            '    end',
            'end',
        ]
        return '\n'.join(indent + line for line in lines)

    text = re.sub(r'(?m)^( +)perform wasm_leb with bin, ([^,\n]+), (32|64), ([01]) into r$',
                  expand, text)
    if 'perform wasm_leb with bin,' in text:
        raise ValueError('an unhandled LEB call would copy the module')
    return text


def build():
    numbers, order = numbering()
    pieces = sorted(HERE.glob('*.amae.in'))
    text = '\n'.join(p.read_text().strip('\n') + '\n' for p in pieces)
    text = bounded_leb(text)
    text = text.replace('{{DISPATCH}}', '\n'.join(tree(order, 0, len(order), 2)))
    for name, i in numbers.items():
        text = text.replace('{{' + name + '}}', str(i))
    left = re.findall(r'\{\{\w+\}\}', text)
    if left:
        raise SystemExit(f'unknown handlers: {left}')
    return text


if __name__ == '__main__':
    text = build()
    if sys.argv[1:] == ['--check']:
        if TARGET.read_text() != text:
            raise SystemExit('lib/wasm.amae differs from tools/wasm-interp; run tools/wasm-interp/build.py')
    else:
        TARGET.write_text(text)
