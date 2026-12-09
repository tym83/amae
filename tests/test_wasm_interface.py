"""Module checks of the wasm platform (design 6.3a, "Checks of the module").

Every module must pass wasm-validate with every post-MVP feature disabled
except bulk memory and mutable globals, contain none of the sign-extension
(0xC0-0xC4) or saturating-conversion (0xFC 0x00-0x07) opcodes, import exactly
the seven functions of "amae" and export exactly memory, amae_init,
amae_alloc and amae_step with their signatures, and have exactly one mutable
global, the stack pointer. Three mutation fixtures must fail.

The toolchain (tests/wasm/build.sh) may be missing on hosted-only machines;
then the test skips, unless AMAE_REQUIRE_WASM=1, as in the wasm CI job and
in make test-wasm. Golden programs are compiled once the tree has a wasm
platform; they are required once the harness has one.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / 'wasm'))
import programs  # noqa: E402 -- imported after sys.path is extended with the test helpers
import wasmbin  # noqa: E402 -- imported after sys.path is extended with the test helpers

IMPORTS = {
    'letter_send': '(i32,i32,i32,i32)->i32',
    'timer_set': '(i64)->i32',
    'lineage_read': '(i32,i32)->i32',
    'lineage_write': '(i32,i32,i32)->i32',
    'slot_stop': '(i32,i32)->i32',
    'slot_start': '(i32,i32,i32)->i32',
    'console': '(i32,i32,i32)->()',
}
EXPORTS = {
    'memory': 'memory',
    'amae_init': '()->i32',
    'amae_alloc': '(i32)->i32',
    'amae_step': '(i32,i32)->i32',
}


def check_module(path):
    """Every way the module breaks the interface; empty when it conforms."""
    problems = []
    validate = subprocess.run([str(programs.tool('wasm-validate')), *programs.PROFILE, str(path)],
                              capture_output=True, text=True)
    if validate.returncode:
        problems.append('wasm-validate: ' + (validate.stderr or validate.stdout).strip().splitlines()[0])
    try:
        module = wasmbin.Module(Path(path).read_bytes())
    except (wasmbin.Malformed, UnicodeDecodeError) as error:
        return problems + [f'malformed: {error}']
    for function, offset, what in wasmbin.scan_code(module):
        problems.append(f'opcode {what} in function {function} at code offset {offset}')
    imports = {}
    for mod, field, desc, detail in module.imports:
        if mod != 'amae' or desc != 0:
            problems.append(f'import {mod}.{field} of kind {desc} is not a function of amae')
            continue
        if field in imports:
            problems.append(f'duplicate import amae.{field}')
        imports[field] = wasmbin.signature(*module.types[detail])
    if imports != IMPORTS:
        problems.append(f'imports {imports} differ from {IMPORTS}')
    exports = {}
    for name, desc, index in module.exports:
        if name in exports:
            problems.append(f'duplicate export {name}')
        if desc == 2 and index == 0:
            exports[name] = 'memory'
        elif desc == 0:
            exports[name] = wasmbin.signature(*module.function_type(index))
        else:
            exports[name] = f'kind {desc}'
    if exports != EXPORTS:
        problems.append(f'exports {exports} differ from {EXPORTS}')
    if len(module.memories) != 1 or module.imported(2):
        problems.append('the module must define exactly one memory and import none')
    if module.imported(3):
        problems.append('the module imports globals')
    mutable = [i for i, (_, m) in enumerate(module.globals) if m]
    if len(mutable) != 1:
        problems.append(f'{len(mutable)} mutable globals, expected exactly one (the stack pointer)')
    else:
        kind = module.globals[mutable[0]][0]
        name = module.global_names.get(mutable[0])
        if kind != 'i32' or (name is not None and name != '__stack_pointer'):
            problems.append(f'the mutable global is {kind} {name!r}, not the i32 __stack_pointer')
    return problems


def with_extend8(binary):
    """Mutation 1: one function holding i32.extend8_s; target_features kept."""
    return wasmbin.append_function(binary, [0x7f], [0x7f], b'\x20\x00\xc0')


def stripped(binary):
    """Mutation 2: the same instruction, with target_features stripped and
    replaced by a claim of MVP only, so only the code itself can tell."""
    binary = wasmbin.strip_custom(with_extend8(binary), 'target_features')
    return wasmbin.add_custom(binary, 'target_features', wasmbin.target_features(['mutable-globals', 'bulk-memory']))


def with_env_import(binary, directory):
    """Mutation 3: one more import, from env. Round trip through text with
    generated names, so that every index shifts consistently."""
    directory = Path(directory)
    source, wat = directory / 'source.wasm', directory / 'mutated.wat'
    source.write_bytes(binary)
    subprocess.run([str(programs.tool('wasm2wat')), '--generate-names', str(source), '-o', str(wat)],
                   check=True, capture_output=True)
    lines = wat.read_text().splitlines()
    first = next(i for i, line in enumerate(lines) if line.lstrip().startswith('(func '))
    lines.insert(first, '  (import "env" "extra" (func (param i32)))')
    wat.write_text('\n'.join(lines) + '\n')
    out = directory / 'mutated.wasm'
    programs.assemble(wat, out)
    return out.read_bytes()


class WasmInterface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not programs.tools_present():
            if programs.required():
                raise AssertionError(f'wasm toolchain missing under {programs.BUILD}; run tests/wasm/build.sh')
            raise unittest.SkipTest('wasm toolchain not built (tests/wasm/build.sh); AMAE_REQUIRE_WASM=1 enforces it')
        cls.work = tempfile.TemporaryDirectory(prefix='amae-wasm-interface-')
        cls.probe = programs.assemble(programs.WASM_DIR / 'modules/probe.wat', Path(cls.work.name) / 'probe.wasm')
        cls.golden = []
        if programs.platform_required() or programs.platform_present():
            for case in programs.eligible():
                module, _ = programs.golden_module(case)
                if module:
                    cls.golden.append((case.name, module))

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def subjects(self):
        return [('probe.wat', self.probe)] + self.golden

    def test_modules_conform(self):
        for name, path in self.subjects():
            with self.subTest(module=name):
                self.assertEqual(check_module(path), [])
        print(f'wasm interface: {len(self.subjects())} modules conform '
              f'({len(self.golden)} golden programs)', file=sys.stderr)

    def test_golden_programs_compiled(self):
        if not programs.platform_required():
            self.skipTest('the harness has no wasm platform yet')
        self.assertGreaterEqual(len(self.golden), 1)
        self.assertTrue(programs.platform_present(), 'runtime/wasm/ is missing from the tree under test')

    def mutate_all(self, mutate):
        subjects = self.subjects()[:2]     # the probe and, when there is one, a golden module
        for name, path in subjects:
            with self.subTest(module=name), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / 'mutant.wasm'
                out.write_bytes(mutate(Path(path).read_bytes(), tmp))
                yield name, check_module(out)

    def test_mutation_sign_extension(self):
        for name, problems in self.mutate_all(lambda b, _: with_extend8(b)):
            self.assertTrue(any('wasm-validate' in p for p in problems), problems)
            self.assertTrue(any('i32.extend8_s' in p for p in problems), problems)

    def test_mutation_stripped_target_features(self):
        for name, problems in self.mutate_all(lambda b, _: stripped(b)):
            features = [c for c in wasmbin.Module(stripped(Path(self.probe).read_bytes())).custom]
            self.assertEqual(features.count('target_features'), 1)
            self.assertTrue(any('wasm-validate' in p for p in problems), problems)
            self.assertTrue(any('i32.extend8_s' in p for p in problems), problems)

    def test_mutation_env_import(self):
        for name, problems in self.mutate_all(with_env_import):
            self.assertTrue(any('import env.extra' in p for p in problems), problems)

    def test_scan_finds_saturating_conversions(self):
        for sub in range(8):
            with self.subTest(sub=sub):
                body = b'\x43\x00\x00\x00\x00\xfc' + bytes([sub]) + b'\x1a'   # f32.const 0; trunc_sat; drop
                module = wasmbin.Module(wasmbin.append_function(self.probe.read_bytes(), [], [], body))
                self.assertTrue(any('saturating' in what for _, _, what in wasmbin.scan_code(module)))

    def test_scan_ignores_immediates(self):
        # 0xC0 inside an i32.const immediate is not an instruction.
        body = b'\x41\xc0\x00\x1a'
        module = wasmbin.Module(wasmbin.append_function(self.probe.read_bytes(), [], [], body))
        self.assertEqual(wasmbin.scan_code(module), [])

    def test_second_mutable_global_fails(self):
        wat = (programs.WASM_DIR / 'modules/probe.wat').read_text().replace(
            '(global $sp (mut i32) (i32.const 65536))',
            '(global $sp (mut i32) (i32.const 65536))\n  (global $extra (mut i32) (i32.const 0))')
        source = Path(self.work.name) / 'two-globals.wat'
        source.write_text(wat)
        out = programs.assemble(source, Path(self.work.name) / 'two-globals.wasm')
        self.assertTrue(any('2 mutable globals' in p for p in check_module(out)))


if __name__ == '__main__':
    unittest.main()
