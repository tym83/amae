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

Letters to an instance that has not joined yet wait in the broker. When an
instance leaves, its peers hear it is absent and its ring is reset.

  broker.py SOCKET            serve until killed
"""
import os
import selectors
import socket
import struct
import sys

HELLO, LETTER, PRESENCE, CONSUMED, STUCK, RESET = 1, 2, 3, 4, 5, 6


def frame(kind, a, payload=b""):
    return struct.pack("<IBI", 5 + len(payload), kind, a) + payload


class Broker:
    def __init__(self, path):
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
        return instance in self.conn and instance not in self.stuck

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
        self.tell_presence(instance, 1)
        for data in self.waiting.pop(instance, []):
            self.send(instance, data)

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
            self.send(a, frame(LETTER, me, payload))
        elif kind == CONSUMED:
            self.send(a, frame(CONSUMED, me))
        elif kind == STUCK:
            if a and me not in self.stuck:
                self.stuck.add(me)
                self.tell_presence(me, 0)
            elif not a and me in self.stuck:
                self.stuck.discard(me)
                self.tell_presence(me, 1)

    def serve(self):
        while True:
            for key, _ in self.select.select():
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


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: broker.py SOCKET")
    try:
        Broker(sys.argv[1]).serve()
    except KeyboardInterrupt:
        pass
