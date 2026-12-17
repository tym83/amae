#!/usr/bin/env python3
"""Prepare an isolated OS copy for wasm_speed.py (inside the build pod).

python3 tests/kernel/wasm_speed_prepare.py --os INPUT_OS --out build/speed-os --deps DEPS
cd build/speed-os && nice make -j4 m1b-images

INPUT_OS is a copy of selfos-rk, never modified. DEPS contains the OS's pinned
third-party dependencies (wabt-1.0.36, wasm3, wamr, llama.cpp, musl-1.2.5).
The current Amae tree supplies both compilers/runtimes and bonds. Adapt the
legacy protocol platform with the current wasm platform's ordinary hooks;
leave its event and machine-command semantics intact. All adaptations are
confined to the output tree and recorded in benchmark-inputs.json.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
IGNORE = shutil.ignore_patterns('.git', 'build', '__pycache__', '.agents', '.codex', 'deps')


def tree_hash(path):
    with tempfile.TemporaryDirectory() as t:
        env = dict(os.environ, GIT_DIR=t + '/git', GIT_WORK_TREE=str(path))
        for argv in (['git', 'init', '-q'], ['git', 'add', '-A', '-f', '.']):
            subprocess.run(argv, env=env, cwd=path, check=True)
        return subprocess.check_output(['git', 'write-tree'], env=env, cwd=path, text=True).strip()


def blob(path):
    return subprocess.check_output(['git', 'hash-object', path], text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--os', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--deps', type=Path, required=True)
    a = parser.parse_args()
    source, out = a.os.resolve(), a.out.resolve()
    if out.exists():
        parser.error('output must be a new directory; existing measurements are never overwritten')
    shutil.copytree(source, out, ignore=IGNORE)
    deps = out / 'deps'
    deps.mkdir()
    for name in ('wabt-1.0.36', 'wasm3', 'wamr', 'llama.cpp', 'musl-1.2.5'):
        shutil.copytree(a.deps / name, deps / name, symlinks=True)
    compiler = deps / 'amae'
    shutil.copytree(ROOT, compiler, ignore=IGNORE)
    (deps / 'amae-kernel').symlink_to('amae')
    (deps / 'bonds/lib').mkdir(parents=True)
    shutil.copy2(ROOT / 'lib/bonds.amae', deps / 'bonds/lib/bonds.amae')
    tree = tree_hash(compiler)
    bonds = blob(compiler / 'lib/bonds.amae')
    lock = out / 'tools/amae.lock'
    lines = []
    for line in lock.read_text().splitlines():
        fields = line.split()
        if fields and fields[0] in ('compiler', 'kernel-compiler', 'bonds', 'kernel-bonds'):
            fields[3] = 'tree:' + tree if 'compiler' in fields[0] else 'blob:' + bonds
            line = ' '.join(fields)
        lines.append(line)
    lock.write_text('\n'.join(lines) + '\n')
    script = out / 'tools/build-protocol.sh'
    text = script.read_text()
    old = '$R/core/runtime.c $R/lib/mem.c'
    new = '$R/core/runtime.c $R/core/elsewhere.c $R/lib/mem.c'
    if old not in text and new not in text:
        raise RuntimeError('protocol build script changed; review its runtime source list')
    script.write_text(text.replace(old, new))
    wasm = (ROOT / 'runtime/wasm/wasm.c').read_text()
    platform = out / 'protocol/platform.c'
    hooks = (wasm[wasm.index('int pf_letter_send('):wasm.index('/* `ask machine`')]
             + '\n' + wasm[wasm.index('int pf_cpu('):])
    original = platform.read_text()
    # The legacy protocol consumes presence/space through its JSON adapter.
    # Forwarding them to the newer core would activate its independent
    # elsewhere handshake, whose binary letters are not protocol JSON.
    original = original.replace(
        '            end_line();\n            break;\n        case AMAE_EVENT_SPACE:',
        '            end_line();\n            go.kind = AMAE_EVENT_CONTINUE;\n            break;\n        case AMAE_EVENT_SPACE:')
    original = original.replace('            retry_held();\n            break;',
                                '            retry_held();\n            go.kind = AMAE_EVENT_CONTINUE;\n            break;')
    if 'int pf_cpu(' in original:
        if not original.endswith(hooks):
            raise RuntimeError('protocol platform has different hooks; review compatibility adaptation')
    else:
        original += '\n' + hooks
    platform.write_text(original)
    relations = out / 'tools/build-relations.sh'
    relations.write_text(relations.read_text().replace(
        '"$W/tc-core" < kernels/relations/relations.amae',
        '"$W/tc-core" --patience=0 < kernels/relations/relations.amae'))
    metadata = {'amae_tree': tree, 'bonds_blob': bonds, 'os_source': str(source),
                'protocol_source_sha256': hashlib.sha256((source / 'protocol/protocol.amae').read_bytes()).hexdigest(),
                'adaptations': ['current bonds', 'core/elsewhere.c', 'current wasm platform hooks', 'consume legacy presence/space in the JSON adapter', 'unlimited compiler patience for the larger kernel source']}
    (out / 'benchmark-inputs.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print(json.dumps(metadata, indent=2))


if __name__ == '__main__':
    main()
