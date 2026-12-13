#!/usr/bin/env python3
"""Pod-only QEMU test: an Amae standby restarts a silent time kernel."""
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import join


def main():
    root = Path(join.ROOT)
    source = root / 'build/kernel/relief-test.amae'
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text((root / 'kernel/relations.amae').read_text() + '\n' +
                      (root / 'tests/kernel/handoff.amae').read_text())
    subprocess.run(['nice', 'make', '-j4', 'kernel', 'PROG=' + str(source)], check=True)
    if not all(os.path.exists(os.path.join(join.OS, tool)) for tool in join.ENGINES):
        subprocess.run(['sh', os.path.join(join.OS, 'tools/build-wasm-host.sh')], check=True)
    subprocess.run(['nice', 'make', '-j4', '-C', join.OS, *join.TARGETS], check=True)
    launch = subprocess.Popen

    def qemu_no_reboot(args, **kwargs):
        if 'qemu-system-x86_64' in args:
            args = args + ['-no-reboot']
        return launch(args, **kwargs)

    subprocess.Popen = qemu_no_reboot
    try:
        machine = join.Join(str(source.with_suffix('.elf'))).start()
    finally:
        subprocess.Popen = launch
    checks = []
    try:
        assert machine.com[3].wait(r'^HB kernel=relations .*hears=relations,time,graph', 600)[1]
        # Fixture only: make relations the standby, excluding graph's relief.
        with open(machine.ram, 'r+b', buffering=0) as ram:
            ram.seek(join.S('PTABLE_ADDR') + join.S('SO_PTABLE_SUCCESSOR'))
            ram.write(bytes([2]))
        # Graph caches the initial standby until the leader changes. Halt it
        # so only the Amae fixture can perform relief.
        machine.send(2, 'halt\r')
        start = len(machine.com[1].lines())
        machine.send(1, 'halt\r')
        for pattern in (r'^HANDOFF short=-22$', r'^HANDOFF stop=0$', r'^HANDOFF start=2$'):
            line = machine.com[3].wait(pattern, 180)[1]
            checks.append(bool(line))
            print(('PASS ' if line else 'FAIL ') + pattern, flush=True)
        boot = machine.com[1].wait(r'^BOOT kernel=time .*reason=restart-by-successor starter=2', 180, start)[1]
        checks.append(bool(boot))
        print(('PASS' if boot else 'FAIL') + ' time restarted by Amae standby', flush=True)
        heartbeat = machine.com[1].wait(r'^HB kernel=time .*beat=[1-9][0-9]* ', 120, start)[1]
        checks.append(bool(heartbeat))
        print(('PASS' if heartbeat else 'FAIL') + ' restarted time advances its beat', flush=True)
    finally:
        machine.stop()
    print(f'handoff: {sum(checks)} passed, {len(checks) - sum(checks)} failed')
    return 0 if all(checks) else 1


if __name__ == '__main__':
    sys.exit(main())
