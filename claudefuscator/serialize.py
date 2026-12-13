"""Serialize a Proto tree into an encrypted byte blob for the VM.

Layout (all integers unsigned LEB128 unless noted; a/b/c operands are zig-zag
signed LEB128 because jump offsets go negative):

    proto := numparams:u  vararg:u(0|1)  maxstack:u
             nconsts:u   const*       (tag byte + payload)
             ncode:u     instr*       (op:1byte  a:s  b:s  c:s)
             nupvals:u   upval*        (kind:1byte  index:u)
             nprotos:u   proto*

    const tag: 0 nil | 1 false | 2 true | 3 number(8-byte little double)
               4 string(len:u + bytes)

The op byte is the *shuffled* opcode id for this build. The whole byte stream
is then XORed with a xorshift32 keystream seeded from the build key, so two
builds of the same script share no bytes. The emitter renders the result with
\\xHH escapes.
"""

import struct

from .opcodes import NUM_OPCODES


def make_opperm(rng):
    perm = list(range(NUM_OPCODES))
    rng.shuffle(perm)
    return perm  # perm[canonical_id] = shuffled_id


class Writer:
    def __init__(self):
        self.buf = bytearray()

    def byte(self, n):
        self.buf.append(n & 0xFF)

    def u(self, n):
        if n < 0:
            raise ValueError("u() negative")
        while True:
            b = n & 0x7F
            n >>= 7
            if n:
                self.buf.append(b | 0x80)
            else:
                self.buf.append(b)
                return

    def s(self, n):
        self.u(_zigzag(n))

    def raw(self, b):
        self.buf.extend(b)

    def string(self, sval):
        data = sval.encode("utf-8", "surrogateescape")
        self.u(len(data))
        self.buf.extend(data)

    def number(self, x):
        self.buf.extend(struct.pack("<d", x))


def _zigzag(n):
    return (n << 1) if n >= 0 else ((-n) << 1) - 1


def _write_s(w, n):
    w.u(_zigzag(n))


def _serialize_proto(w, proto, opperm):
    w.u(proto.numparams)
    w.u(1 if proto.is_vararg else 0)
    w.u(proto.maxstack)
    w.u(len(proto.consts))
    for c in proto.consts:
        if c is None:
            w.byte(0)
        elif c is False:
            w.byte(1)
        elif c is True:
            w.byte(2)
        elif isinstance(c, (int, float)):
            w.byte(3)
            w.number(float(c))
        elif isinstance(c, str):
            w.byte(4)
            w.string(c)
        else:
            raise TypeError("bad const %r" % (c,))
    w.u(len(proto.code))
    for op, a, b, c in proto.code:
        w.byte(opperm[op])
        _write_s(w, a)
        _write_s(w, b)
        _write_s(w, c)
    w.u(len(proto.upvals))
    for kind, idx in proto.upvals:
        w.byte(0 if kind == "local" else 1)
        w.u(idx)
    w.u(len(proto.protos))
    for child in proto.protos:
        _serialize_proto(w, child, opperm)


def xorshift32_stream(seed):
    state = seed & 0xFFFFFFFF
    if state == 0:
        state = 0x1D872B41
    while True:
        x = state
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        state = x & 0xFFFFFFFF
        yield state & 0xFF


def serialize(proto, key, opperm):
    w = Writer()
    _serialize_proto(w, proto, opperm)
    plain = bytes(w.buf)
    ks = xorshift32_stream(key)
    enc = bytes(b ^ next(ks) for b in plain)
    return enc
