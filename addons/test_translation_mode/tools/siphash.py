"""SipHash-2-4, a hash with a key of our choosing, which Python lacks (``hash()`` uses a random key).

Written after the reference implementation. Don't edit it: ``test_weblate_checksum`` checks it against Weblate.
"""
import struct

MASK_64 = 0xFFFFFFFFFFFFFFFF


def siphash24(key: bytes, data: bytes) -> int:
    """Return the SipHash-2-4 of ``data`` with the 16-byte ``key``."""
    assert len(key) == 16, "SipHash key must be 16 bytes"
    k0, k1 = struct.unpack('<QQ', key)
    v0 = k0 ^ 0x736F6D6570736575
    v1 = k1 ^ 0x646F72616E646F6D
    v2 = k0 ^ 0x6C7967656E657261
    v3 = k1 ^ 0x7465646279746573

    length = len(data)
    end = length - length % 8
    for i in range(0, end, 8):
        (m,) = struct.unpack_from('<Q', data, i)
        v3 ^= m
        v0, v1, v2, v3 = _sip_round(v0, v1, v2, v3)
        v0, v1, v2, v3 = _sip_round(v0, v1, v2, v3)
        v0 ^= m

    tail = data[end:] + b'\0' * (7 - length % 8) + bytes([length & 0xFF])
    (m,) = struct.unpack('<Q', tail)
    v3 ^= m
    v0, v1, v2, v3 = _sip_round(v0, v1, v2, v3)
    v0, v1, v2, v3 = _sip_round(v0, v1, v2, v3)
    v0 ^= m

    v2 ^= 0xFF
    for _ in range(4):
        v0, v1, v2, v3 = _sip_round(v0, v1, v2, v3)
    return v0 ^ v1 ^ v2 ^ v3


def _sip_round(v0: int, v1: int, v2: int, v3: int) -> tuple[int, int, int, int]:
    v0 = (v0 + v1) & MASK_64
    v1 = _rotl(v1, 13) ^ v0
    v0 = _rotl(v0, 32)
    v2 = (v2 + v3) & MASK_64
    v3 = _rotl(v3, 16) ^ v2
    v0 = (v0 + v3) & MASK_64
    v3 = _rotl(v3, 21) ^ v0
    v2 = (v2 + v1) & MASK_64
    v1 = _rotl(v1, 17) ^ v2
    v2 = _rotl(v2, 32)
    return v0, v1, v2, v3


def _rotl(x: int, b: int) -> int:
    return ((x << b) | (x >> (64 - b))) & MASK_64
