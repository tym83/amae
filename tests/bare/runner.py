"""Boot a Multiboot image and require an unambiguous COM4 exit record."""
import argparse
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile


def boot(image, args=(), timeout=30, stream=False, world=None):
    """world: bytes for COM1's receive line, which the program hears with
    `hear world`; the runner ends them with 0x04, the end of the world."""
    with tempfile.TemporaryDirectory(prefix='amae-qemu-') as tmp:
        paths = [Path(tmp) / f'com{i}' for i in range(1, 5)]
        command = ['qemu-system-x86_64', '-accel', 'tcg', '-m', '256M',
                   '-kernel', str(image), '-append', shlex.join(args),
                   '-display', 'none', '-monitor', 'none', '-no-reboot',
                   '-device', 'isa-debug-exit,iobase=0xf4,iosize=0x04']
        for index, path in enumerate(paths):
            if index == 0 and world is not None and not stream:
                said = Path(tmp) / 'world'
                said.write_bytes(world + b'\x04')
                command.extend(['-chardev', f'file,id=world,path={path},input-path={said}', '-serial', 'chardev:world'])
                continue
            destination = 'file:' + str(path)
            if stream and index < 2:
                destination = 'file:/dev/stdout' if index == 0 else 'file:/dev/stderr'
            elif stream and index == 2:
                destination = 'null'
            command.extend(['-serial', destination])
        try:
            result = subprocess.run(command, capture_output=not stream, timeout=timeout)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f'QEMU exceeded {timeout}s; no completed exit record') from error
        data = [p.read_bytes() if p.exists() else b'' for p in paths]
        record = re.fullmatch(rb'exit ([0-9]{1,3})\n', data[3])
        if record is None or int(record[1]) > 255:
            raise RuntimeError(f'QEMU exited {result.returncode} without a valid COM4 exit record: '
                               f'{data[3]!r}; {(result.stderr or b"").decode(errors="replace")}')
        if result.returncode != 1:
            raise RuntimeError(f'QEMU exit device did not complete: status {result.returncode}')
        return data[0], data[1], int(record[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('args', nargs=argparse.REMAINDER)
    options = parser.parse_args()
    try:
        out, err, code = boot(options.image, options.args, stream=True)
    except RuntimeError as error:
        print(f'amae: {error}', file=sys.stderr)
        return 1
    sys.stdout.buffer.write(out)
    sys.stderr.buffer.write(err)
    return code


if __name__ == '__main__':
    sys.exit(main())
