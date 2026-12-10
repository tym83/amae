#!/usr/bin/env python3
"""The machine between wasm instances: a broker on a Unix socket.

Each host (tests/wasm/common/host.c, --machine=SOCKET --instance=N) keeps
one connection. A frame is u32 length (of what follows), u8 type, u32
argument, payload:

  HELLO    a = the host's instance                      host -> broker
  LETTER   a = receiver (host -> broker), sender (broker -> host); payload
  PRESENCE a = the peer; payload one byte, 1 present, 0 absent
  CONSUMED a = sender (host -> broker), receiver (broker -> host)
  STUCK    a = 1 while one call of amae_step outlasts the absence period
  RESET    a = the peer whose ring was emptied: its letters are gone
  MACHINE  a = request; payload u32 import (2 lineage_read, 3 lineage_write,
           4 slot_stop, 5 slot_start), two u32 arguments, a record's bytes
  ANSWER   a = request; payload the answer: i32 status, then its body
  STOP     the slot's module is stopped                broker -> host
  START    payload u32 generation, the module's path   broker -> host
  EXITED   a = the exit code of the slot's program     host -> broker

Letters to an instance that has not joined yet wait in the broker. When an
instance leaves, its peers hear it is absent and its ring is reset.

The broker also plays the machine's kernel (design 6.5) with the test
kernel's archive and rules (bin/amae-machine, class Lineage): with --image
and --genesis every host joins with --slot, the broker starts generation
k + 1 of the genesis image in slot k when it joins, stops and starts slots
by swapping their modules, and ends once no slot runs, writing what it did
to --log and the lineage to --lineage. Without them every request is
answered -38, there being no lineage.

  broker.py SOCKET [--image NAME=MODULE.wasm]... [--genesis A,B,...]
            [--log FILE] [--lineage FILE] [--answer-delay=MS]
"""
import importlib.machinery
import importlib.util
import os
import selectors
import socket
import struct
import sys
import time
from pathlib import Path

HELLO, LETTER, PRESENCE, CONSUMED, STUCK, RESET, MACHINE, ANSWER, STOP, START, EXITED = range(1, 12)
ROOT = Path(__file__).resolve().parents[2]


def kernel_module():
    """bin/amae-machine, whose Lineage is the test kernel's archive and rules."""
    loader = importlib.machinery.SourceFileLoader('amae_machine', str(ROOT / 'bin/amae-machine'))
    spec = importlib.util.spec_from_loader('amae_machine', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def frame(kind, a, payload=b""):
    return struct.pack("<IBI", 5 + len(payload), kind, a) + payload


class Broker:
    def __init__(self, path, images=None, genesis=None, log=None, lineage=None, delay_ms=0):
        self.kernel = None
        if images and genesis:
            k = kernel_module()
            self.kernel = k
            self.lineage = k.Lineage(images, genesis)
            self.images = images
            self.running = [False] * len(genesis)
            self.started = [False] * len(genesis)
        self.log = open(log, 'w') if log else None
        self.lineage_out = lineage
        self.delay = delay_ms / 1000.0
        self.later = []        # (when, instance, frame): answers held back
        if os.path.exists(path):
            os.unlink(path)
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(path)
        self.server.listen(32)
        self.select = selectors.DefaultSelector()
        self.select.register(self.server, selectors.EVENT_READ)
        self.buffers = {}      # connection -> bytes not yet parsed
        self.instance = {}     # connection -> instance
        self.conn = {}         # instance -> connection
        self.stuck = set()
        self.waiting = {}      # instance -> frames sent before it joined

    def send(self, instance, data):
        c = self.conn.get(instance)
        if c is None:
            self.waiting.setdefault(instance, []).append(data)
            return
        try:
            c.sendall(data)
        except OSError:
            self.leave(c)

    def present(self, instance):
        if self.kernel and (instance >= len(self.running) or not self.running[instance]):
            return False
        return instance in self.conn and instance not in self.stuck

    # ------------------------------------------------- the machine's kernel

    def say(self, line):
        if self.log:
            self.log.write(line + '\n')
            self.log.flush()

    def stop(self, k):
        if not self.running[k]:
            return
        self.running[k] = False
        self.send(k, frame(STOP, 0))
        self.say('slot %d stopped' % k)
        self.waiting.pop(k, None)
        self.later = [x for x in self.later if x[1] != k]
        self.tell_presence(k, 0)
        for other in list(self.conn):
            if other != k:
                self.send(other, frame(RESET, k))

    def start(self, k, g, image):
        self.stop(k)
        self.running[k] = True
        self.started[k] = True
        self.send(k, frame(START, 0, struct.pack('<I', g) + str(self.images[image]).encode()))
        self.say('slot %d started generation %d' % (k, g))
        self.tell_presence(k, 1)

    def serve(self, k, request, payload):
        """The answer to a request of slot k, or None when it has none (it stopped or started itself)."""
        answer = self.kernel.answer
        if len(payload) < 12:
            return answer(self.kernel.EINVAL)
        op, x, y = struct.unpack_from('<III', payload)
        if op == 2:
            return answer(*self.lineage.read(struct.unpack('<i', struct.pack('<I', x))[0]))
        if op == 3:
            status, index = self.lineage.write(payload[12:].decode(errors='replace'))
            return answer(status, struct.pack('<I', index) if status == 0 else b'')
        if op == 4:
            slot = x & 0xff                     # SLOT_RESET asks no more of the test kernel
            if not 0 <= slot < len(self.running):
                return answer(self.kernel.EINVAL)
            self.stop(slot)
            return None if slot == k else answer(0, struct.pack('<I', 1))
        if op == 5:
            status, image = self.lineage.start(x, y)
            if status:
                return answer(status)
            self.start(x, y, image)
            return None if x == k else answer(0, struct.pack('<I', 1))
        return answer(self.kernel.EINVAL)

    def finish(self):
        if self.lineage_out:
            with open(self.lineage_out, 'w') as f:
                for text, _ in self.lineage.records:
                    f.write(text + '\n')
        sys.exit(0)

    def tell_presence(self, instance, here):
        for other in list(self.conn):
            if other != instance:
                self.send(other, frame(PRESENCE, instance, bytes([here])))

    def join(self, c, instance):
        old = self.conn.get(instance)
        if old is not None:
            self.leave(old)
        self.instance[c] = instance
        self.conn[instance] = c
        for other in list(self.conn):
            if other != instance and self.present(other):
                self.send(instance, frame(PRESENCE, other, b"\x01"))
        if self.present(instance):
            self.tell_presence(instance, 1)
        for data in self.waiting.pop(instance, []):
            self.send(instance, data)
        # the machine starts its genesis once every slot's host has joined,
        # slot by slot, so what it did reads the same on every run
        if self.kernel and not any(self.started) and all(k in self.conn for k in range(len(self.running))):
            for k in range(len(self.running)):
                self.start(k, k + 1, self.lineage.generation(k + 1)['image'])

    def leave(self, c):
        if c not in self.buffers:
            return              # already gone: a failed send left it first
        self.select.unregister(c)
        c.close()
        self.buffers.pop(c, None)
        instance = self.instance.pop(c, None)
        if instance is None or self.conn.get(instance) is not c:
            return
        del self.conn[instance]
        self.stuck.discard(instance)
        if self.kernel and instance < len(self.running):
            self.running[instance] = False
            self.started[instance] = True
        self.tell_presence(instance, 0)
        for other in list(self.conn):
            self.send(other, frame(RESET, instance))

    def handle(self, c, kind, a, payload):
        me = self.instance.get(c)
        if kind == HELLO:
            self.join(c, a)
        elif me is None:
            return
        elif kind == LETTER:
            if self.kernel and (a >= len(self.running) or not self.running[a]):
                return              # letters to a stopped slot are for its old start
            self.send(a, frame(LETTER, me, payload))
        elif kind == MACHINE:
            if not self.kernel:
                self.send(me, frame(ANSWER, a, struct.pack('<i', -38)))
                return
            data = self.serve(me, a, payload)
            if data is None:
                return
            if self.delay:
                self.later.append((time.monotonic() + self.delay, me, frame(ANSWER, a, data)))
            else:
                self.send(me, frame(ANSWER, a, data))
        elif kind == EXITED:
            if self.kernel and me < len(self.running) and self.running[me]:
                self.running[me] = False
                self.tell_presence(me, 0)
        elif kind == CONSUMED:
            self.send(a, frame(CONSUMED, me))
        elif kind == STUCK:
            if a and me not in self.stuck:
                self.stuck.add(me)
                self.tell_presence(me, 0)
            elif not a and me in self.stuck:
                self.stuck.discard(me)
                self.tell_presence(me, 1)

    def run(self):
        while True:
            if self.kernel and all(self.started) and not any(self.running):
                self.finish()
            timeout = None
            if self.later:
                timeout = max(0, min(x[0] for x in self.later) - time.monotonic())
            now = time.monotonic()
            due = [x for x in self.later if x[0] <= now]
            self.later = [x for x in self.later if x[0] > now]
            for _, k, data in due:
                if self.kernel and self.running[k]:
                    self.send(k, data)
            for key, _ in self.select.select(timeout):
                if key.fileobj is self.server:
                    c, _ = self.server.accept()
                    self.buffers[c] = b""
                    self.select.register(c, selectors.EVENT_READ)
                    continue
                c = key.fileobj
                try:
                    data = c.recv(65536)
                except OSError:
                    data = b""
                if not data:
                    self.leave(c)
                    continue
                buf = self.buffers[c] + data
                while len(buf) >= 4:
                    (length,) = struct.unpack_from("<I", buf)
                    if len(buf) < 4 + length:
                        break
                    kind, a = struct.unpack_from("<BI", buf, 4)
                    self.handle(c, kind, a, buf[9:4 + length])
                    buf = buf[4 + length:]
                if c in self.buffers:
                    self.buffers[c] = buf


def main(argv):
    usage = "usage: broker.py SOCKET [--image NAME=MODULE]... [--genesis A,B,...] [--log FILE] [--lineage FILE] [--answer-delay=MS]"
    if not argv:
        sys.exit(usage)
    path, images, genesis, log, lineage, delay = argv[0], {}, None, None, None, 0
    i = 1
    while i < len(argv):
        a = argv[i]
        if a in ("--image", "--genesis", "--log", "--lineage") and i + 1 < len(argv):
            value = argv[i + 1]
            if a == "--image":
                if "=" not in value:
                    sys.exit(usage)
                name, module = value.split("=", 1)
                images[name] = module
            elif a == "--genesis":
                genesis = value.split(",")
            elif a == "--log":
                log = value
            else:
                lineage = value
            i += 2
        elif a.startswith("--answer-delay="):
            delay = int(a.split("=", 1)[1])
            i += 1
        else:
            sys.exit(usage)
    if bool(images) != bool(genesis) or (genesis and any(g not in images for g in genesis)):
        sys.exit(usage)
    Broker(path, images, genesis, log, lineage, delay).run()


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        pass
