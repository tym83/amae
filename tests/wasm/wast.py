"""Run official .wast test files in a reference host.

wast2json (pinned WABT) turns each file into modules and commands. Every
module instance runs in one host process (--script), which receives the
invocations aimed at it in order and answers each with its results or its
trap. Binary modules that the suite declares invalid or malformed must be
rejected by wasm-validate, the load gate of the hosts and kernels. Commands
that need what the kernel contract excludes (imports from other modules,
text-format malformed modules) are counted as skipped and reported.
"""
import json
from pathlib import Path
import re
import subprocess

import wasmbin

TRAP_WORDS = {
    'out of bounds memory access': r'out of bounds memory access|memory access out of bounds',
    'out of bounds table access': r'out of bounds table access|table index out of bounds|out of bounds table|undefined element',
    'undefined element': r'undefined element|out of bounds table|table index out of bounds',
    'uninitialized element': r'uninitiali[sz]ed element|undefined element|null|uninitialized',
    'indirect call type mismatch': r'indirect call (type|signature) mismatch',
    'integer divide by zero': r'integer divide by zero|integer division by zero',
    'integer overflow': r'integer overflow',
    'invalid conversion to integer': r'invalid conversion to integer',
    'unreachable': r'unreachable',
}
EXHAUSTION = r'stack overflow|call stack exhausted|stack exhaustion'


def bits(value):
    return '%s:%x' % ({'i32': 'i', 'i64': 'I', 'f32': 'f', 'f64': 'F'}[value['type']], int(value['value']))


def matches(expected, actual):
    """expected: a wast2json value; actual: 'i:hex' from the host."""
    kind, _, hexbits = actual.partition(':')
    want = {'i32': 'i', 'i64': 'I', 'f32': 'f', 'f64': 'F'}.get(expected['type'])
    if kind != want:
        return False
    got = int(hexbits, 16)
    value = expected['value']
    if value in ('nan:canonical', 'nan:arithmetic'):
        quiet, mask = (0x7fc00000, 0x7fffffff) if want == 'f' else (0x7ff8000000000000, 0x7fffffffffffffff)
        if value == 'nan:canonical':
            return got & mask == quiet
        return got & quiet == quiet
    return got == int(value)


def run(host, wast, work, wast2json, validate):
    """(passed, skipped, failures) for one .wast file in one host."""
    work = Path(work)
    out = work / (Path(wast).stem + '.json')
    subprocess.run([str(wast2json), str(wast), '-o', str(out)], check=True, capture_output=True)
    commands = json.loads(out.read_text())['commands']
    instances, names = [], {}
    current = None
    passed = skipped = 0
    failures = []
    for command in commands:
        kind = command['type']
        if kind == 'module':
            binary = (work / command['filename']).read_bytes()
            skip = 'imports from another module' if wasmbin.Module(binary).imports else None
            current = {'file': work / command['filename'], 'commands': [], 'skip': skip, 'line': command['line']}
            instances.append(current)
            if 'name' in command:
                names[command['name']] = current
        elif kind == 'register':
            continue
        elif kind in ('action', 'assert_return', 'assert_trap', 'assert_exhaustion'):
            action = command['action']
            target = names[action['module']] if 'module' in action else current
            if action['type'] != 'invoke' or target is None:
                skipped += 1
                continue
            target['commands'].append(command)
        elif kind in ('assert_invalid', 'assert_malformed'):
            if command.get('module_type') != 'binary':
                skipped += 1
                continue
            result = subprocess.run([str(validate), str(work / command['filename'])], capture_output=True)
            if result.returncode:
                passed += 1
            else:
                failures.append(f'line {command["line"]}: {kind} accepted by wasm-validate')
        else:
            skipped += 1
    for instance in instances:
        if instance['skip']:
            skipped += 1 + len(instance['commands'])
            continue
        script = ''.join('invoke %s %s\n' % (c['action']['field'].encode('unicode_escape').decode(),
                                              ' '.join(bits(a) for a in c['action']['args']))
                         for c in instance['commands'])
        try:
            result = subprocess.run([str(host), '--script', str(instance['file'])], input=script,
                                    capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            failures.append(f'line {instance["line"]}: the host timed out')
            continue
        lines = result.stdout.splitlines()
        if not lines or lines[0] != 'loaded':
            failures.append(f'line {instance["line"]}: module not loaded: {result.stdout.strip()} {result.stderr.strip()}')
            continue
        answers = lines[1:]
        if len(answers) != len(instance['commands']):
            failures.append(f'line {instance["line"]}: {len(answers)} answers to {len(instance["commands"])} '
                            f'commands, exit {result.returncode}: {result.stderr[-300:]}')
            continue
        passed += 1
        for command, answer in zip(instance['commands'], answers):
            ok = False
            if command['type'] in ('action', 'assert_return'):
                words = answer.split()
                expected = command.get('expected', [])
                ok = words[:1] == ['ok'] and len(words) - 1 == len(expected) and \
                    all(matches(e, a) for e, a in zip(expected, words[1:]))
                if command['type'] == 'action':
                    ok = words[:1] == ['ok']
            elif command['type'] == 'assert_trap':
                text = command['text'].rstrip(' 0123456789')    # 'uninitialized element 2'
                pattern = TRAP_WORDS.get(text, re.escape(text))
                ok = answer.startswith('trap ') and re.search(pattern, answer, re.I) is not None
            elif command['type'] == 'assert_exhaustion':
                ok = answer.startswith('trap ') and re.search(EXHAUSTION, answer, re.I) is not None
            if ok:
                passed += 1
            else:
                failures.append(f'line {command["line"]}: {command["type"]} {command["action"]["field"]}: '
                                f'got {answer!r}, expected {command.get("text", command.get("expected"))}')
    return passed, skipped, failures
