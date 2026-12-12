"""Random WebAssembly modules for wasm-differential (docs/design/kernel.md 6.8).

generate(seed, index) gives the text of one module: WebAssembly 1.0 with
bulk memory and mutable globals, nothing later. Its export "run" takes
nothing and returns an i64 that folds every value the module computed, so
two engines that agree on it agree on each instruction's result. A float is
folded by its bits after a NaN is replaced by the canonical NaN, since the
specification lets engines differ in the sign and payload of a NaN. For the
same reason a float is made canonical wherever its NaN bits could leak into
a value that is not a NaN: before a reinterpret to an integer, before a
store to memory (which an integer load can read back) and as the sign
operand of copysign.

Operations that could trap are guarded (divisors, conversions, addresses,
segment ranges), so a module traps only where it was built to: one in six
ends with one deliberate trap. Every function runs at least once and every
body from its start to its end, loops run a few times, and each module also
computes a tenth of all value instructions explicitly (SWEEP), so every
opcode is executed in every batch.
"""
import random

I32, I64, F32, F64 = 'i32', 'i64', 'f32', 'f64'
TYPES = (I32, I64, F32, F64)

UNARY = {
    I32: ['i32.clz', 'i32.ctz', 'i32.popcnt'],
    I64: ['i64.clz', 'i64.ctz', 'i64.popcnt'],
    F32: ['f32.abs', 'f32.neg', 'f32.ceil', 'f32.floor', 'f32.trunc', 'f32.nearest', 'f32.sqrt'],
    F64: ['f64.abs', 'f64.neg', 'f64.ceil', 'f64.floor', 'f64.trunc', 'f64.nearest', 'f64.sqrt'],
}
BINARY = {
    I32: ['i32.add', 'i32.sub', 'i32.mul', 'i32.and', 'i32.or', 'i32.xor', 'i32.shl', 'i32.shr_s',
          'i32.shr_u', 'i32.rotl', 'i32.rotr'],
    I64: ['i64.add', 'i64.sub', 'i64.mul', 'i64.and', 'i64.or', 'i64.xor', 'i64.shl', 'i64.shr_s',
          'i64.shr_u', 'i64.rotl', 'i64.rotr'],
    F32: ['f32.add', 'f32.sub', 'f32.mul', 'f32.div', 'f32.min', 'f32.max', 'f32.copysign'],
    F64: ['f64.add', 'f64.sub', 'f64.mul', 'f64.div', 'f64.min', 'f64.max', 'f64.copysign'],
}
DIVISION = {I32: ['i32.div_s', 'i32.div_u', 'i32.rem_s', 'i32.rem_u'],
            I64: ['i64.div_s', 'i64.div_u', 'i64.rem_s', 'i64.rem_u']}
COMPARE = {
    I32: ['i32.eq', 'i32.ne', 'i32.lt_s', 'i32.lt_u', 'i32.gt_s', 'i32.gt_u', 'i32.le_s', 'i32.le_u',
          'i32.ge_s', 'i32.ge_u'],
    I64: ['i64.eq', 'i64.ne', 'i64.lt_s', 'i64.lt_u', 'i64.gt_s', 'i64.gt_u', 'i64.le_s', 'i64.le_u',
          'i64.ge_s', 'i64.ge_u'],
    F32: ['f32.eq', 'f32.ne', 'f32.lt', 'f32.gt', 'f32.le', 'f32.ge'],
    F64: ['f64.eq', 'f64.ne', 'f64.lt', 'f64.gt', 'f64.le', 'f64.ge'],
}
# result type: [(instruction, operand type)]
CONVERT = {
    I32: [('i32.wrap_i64', I64), ('i32.reinterpret_f32', F32)],
    I64: [('i64.extend_i32_s', I32), ('i64.extend_i32_u', I32), ('i64.reinterpret_f64', F64)],
    F32: [('f32.convert_i32_s', I32), ('f32.convert_i32_u', I32), ('f32.convert_i64_s', I64),
          ('f32.convert_i64_u', I64), ('f32.demote_f64', F64), ('f32.reinterpret_i32', I32)],
    F64: [('f64.convert_i32_s', I32), ('f64.convert_i32_u', I32), ('f64.convert_i64_s', I64),
          ('f64.convert_i64_u', I64), ('f64.promote_f32', F32), ('f64.reinterpret_i64', I64)],
}
# truncations and the range their operand is clamped to
TRUNCATE = {
    I32: [('i32.trunc_f32_s', F32, -2.0e9, 2.0e9), ('i32.trunc_f32_u', F32, 0.0, 4.0e9),
          ('i32.trunc_f64_s', F64, -2.1e9, 2.1e9), ('i32.trunc_f64_u', F64, 0.0, 4.2e9)],
    I64: [('i64.trunc_f32_s', F32, -9.0e18, 9.0e18), ('i64.trunc_f32_u', F32, 0.0, 1.8e19),
          ('i64.trunc_f64_s', F64, -9.2e18, 9.2e18), ('i64.trunc_f64_u', F64, 0.0, 1.8e19)],
}
LOADS = {
    I32: [('i32.load', 4), ('i32.load8_s', 1), ('i32.load8_u', 1), ('i32.load16_s', 2), ('i32.load16_u', 2)],
    I64: [('i64.load', 8), ('i64.load8_s', 1), ('i64.load8_u', 1), ('i64.load16_s', 2), ('i64.load16_u', 2),
          ('i64.load32_s', 4), ('i64.load32_u', 4)],
    F32: [('f32.load', 4)],
    F64: [('f64.load', 8)],
}
STORES = {
    I32: [('i32.store', 4), ('i32.store8', 1), ('i32.store16', 2)],
    I64: [('i64.store', 8), ('i64.store8', 1), ('i64.store16', 2), ('i64.store32', 4)],
    F32: [('f32.store', 4)],
    F64: [('f64.store', 8)],
}
TRAPS = ['unreachable', 'divide', 'overflow', 'load', 'store', 'convert', 'table', 'signature', 'fill',
         'stack']
# The kinds of trap, as the engines' messages say them.
TRAP_PATTERNS = {
    'unreachable': r'unreachable',
    'divide': r'integer divide by zero|integer division by zero',
    'overflow': r'integer overflow',
    'load': r'out of bounds memory access|memory access out of bounds',
    'store': r'out of bounds memory access|memory access out of bounds',
    'fill': r'out of bounds memory access|memory access out of bounds',
    'convert': r'invalid conversion to integer',
    'table': r'undefined element|out of bounds table|table index out of bounds|uninitialized element',
    'signature': r'indirect call type mismatch|indirect call signature mismatch',
    'stack': r'stack overflow|call stack exhausted|stack exhaustion',
}


def number(rng, t):
    """A constant of type t, often at an edge."""
    if t in (I32, I64):
        bits = 32 if t == I32 else 64
        edges = [0, 1, 2, 3, 7, 31, 32, 63, 64, 255, 256, 65535, 65536, (1 << (bits - 1)) - 1,
                 1 << (bits - 1), (1 << bits) - 1, (1 << bits) - 2]
        value = rng.choice(edges) if rng.random() < 0.4 else rng.getrandbits(rng.choice([4, 8, 16, bits]))
        value %= 1 << bits
        if value >> (bits - 1):
            value -= 1 << bits
        return f'({t}.const {value})'
    edges = ['0', '-0', '1', '-1', '0.5', '-0.5', '1.5', '2.5', '-2.5', 'inf', '-inf', 'nan', '-nan',
             '0x1p-149' if t == F32 else '0x1p-1074', '3.4028234e38' if t == F32 else '1.7976931348623157e308',
             '1e10', '-1e10', '123456.789', '4294967296', '9.3e18']
    if rng.random() < 0.5:
        return f'({t}.const {rng.choice(edges)})'
    return f'({t}.const {rng.uniform(-1e6, 1e6) * rng.choice([1, 1e-6, 1e12])!r})'


class Function:
    def __init__(self, gen, name, params, result):
        self.gen, self.name, self.params, self.result = gen, name, params, result
        self.locals = list(params)
        self.counters = set()   # loop counters, which nothing else may touch
        self.labels = 0

    def local(self, t):
        """The index of a new local of type t."""
        self.locals.append(t)
        return len(self.locals) - 1

    def counter(self):
        i = self.local(I32)
        self.counters.add(i)
        return i

    def some_local(self, t):
        found = [i for i, lt in enumerate(self.locals) if lt == t and i not in self.counters]
        if not found or self.gen.rng.random() < 0.1:
            return self.local(t)
        return self.gen.rng.choice(found)

    def label(self):
        self.labels += 1
        return f'$l{self.labels}'


# Every sixth module ends with a trap, every other one of those with
# `unreachable`, which can only run once in a module that then traps; so a
# batch of 120 has 20 trapping modules and runs `unreachable` 10 times.
TRAP_EVERY = 6


def sweep_ops():
    """Every instruction that computes a value, with its result and operand
    types: module i computes those whose position is i modulo 10, so each
    runs in a tenth of the modules whatever the random trees hold."""
    ops = []
    for t in TYPES:
        ops += [(op, t, [t]) for op in UNARY[t]]
        ops += [(op, t, [t, t]) for op in BINARY[t]]
        ops += [(op, I32, [t, t]) for op in COMPARE[t]]
        ops += [(op, t, [src]) for op, src in CONVERT[t]]
        ops += [(op, t, ['load']) for op, _ in LOADS[t]]
        ops += [(op, None, ['store', t]) for op, _ in STORES[t]]
    ops += [('i32.eqz', I32, [I32]), ('i64.eqz', I32, [I64])]
    for t in (I32, I64):
        ops += [(op, t, ['divide']) for op in DIVISION[t]]
        ops += [(spec, t, ['truncate']) for spec in TRUNCATE[t]]
    return ops


SWEEP = sweep_ops()


class Generator:
    def __init__(self, seed, index):
        self.rng = random.Random(f'{seed}:{index}')
        self.index = index
        self.trap = None
        if index % TRAP_EVERY == TRAP_EVERY - 1:
            self.trap = 'unreachable' if (index // TRAP_EVERY) % 2 == 0 else self.rng.choice(TRAPS[1:])
        self.helpers = []       # (name, params, result)
        self.globals = [self.rng.choice(TYPES) for _ in range(4)]

    # ------------------------------------------------------- expressions

    def expr(self, f, t, depth=0):
        rng = self.rng
        if depth > 4 or rng.random() < 0.15:
            return self.leaf(f, t)
        choice = rng.random()
        d = depth + 1
        if choice < 0.14:
            op = rng.choice(BINARY[t])
            return f'({op} {self.expr(f, t, d)} {self.guard(f, op, 1, t, self.expr(f, t, d))})'
        if choice < 0.22:
            return f'({rng.choice(UNARY[t])} {self.expr(f, t, d)})' if t in UNARY else self.leaf(f, t)
        if choice < 0.30 and t in DIVISION:
            return self.division(f, t, rng.choice(DIVISION[t]), d)
        if choice < 0.38 and t == I32:
            ct = rng.choice(TYPES)
            if rng.random() < 0.2:
                return f'({"i32.eqz" if ct != I64 else "i64.eqz"} {self.expr(f, I32 if ct != I64 else I64, d)})'
            return f'({rng.choice(COMPARE[ct])} {self.expr(f, ct, d)} {self.expr(f, ct, d)})'
        if choice < 0.46:
            op, src = rng.choice(CONVERT[t])
            return f'({op} {self.guard(f, op, 0, src, self.expr(f, src, d))})'
        if choice < 0.52 and t in TRUNCATE:
            return self.truncate(f, rng.choice(TRUNCATE[t]), d)
        if choice < 0.60:
            op, width = rng.choice(LOADS[t])
            return f'({op} offset={rng.choice([0, 1, 4, 8])} {self.address(f, d)})'
        if choice < 0.65:
            return f'(select {self.expr(f, t, d)} {self.expr(f, t, d)} {self.expr(f, I32, d)})'
        if choice < 0.70:
            return f'(block (result {t}) {self.expr(f, t, d)})'
        if choice < 0.75:
            return f'(if (result {t}) {self.expr(f, I32, d)} (then {self.expr(f, t, d)}) (else {self.expr(f, t, d)}))'
        if choice < 0.79:
            label = f.label()
            return (f'(block {label} (result {t}) (drop (br_if {label} {self.expr(f, t, d)} {self.expr(f, I32, d)})) '
                    f'{self.expr(f, t, d)})')
        if choice < 0.82:
            label = f.label()
            return f'(block {label} (result {t}) (br {label} {self.expr(f, t, d)}))'
        if choice < 0.86:
            return f'(local.tee {f.some_local(t)} {self.expr(f, t, d)})'
        if choice < 0.90 and f.name == '$run':
            return self.call(f, t, d)
        if choice < 0.92 and t == I32:
            return rng.choice(['(memory.size)', f'(memory.grow (i32.and {self.expr(f, I32, d)} (i32.const 1)))'])
        if choice < 0.95 and t == I32 and f.name == '$run':
            return f'(call_indirect (type $t1) {self.expr(f, I32, d)} (i32.and {self.expr(f, I32, d)} (i32.const 3)))'
        return self.leaf(f, t)

    def leaf(self, f, t):
        rng = self.rng
        r = rng.random()
        if r < 0.45:
            return number(rng, t)
        if r < 0.85:
            return f'(local.get {f.some_local(t)})'
        same = [i for i, g in enumerate(self.globals) if g == t]
        if same:
            return f'(global.get {rng.choice(same)})'
        return number(rng, t)

    def division(self, f, t, op, d):
        """A division whose divisor is neither 0 nor -1."""
        y = f.local(t)
        return (f'({op} {self.expr(f, t, d)} (select (local.tee {y} {self.expr(f, t, d)}) ({t}.const 7) '
                f'({t}.gt_u ({t}.add (local.get {y}) ({t}.const 1)) ({t}.const 1))))')

    def truncate(self, f, spec, d):
        op, src, low, high = spec
        x = f.local(src)
        clamped = (f'({src}.min ({src}.max (select (local.tee {x} {self.expr(f, src, d)}) ({src}.const 0) '
                   f'({src}.eq (local.get {x}) (local.get {x}))) ({src}.const {low!r})) ({src}.const {high!r}))')
        return f'({op} {clamped})'

    def address(self, f, d):
        return f'(i32.and {self.expr(f, I32, d)} (i32.const 65520))'

    def call(self, f, t, d):
        options = [h for h in self.helpers if h[2] == t]
        if not options:
            return self.leaf(f, t)
        name, params, _ = self.rng.choice(options)
        return f'(call {name} {" ".join(self.expr(f, p, d) for p in params)})'

    # -------------------------------------------------------- statements

    def statement(self, f, depth=0):
        rng = self.rng
        r = rng.random()
        t = rng.choice(TYPES)
        d = depth + 1
        if r < 0.18:
            return f'(local.set {f.some_local(t)} {self.expr(f, t)})'
        if r < 0.26:
            g = rng.randrange(len(self.globals))
            return f'(global.set {g} {self.expr(f, self.globals[g])})'
        if r < 0.38:
            op, width = rng.choice(STORES[t])
            return f'({op} offset={rng.choice([0, 2, 8])} {self.address(f, d)} {self.guard(f, op, 1, t, self.expr(f, t))})'
        if r < 0.44:
            return f'(drop {self.expr(f, t)})'
        if r < 0.48:
            return '(nop)'
        if r < 0.52:
            a, b, n = (self.address(f, d), self.address(f, d), f'(i32.and {self.expr(f, I32)} (i32.const 15))')
            return rng.choice([f'(memory.copy {a} {b} {n})', f'(memory.fill {a} {self.expr(f, I32)} {n})'])
        if r < 0.55 and f.name == '$run':
            return f'(memory.init $d1 {self.address(f, d)} (i32.const {rng.randrange(4)}) (i32.const {rng.randrange(4)}))'
        if r < 0.58 and f.name == '$run':
            return rng.choice([f'(table.init $e1 (i32.const {rng.randrange(3)}) (i32.const {rng.randrange(2)}) (i32.const 1))',
                               f'(table.copy (i32.const {rng.randrange(4)}) (i32.const {rng.randrange(4)}) (i32.const 1))'])
        if r < 0.66 and depth < 2:
            # a loop that runs a few times
            i = f.counter()
            label = f.label()
            body = ' '.join(self.statement(f, d) for _ in range(rng.randint(1, 3)))
            return (f'(local.set {i} (i32.const {rng.randint(1, 4)})) (loop {label} {body} '
                    f'(br_if {label} (local.tee {i} (i32.sub (local.get {i}) (i32.const 1)))))')
        if r < 0.72 and depth < 2:
            a, b, c = f.label(), f.label(), f.label()
            return (f'(block {a} (block {b} (block {c} (br_table {c} {b} {a} {c} '
                    f'(i32.and {self.expr(f, I32)} (i32.const 3)))) {self.statement(f, d)}) '
                    f'{self.statement(f, d)})')
        if r < 0.78 and depth < 2:
            return (f'(if {self.expr(f, I32)} (then {self.statement(f, d)}) '
                    f'(else {self.statement(f, d)}))')
        if r < 0.82 and depth < 2:
            return f'(if {self.expr(f, I32)} (then {self.statement(f, d)}))'
        if r < 0.86 and depth < 2:
            label = f.label()
            return f'(block {label} {self.statement(f, d)} (br_if {label} {self.expr(f, I32)}) {self.statement(f, d)})'
        return f'(drop {self.expr(f, t)})'

    def canon(self, f, t, value):
        """value of float type t, with a NaN replaced by the canonical NaN."""
        x = f.local(t)
        return f'(select ({t}.const nan) (local.tee {x} {value}) ({t}.ne (local.get {x}) (local.get {x})))'

    def guard(self, f, op, k, t, value):
        """Operand k of op: made canonical where NaN bits would leak."""
        leaks = (op in ('i32.reinterpret_f32', 'i64.reinterpret_f64', 'f32.store', 'f64.store')
                 or (op.endswith('.copysign') and k == 1))
        return self.canon(f, t, value) if leaks and t in (F32, F64) else value

    def fold(self, f, t, value):
        """An i64 for a value of type t: the bits, with NaNs made canonical."""
        if t == I32:
            return f'(i64.extend_i32_u {value})'
        if t == I64:
            return value
        canon = self.canon(f, t, value)
        if t == F32:
            return f'(i64.extend_i32_u (i32.reinterpret_f32 {canon}))'
        return f'(i64.reinterpret_f64 {canon})'

    def function_text(self, f, body, export=None):
        params = ' '.join(f'(param {p})' for p in f.params)
        result = f'(result {f.result})' if f.result else ''
        locals_ = ' '.join(f'(local {t})' for t in f.locals[len(f.params):])
        exported = f'(export "{export}")' if export else ''
        return f'  (func {f.name} {exported} {params} {result} {locals_}\n    {body})\n'

    def helper(self, index):
        rng = self.rng
        params = [rng.choice(TYPES) for _ in range(rng.randint(0, 4))]
        result = rng.choice(TYPES)
        f = Function(self, f'$h{index}', params, result)
        statements = [self.statement(f) for _ in range(rng.randint(1, 4))]
        early = ''
        if rng.random() < 0.5:
            early = f'(if {self.expr(f, I32)} (then (return {self.expr(f, result)})))'
        value = self.expr(f, result)
        if rng.random() < 0.5:
            value = f'(return {value})'
        return self.function_text(f, ' '.join(statements) + ' ' + early + ' ' + value), (f.name, params, result)

    def sweep(self, f, acc):
        """The instructions of SWEEP that fall to this module, each folded into acc."""
        out = []
        for k, (op, t, operands) in enumerate(SWEEP):
            if k % 10 != self.index % 10:
                continue
            if operands == ['load']:
                value = f'({op} {self.address(f, 1)})'
            elif operands[:1] == ['store']:
                out.append(f'({op} {self.address(f, 1)} '
                           f'{self.guard(f, op, 1, operands[1], self.expr(f, operands[1], 2))})')
                continue
            elif operands == ['divide']:
                value = self.division(f, t, op, 2)
            elif operands == ['truncate']:
                value = self.truncate(f, op, 2)
            else:
                value = f'({op} {" ".join(self.guard(f, op, k, o, self.expr(f, o, 2)) for k, o in enumerate(operands))})'
            out.append(f'(local.set {acc} (i64.add (i64.mul (local.get {acc}) (i64.const 1000003)) '
                       f'{self.fold(f, t, value)}))')
        return out

    def trap_statement(self, f):
        kind = self.trap
        if kind == 'unreachable':
            return '(unreachable)'
        if kind == 'divide':
            t = self.rng.choice([I32, I64])
            return f'(drop ({self.rng.choice(DIVISION[t])} {self.expr(f, t)} ({t}.const 0)))'
        if kind == 'overflow':
            t = self.rng.choice([I32, I64])
            low = -(1 << 31) if t == I32 else -(1 << 63)
            return f'(drop ({t}.div_s ({t}.const {low}) ({t}.const -1)))'
        if kind == 'load':
            return f'(drop (i64.load offset=65530 (i32.or {self.expr(f, I32)} (i32.const 262144))))'
        if kind == 'store':
            return '(i32.store (i32.const -4) (i32.const 1))'
        if kind == 'fill':
            return '(memory.fill (i32.const 65000) (i32.const 1) (i32.const 1048576))'
        if kind == 'convert':
            op = self.rng.choice([o for o, *_ in TRUNCATE[self.rng.choice([I32, I64])]])
            src = F32 if '_f32' in op else F64
            return f'(drop ({op} ({src}.const {self.rng.choice(["nan", "inf", "-inf", "1e30"])})))'
        if kind == 'table':
            return '(drop (call_indirect (type $t1) (i32.const 1) (i32.const 9)))'
        if kind == 'signature':
            return '(drop (call_indirect (type $t1) (i32.const 1) (i32.const 4)))'
        return '(call $runaway (i32.const 1))'

    def module(self):
        rng = self.rng
        helpers = []
        for i in range(rng.randint(2, 4)):
            text, sig = self.helper(i)
            helpers.append(text)
            self.helpers.append(sig)
        run = Function(self, '$run', [], I64)
        acc = run.local(I64)
        steps = []
        for _ in range(rng.randint(14, 24)):
            if rng.random() < 0.55:
                t = rng.choice(TYPES)
                steps.append(f'(local.set {acc} (i64.add (i64.mul (local.get {acc}) (i64.const 1000003)) '
                             f'{self.fold(run, t, self.expr(run, t))}))')
            else:
                steps.append(self.statement(run))
        steps += self.sweep(run, acc)
        for name, params, t in self.helpers:
            call = f'(call {name} {" ".join(self.expr(run, p, 2) for p in params)})'
            steps.insert(rng.randrange(len(steps) + 1),
                         f'(local.set {acc} (i64.xor (local.get {acc}) {self.fold(run, t, call)}))')
        # memory, globals and locals at the end go into the answer as well
        for g, t in enumerate(self.globals):
            steps.append(f'(local.set {acc} (i64.xor (local.get {acc}) {self.fold(run, t, f"(global.get {g})")}))')
        steps.append(f'(local.set {acc} (i64.add (local.get {acc}) (i64.load (i32.const 64))))')
        steps.append(f'(local.set {acc} (i64.add (local.get {acc}) (i64.extend_i32_u (memory.size))))')
        steps.append('(data.drop $d1) (elem.drop $e1)')
        if self.trap:
            steps.insert(rng.randrange(len(steps) // 2, len(steps)), self.trap_statement(run))
        body = ' '.join(steps) + f' (local.get {acc})'
        globals_ = ''.join(f'  (global (mut {t}) {number(rng, t)})\n' for t in self.globals)
        data = ''.join(f'\\{b:02x}' for b in rng.randbytes(8))
        return ('(module\n'
                '  (type $t1 (func (param i32) (result i32)))\n'
                '  (type $t2 (func (param i64) (result i64)))\n'
                '  (memory 1 3)\n'
                '  (table 6 funcref)\n'
                f'{globals_}'
                f'  (data (i32.const 0) "{data}")\n'
                f'  (data $d1 "{data}")\n'
                '  (elem (i32.const 0) $f0 $f1 $f2 $f3 $g0)\n'
                '  (elem $e1 func $f3 $f2)\n'
                '  (func $f0 (type $t1) (i32.add (local.get 0) (i32.const 1)))\n'
                '  (func $f1 (type $t1) (i32.mul (local.get 0) (i32.const 3)))\n'
                '  (func $f2 (type $t1) (i32.xor (local.get 0) (i32.const -1)))\n'
                '  (func $f3 (type $t1) (i32.rotl (local.get 0) (i32.const 5)))\n'
                '  (func $g0 (type $t2) (local.get 0))\n'
                '  (func $runaway (param i32) (call $runaway (i32.add (local.get 0) (i32.const 1))))\n'
                + ''.join(helpers)
                + self.function_text(run, body, 'run')
                + ')\n')


def generate(seed, index):
    """(text of module `index` of the batch drawn from `seed`, the trap it was
    built to end with or None)."""
    g = Generator(seed, index)
    return g.module(), g.trap
