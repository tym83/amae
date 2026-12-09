"""Reading and rewriting WebAssembly 1.0 binaries, standard library only.

Used by tests/test_wasm_interface.py (the module checks of design 6.3a) and
tests/wasm/test_wasm.py. The instruction decoder knows MVP, bulk memory and
the opcodes of the proposals the checks must recognise in order to reject.
"""
MAGIC = b'\0asm\1\0\0\0'
VALTYPES = {0x7f: 'i32', 0x7e: 'i64', 0x7d: 'f32', 0x7c: 'f64', 0x7b: 'v128', 0x70: 'funcref', 0x6f: 'externref'}


class Malformed(Exception):
    pass


class Reader:
    def __init__(self, data, pos=0, end=None):
        self.data, self.pos = data, pos
        self.end = len(data) if end is None else end

    def take(self, n):
        if self.pos + n > self.end:
            raise Malformed('truncated')
        result = self.data[self.pos:self.pos + n]
        self.pos += n
        return result

    def byte(self):
        return self.take(1)[0]

    def u32(self):
        result = shift = 0
        while True:
            b = self.byte()
            result |= (b & 0x7f) << shift
            shift += 7
            if b < 0x80:
                return result
            if shift > 35:
                raise Malformed('LEB128 too long')

    def sleb(self, bits):
        result = shift = 0
        while True:
            b = self.byte()
            result |= (b & 0x7f) << shift
            shift += 7
            if b < 0x80:
                if b & 0x40:
                    result -= 1 << shift
                return result
            if shift > bits + 7:
                raise Malformed('signed LEB128 too long')

    def name(self):
        return self.take(self.u32()).decode('utf-8')

    def done(self):
        return self.pos >= self.end


def uleb(value):
    out = bytearray()
    while True:
        b = value & 0x7f
        value >>= 7
        out.append(b | (0x80 if value else 0))
        if not value:
            return bytes(out)


def sections(binary):
    """[(id, payload bytes, offset of payload)] in file order."""
    if binary[:8] != MAGIC:
        raise Malformed('not a WebAssembly 1.0 binary')
    r = Reader(binary, 8)
    result = []
    while not r.done():
        kind = r.byte()
        size = r.u32()
        start = r.pos
        result.append((kind, r.take(size), start))
    return result


def assemble(parts):
    return MAGIC + b''.join(bytes([k]) + uleb(len(p)) + p for k, p in parts)


def custom_name(payload):
    return Reader(payload).name()


def valtype(b):
    if b not in VALTYPES:
        raise Malformed(f'unknown value type 0x{b:02x}')
    return VALTYPES[b]


class Module:
    def __init__(self, binary):
        self.binary = binary
        self.parts = [(k, p) for k, p, _ in sections(binary)]
        self.types, self.imports, self.functions, self.exports = [], [], [], []
        self.globals, self.memories, self.tables, self.code = [], [], [], []
        self.custom = []
        self.global_names = {}
        for kind, payload in self.parts:
            r = Reader(payload)
            if kind == 0:
                name = r.name()
                self.custom.append(name)
                if name == 'name':
                    self._names(r)
            elif kind == 1:
                for _ in range(r.u32()):
                    if r.byte() != 0x60:
                        raise Malformed('unexpected type form')
                    params = tuple(valtype(r.byte()) for _ in range(r.u32()))
                    results = tuple(valtype(r.byte()) for _ in range(r.u32()))
                    self.types.append((params, results))
            elif kind == 2:
                for _ in range(r.u32()):
                    module, field, desc = r.name(), r.name(), r.byte()
                    if desc == 0:
                        detail = r.u32()
                    elif desc == 1:
                        detail = (r.byte(), self._limits(r))
                    elif desc == 2:
                        detail = self._limits(r)
                    elif desc == 3:
                        detail = (valtype(r.byte()), r.byte())
                    else:
                        raise Malformed('unknown import kind')
                    self.imports.append((module, field, desc, detail))
            elif kind == 3:
                self.functions = [r.u32() for _ in range(r.u32())]
            elif kind == 4:
                self.tables = [(r.byte(), self._limits(r)) for _ in range(r.u32())]
            elif kind == 5:
                self.memories = [self._limits(r) for _ in range(r.u32())]
            elif kind == 6:
                for _ in range(r.u32()):
                    t, mutable = valtype(r.byte()), r.byte()
                    self._const(r)
                    self.globals.append((t, mutable))
            elif kind == 7:
                self.exports = [(r.name(), r.byte(), r.u32()) for _ in range(r.u32())]
            elif kind == 10:
                for _ in range(r.u32()):
                    size = r.u32()
                    self.code.append((r.pos, payload[r.pos:r.pos + size]))
                    r.take(size)

    @staticmethod
    def _limits(r):
        flags = r.byte()
        if flags not in (0, 1):
            raise Malformed(f'unexpected limits flags {flags}')
        minimum = r.u32()
        return (minimum, r.u32() if flags else None)

    @staticmethod
    def _const(r):
        while True:
            op = r.byte()
            if op == 0x0b:
                return
            if op == 0x41:
                r.sleb(32)
            elif op == 0x42:
                r.sleb(64)
            elif op == 0x43:
                r.take(4)
            elif op == 0x44:
                r.take(8)
            elif op in (0x23, 0xd2):
                r.u32()
            elif op == 0xd0:
                r.byte()
            else:
                raise Malformed(f'unexpected constant opcode 0x{op:02x}')

    def _names(self, r):
        while not r.done():
            sub, size = r.byte(), r.u32()
            body = Reader(r.data, r.pos, r.pos + size)
            r.take(size)
            if sub == 7:
                for _ in range(body.u32()):
                    index = body.u32()
                    self.global_names[index] = body.name()

    def imported(self, desc):
        return [i for i in self.imports if i[2] == desc]

    def function_type(self, index):
        functions = self.imported(0)
        if index < len(functions):
            return self.types[functions[index][3]]
        return self.types[self.functions[index - len(functions)]]


def signature(params, results):
    return '(' + ','.join(params) + ')->' + (','.join(results) or '()')


def blocktype(r):
    b = r.data[r.pos]
    if b == 0x40 or b in VALTYPES:
        r.pos += 1
    else:
        r.sleb(33)


def memarg(r):
    r.u32()
    r.u32()


# Immediate decoders for the one-byte opcodes; None marks "no immediate".
SIMPLE = {}
for _op in list(range(0x00, 0x02)) + [0x05, 0x0b, 0x0f, 0x1a, 0x1b] + list(range(0x45, 0xc5)) + [0xd1]:
    SIMPLE[_op] = None
for _op in (0x02, 0x03, 0x04):
    SIMPLE[_op] = blocktype
for _op in (0x0c, 0x0d, 0x10, 0x12, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0xd2):
    SIMPLE[_op] = lambda r: r.u32()
for _op in range(0x28, 0x3f):
    SIMPLE[_op] = memarg
SIMPLE[0x0e] = lambda r: [r.u32() for _ in range(r.u32() + 1)]
SIMPLE[0x11] = lambda r: (r.u32(), r.u32())
SIMPLE[0x13] = lambda r: (r.u32(), r.u32())
SIMPLE[0x1c] = lambda r: [r.byte() for _ in range(r.u32())]
SIMPLE[0x3f] = lambda r: r.byte()
SIMPLE[0x40] = lambda r: r.byte()
SIMPLE[0x41] = lambda r: r.sleb(32)
SIMPLE[0x42] = lambda r: r.sleb(64)
SIMPLE[0x43] = lambda r: r.take(4)
SIMPLE[0x44] = lambda r: r.take(8)
SIMPLE[0xd0] = lambda r: r.byte()
PREFIXED = {
    8: lambda r: (r.u32(), r.byte()), 9: lambda r: r.u32(), 10: lambda r: (r.byte(), r.byte()),
    11: lambda r: r.byte(), 12: lambda r: (r.u32(), r.u32()), 13: lambda r: r.u32(),
    14: lambda r: (r.u32(), r.u32()), 15: lambda r: r.u32(), 16: lambda r: r.u32(), 17: lambda r: r.u32(),
}
for _sub in range(0, 8):
    PREFIXED[_sub] = None

# Allowed: MVP plus bulk memory (memory.init/copy/fill, data.drop, and the
# bulk table operations table.init, elem.drop, table.copy).
FORBIDDEN_SINGLE = {0x12: 'return_call', 0x13: 'return_call_indirect', 0x1c: 'select with types',
                    0x25: 'table.get', 0x26: 'table.set', 0xd0: 'ref.null', 0xd1: 'ref.is_null',
                    0xd2: 'ref.func'}
for _op, _name in zip(range(0xc0, 0xc5), ('i32.extend8_s', 'i32.extend16_s', 'i64.extend8_s',
                                           'i64.extend16_s', 'i64.extend32_s')):
    FORBIDDEN_SINGLE[_op] = _name
FORBIDDEN_PREFIXED = {s: 'saturating truncation 0xFC 0x%02X' % s for s in range(0, 8)}
FORBIDDEN_PREFIXED.update({15: 'table.grow', 16: 'table.size', 17: 'table.fill'})


def scan_code(module):
    """Every forbidden or unknown opcode in the code section: [(function, offset, what)]."""
    findings = []
    base = len(module.imported(0))
    for index, (offset, body) in enumerate(module.code):
        r = Reader(body)
        try:
            for _ in range(r.u32()):
                r.u32()
                r.byte()
            while not r.done():
                at = r.pos
                op = r.byte()
                if op in (0xfc, 0xfd, 0xfe, 0xfb):
                    sub = r.u32()
                    if op != 0xfc or sub not in PREFIXED:
                        findings.append((base + index, offset + at, f'opcode 0x{op:02X} 0x{sub:02X}'))
                        break
                    if sub in FORBIDDEN_PREFIXED:
                        findings.append((base + index, offset + at, FORBIDDEN_PREFIXED[sub]))
                    decode = PREFIXED[sub]
                    if decode is None:
                        continue
                    decode(r)
                    continue
                if op not in SIMPLE:
                    findings.append((base + index, offset + at, f'unknown opcode 0x{op:02X}'))
                    break
                if op in FORBIDDEN_SINGLE:
                    findings.append((base + index, offset + at, FORBIDDEN_SINGLE[op]))
                decode = SIMPLE[op]
                if decode is not None:
                    decode(r)
        except Malformed as error:
            findings.append((base + index, offset + r.pos, f'malformed body: {error}'))
    return findings


def append_function(binary, params, results, body):
    """Add one function (not exported) at the end; no index shifts."""
    parts = [(k, p) for k, p, _ in sections(binary)]
    kinds = [k for k, _ in parts]
    module = Module(binary)
    type_index = len(module.types)
    encoded = b'\x60' + uleb(len(params)) + bytes(params) + uleb(len(results)) + bytes(results)
    code = b'\x00' + body + b'\x0b'
    out = []
    for k, p in parts:
        r = Reader(p)
        if k == 1:
            n = r.u32()
            p = uleb(n + 1) + p[r.pos:] + encoded
        elif k == 3:
            n = r.u32()
            p = uleb(n + 1) + p[r.pos:] + uleb(type_index)
        elif k == 10:
            n = r.u32()
            p = uleb(n + 1) + p[r.pos:] + uleb(len(code)) + code
        out.append((k, p))
    if 1 not in kinds or 3 not in kinds or 10 not in kinds:
        raise Malformed('module lacks a type, function or code section')
    return assemble(out)


def strip_custom(binary, name):
    return assemble([(k, p) for k, p, _ in sections(binary) if not (k == 0 and custom_name(p) == name)])


def add_custom(binary, name, payload):
    encoded = uleb(len(name.encode())) + name.encode() + payload
    return assemble([(k, p) for k, p, _ in sections(binary)] + [(0, encoded)])


def target_features(names):
    """A target_features section claiming exactly these features."""
    return uleb(len(names)) + b''.join(b'+' + uleb(len(n)) + n.encode() for n in names)

