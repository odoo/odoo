# Part of Odoo. See LICENSE file for full copyright and licensing details.
r"""
Memory shared by the processes of a prefork server, for the values of
``api.ormcache`` in the caches listed by ``--shared-memory``.

::

          ████                                                ████
        ██░░░░██                                            ██░░░░██
        ██▒▒▒▒██                                            ██▒▒▒▒██
        ████████                                            ████████
    ████        ████                                    ████        ████
  ██                ██                                ██                ██
██    ░░░░░░░░░░░░    ██      ╔══════════════╗      ██    ░░░░░░░░░░░░    ██
██  ░░████░░░░████░░  ██      ║  SHARED MEM  ║      ██  ░░████░░░░████░░  ██
██  ░░████░░░░████░░  ██◄═════╣  [0x00..FF]  ╠═════►██  ░░████░░░░████░░  ██
██  ░░████░░░░████░░  ██      ║  ▓▓▓▓▓▓▓▓▓▓  ║      ██  ░░████░░░░████░░  ██
██  ░░████░░░░████░░  ██      ╚══════════════╝      ██  ░░████░░░░████░░  ██
  ██    ░░░░░░░░    ██                                ██    ░░░░░░░░    ██
    ████        ████                                    ████        ████
      ████████████                                        ████████████
  ████  ██▓▓▓▓██  ████                                ████  ██▓▓▓▓██  ████
██░░░░████    ████░░░░██                            ██░░░░████    ████░░░░██
██▒▒▒▒██  ████  ██▒▒▒▒██                            ██▒▒▒▒██  ████  ██▒▒▒▒██
  ██████  ████  ██████                                ██████  ████  ██████
  ██░░░░▒▒████▒▒░░░░██                                ██░░░░▒▒████▒▒░░░░██
  ██░░░░▒▒████▒▒░░░░██                                ██░░░░▒▒████▒▒░░░░██
  ██▒▒▒▒██    ██▒▒▒▒██                                ██▒▒▒▒██    ██▒▒▒▒██
  ▓▓██████    ██████▓▓                                ▓▓██████    ██████▓▓

One anonymous shared mapping per cache, created before forking the workers;
``--shared-memory=templates:64,stable:8`` gives its size in MB. The hashtable
starts at 5% of the mapping and resizes itself once::

    +-----------+---------+---------+-----------+
    | key hash  | len     | pos     | signature |
    | 32 bytes  | 4 bytes | 8 bytes | 20 bytes  |
    | 32s       | I       | Q       | 20s       |
    +-----------+---------+---------+-----------+

    +--------+-----------------+-----------------------------------------+
    | header | hashtable 5%    | value 1 |                               |
    | header | hashtable 5%    | value 1 | value 2 | value 3 | ...       |
    | header | hashtable (resized)          | value 6 | ue 3 | ...       |
    +--------+-----------------------------------------------------------+
                                            ^ ring start = total size - ring size

- header: ``written``, the absolute write position in the ring (bytes
    written since the creation, from 1, never wraps), the number of slots,
    and ``resized``: 0 before the resizing, then the number of slots of the
    old hashtable while its values are recovered, then the number of slots.
- ring: a value goes at ``ring start + pos % ring size``; a value never
    crosses the end of the ring, the writing goes back to its start and
    overwrites the oldest values.
- slot (64 bytes, one cache line): ``key hash (32) | len (4) | pos (8) |
    signature (20)``; the key hash is the SHA-256 of the ``repr`` of the key,
    the signature a HMAC-SHA-256 (truncated) of that ``repr`` and the pickled
    value, with a secret never written in the shared memory; pos is
    ``written`` at write time.

A slot is alive when ``written - ring size <= pos`` and ``pos + len <=
written``. An insert takes the first candidate slot that has the same key
or is not alive, else the oldest one. A lookup returns the value only if
the key hash matches and the signature checks on a copy of it; else it
tries the next candidate.

LRU: a value read in the oldest half of the ring (``pos < written - ring
size * REFRESH_RATIO``), or from the old hashtable, is written again at the
head of the ring, so the values in use are not overwritten.

The first time an alive slot gets replaced or the ring is full, the
hashtable grows over the start of the ring, sized from the average size of
the alive values. Until the write position passes the size of both
hashtables (``(old slots + new slots) * SLOT_SIZE``, about a turn of the
new ring when the resizing comes early), a lookup that misses in the new
hashtable tries the old one, with the old layout: the values not
overwritten yet (by the new slots or values) are recovered, the others
fail the signature.

The header values are atomic integers: a writer reserves its bytes of the
ring with a compare-and-swap of ``written``, and a single process resizes
the hashtable, by a compare-and-swap of ``resized`` from 0.

No lock: every other race (concurrent or late writes) ends in a signature
mismatch, i.e. a miss. The values are pickled (see :class:`_Pickler`) and
unpickled only once their signature checks.
"""

from __future__ import annotations

import ctypes.util
import hashlib
import hmac
import io
import logging
import marshal
import mmap
import os
import pickle
import struct
from types import CodeType, MappingProxyType

from .misc import frozendict

_logger = logging.getLogger(__name__)

# header: 3 atomic unsigned 64-bit integers
WRITTEN = 0                     # absolute position of the next value in the ring
SLOTS = 8                       # number of hashtable slots
RESIZED = 16                    # 0, then the slots of the old hashtable while it is read, then slots

HASHTABLE_SLOT = struct.Struct('=32sIQ20s')     # key hash, len, pos, signature: 64 bytes, one cache line
SLOT_SIZE = HASHTABLE_SLOT.size
HASH_SIZE = 32
SIGN_SIZE = 20
PROBES = 3                      # number of candidate slots of a key, for the collisions

assert SLOT_SIZE == 64, "slots must be aligned with memory"
HEADER_SIZE = SLOT_SIZE         # the 3 integers, padded to a cache line

SLOTS_PER_VALUE = 2.6           # 3 candidate slots: ~1 % of the alive values lost
MAX_INDEX_RATIO = 0.5           # the hashtable takes at most half of the mapping
MIN_GROWTH = 1.25               # do not resize for a few slots
DEFAULT_HASHTABLE_RATIO = 0.05  # initial size of the hashtable, ratio of the mapping
MAX_VALUE_RATIO = 10            # a value takes at most a tenth of the ring
REFRESH_RATIO = 0.2             # a value read in the oldest half of the ring is written again


# Using libatomic if we can to avoid race conditions when updating the header.
# This is just a performance optimization to avoid conflicting writes.
try:
    _libatomic = ctypes.util.find_library('atomic')
    _libatomic = ctypes.CDLL(_libatomic) if _libatomic else None
except OSError:
    _libatomic = None
if _libatomic is not None:
    ATOMIC_SEQ_CST = 5  # __ATOMIC_SEQ_CST
    u64, ptr, order = ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int
    _atomic_load = _libatomic.__atomic_load_8
    _atomic_load.argtypes, _atomic_load.restype = [ptr, order], u64
    _atomic_store = _libatomic.__atomic_store_8
    _atomic_store.argtypes, _atomic_store.restype = [ptr, u64, order], None
    _atomic_compare_exchange = _libatomic.__atomic_compare_exchange_8
    _atomic_compare_exchange.argtypes = [ptr, ctypes.POINTER(u64), u64, order, order]
    _atomic_compare_exchange.restype = ctypes.c_bool
    del u64, ptr, order

    class AtomicInt:
        """ An unsigned 64-bit integer of the shared buffer, at an offset
        aligned on 8 bytes, read and modified atomically by the processes
        with GCC's libatomic. """
        __slots__ = ('__address', '__value')

        def __init__(self, buffer, offset: int):
            self.__value = ctypes.c_uint64.from_buffer(buffer, offset)  # holds an export of the buffer
            self.__address = ctypes.addressof(self.__value)

        def load(self) -> int:
            return _atomic_load(self.__address, ATOMIC_SEQ_CST)

        def store(self, value: int) -> None:
            _atomic_store(self.__address, value, ATOMIC_SEQ_CST)

        def compare_exchange(self, expected: int, desired: int) -> int:
            """ Set ``desired`` if the value is ``expected``; return the
            previous value, i.e. ``expected`` on success. """
            current = ctypes.c_uint64(expected)
            _atomic_compare_exchange(self.__address, ctypes.byref(current), desired, ATOMIC_SEQ_CST, ATOMIC_SEQ_CST)
            return current.value

else:
    _logger.info("libatomic not found: the shared memory is not safe between processes")

    class AtomicInt:
        """ The fallback without libatomic: not atomic. """
        __slots__ = ('__value',)

        def __init__(self, buffer, offset: int):
            self.__value = ctypes.c_uint64.from_buffer(buffer, offset)

        def load(self) -> int:
            return self.__value.value

        def store(self, value: int) -> None:
            self.__value.value = value

        def compare_exchange(self, expected: int, desired: int) -> int:
            current = self.__value.value
            if current == expected:
                self.__value.value = desired
            return current


class _Pickler(pickle.Pickler):
    """ Pickle ``frozendict`` values (``MappingProxyType``) and code objects
    (with ``marshal``, e.g. the compiled templates), at any depth. """

    def reducer_override(self, obj):
        if type(obj) is MappingProxyType:
            return frozendict, (dict(obj),)
        if type(obj) is CodeType:
            return marshal.loads, (marshal.dumps(obj),)
        return NotImplemented


def serialize(obj) -> bytes:
    buf = io.BytesIO()
    try:
        _Pickler(buf, protocol=pickle.HIGHEST_PROTOCOL).dump(obj)
    except (pickle.PicklingError, AttributeError, TypeError) as e:
        raise TypeError(f"shared memory: the value is not picklable: {e}") from None
    return buf.getvalue()


def deserialize(b: bytes):
    """ Unpickle a value of the shared memory: only after its signature was
    checked, as unpickling may call any function. """
    return pickle.loads(b)


class SharedMemory:

    def __init__(self, size: int):
        if size < 64 * 1024:
            raise ValueError(f"Shared memory size too small: {size}, needs 64k")
        self.size = size  # from --shared-memory config
        self.buffer = mmap.mmap(-1, size)  # anonymous and MAP_SHARED: inherited by the forked processes
        self.written = AtomicInt(self.buffer, WRITTEN)
        self.slots = AtomicInt(self.buffer, SLOTS)
        self.resized = AtomicInt(self.buffer, RESIZED)
        self.written.store(1)
        self.slots.store(int(size * DEFAULT_HASHTABLE_RATIO) // SLOT_SIZE)
        self.resized.store(0)
        # in the memory of the processes only, never in the shared memory
        self.__secret = os.urandom(32)

    def _ring_size(self, slots: int) -> int:
        return self.size - HEADER_SIZE - slots * SLOT_SIZE

    @staticmethod
    def _hash(key) -> tuple[bytes, bytes]:
        """ The hash of the ``repr`` of ``key``, which identifies it in the slots.

        :returns: the ``repr`` of the key, and its 32-byte hash
        """
        rkey = repr(key).encode()
        if b' at 0x' in rkey:
            raise TypeError(f"shared memory: the repr of the key is not stable between processes: {rkey}")
        return rkey, hashlib.sha256(rkey).digest()[:HASH_SIZE]

    @staticmethod
    def _slots(key_hash: bytes, slots: int):
        """ The offsets of the candidate slots of a key. """
        return [
            HEADER_SIZE + SLOT_SIZE * (int.from_bytes(key_hash[4 * i:4 * i + 4]) % slots)
            for i in range(PROBES)
        ]

    @staticmethod
    def _alive(length: int, pos: int, written: int, ring_size: int) -> bool:
        """ Whether the value of a slot is still in the ring (not overwritten). """
        return bool(
            pos and written - ring_size <= pos and pos + length <= written
            and length <= ring_size // MAX_VALUE_RATIO
            and pos % ring_size + length <= ring_size
        )

    def _resize_hashtable(self) -> None:
        """ Called once by _set__(), when it replaces an alive slot or the ring
        is full for the first time. """
        if self.resized.load():
            return  # done by another process

        # average size of the values: from the alive slots, no counter needed
        written = self.written.load()
        slots = self.slots.load()
        ring_size = self._ring_size(slots)
        with memoryview(self.buffer)[HEADER_SIZE:HEADER_SIZE + slots * SLOT_SIZE] as view:
            lens = [length for _hash, length, pos, _sign in HASHTABLE_SLOT.iter_unpack(view)
                    if self._alive(length, pos, written, ring_size)]
        avg = sum(lens) / len(lens) if lens else 0

        # slots = k * values in the ring, the ring being what the slots leave:
        #   slots = k * (total - header - slots * 64) / avg
        space = self.size - HEADER_SIZE
        new_slots = min(
            int(SLOTS_PER_VALUE * space / (avg + SLOTS_PER_VALUE * SLOT_SIZE)),
            int(space * MAX_INDEX_RATIO) // SLOT_SIZE,
        )
        # publish the old hashtable first, then the new one: the slots and the
        # values read with the wrong layout fail the signature (the bytes of
        # the ring now in the hashtable too, no need to zero it); slots does
        # not change while resized is 0
        if self.resized.compare_exchange(0, slots) != 0:
            return  # done by another process meanwhile
        if new_slots < slots * MIN_GROWTH:
            return  # too small a change
        self.slots.store(new_slots)

        _logger.info("shared memory: hashtable %d -> %d slots (avg value %d bytes)", slots, new_slots, avg)

    def get__(self, key):
        """ Return the value of ``key``, or raise ``KeyError``. Raise
        ``TypeError`` if the key can not be shared. """
        key_bytes, key_hash = self._hash(key)
        written = self.written.load()
        slots = self.slots.load()
        found = self._get__(key_bytes, key_hash, written, slots)
        if found is not None:
            data, sign, pos = found
            refresh = pos < written - self._ring_size(slots) * REFRESH_RATIO
        else:
            resized = self.resized.load()
            if resized and resized != slots:
                # the values of the old hashtable, while it is read (see _set__)
                found = self._get__(key_bytes, key_hash, written, resized)
            if found is None:
                raise KeyError(key)
            data, sign, pos = found
            refresh = True  # lost once the old hashtable is not read anymore
        if refresh:
            # LRU: the value is in use, write it again before it gets overwritten
            self._set__(key_hash, data, sign, pos)
        return deserialize(data)

    def _get__(self, key_bytes: bytes, key_hash: bytes, written: int, slots: int) -> tuple[bytes, bytes, int] | None:
        """ Return ``data, sign, pos`` of the value of ``key_hash`` in the
        hashtable of ``slots`` slots, or ``None``. """
        buffer = self.buffer
        ring_size = self._ring_size(slots)
        ring_start = self.size - ring_size

        for slot in self._slots(key_hash, slots):
            slot_hash, length, pos, sign = HASHTABLE_SLOT.unpack_from(buffer, slot)
            if slot_hash != key_hash or not self._alive(length, pos, written, ring_size):
                continue  # other key, old or not a value: do not copy it
            at = ring_start + pos % ring_size
            # copy before checking: the checked bytes are the returned ones
            data = buffer[at:at + length]
            if hmac.compare_digest(self.sign__(key_bytes, data), sign):
                return data, sign, pos
            # being written, overwritten, or not written by set__()
        return None

    def set__(self, key, value) -> None:
        """ Write ``value`` for ``key``; a value larger than a tenth of the
        ring is ignored. Raise ``TypeError`` if the key or the value can not
        be shared. """
        key_bytes, key_hash = self._hash(key)
        data = serialize(value)
        sign = self.sign__(key_bytes, data)
        self._set__(key_hash, data, sign)

    def _set__(self, key_hash: bytes, data: bytes, sign: bytes, stale_pos: int = 0) -> None:
        """ Write ``data`` for ``key_hash``. ``sign`` is its signature, if
        known. A refresh gives ``stale_pos``, the position of the value read:
        the same value at another position is not written again. """
        buffer = self.buffer
        slots = self.slots.load()
        ring_size = self._ring_size(slots)
        length = len(data)
        if length > ring_size // MAX_VALUE_RATIO:
            return

        resized = self.resized.load()
        written = self.written.load()

        candidate = None
        oldest_pos = None
        for slot in self._slots(key_hash, slots):
            slot_hash, slot_length, slot_pos, slot_sign = HASHTABLE_SLOT.unpack_from(buffer, slot)
            if not self._alive(slot_length, slot_pos, written, ring_size):
                # not alive: overwrite it
                candidate, oldest_pos = slot, None
                break
            if slot_hash == key_hash:
                if sign == slot_sign and slot_pos != stale_pos:
                    # same value (e.g. computed or refreshed by several
                    # workers at once): do not write it again
                    return
                # same key, other value: overwrite it
                candidate, oldest_pos = slot, None
                break
            if oldest_pos is None or slot_pos < oldest_pos:
                oldest_pos, candidate = slot_pos, slot

        if not resized and (oldest_pos is not None or written + length > ring_size):
            # once, when an alive slot is replaced or after the first turn: the
            # alive values give their average size
            self._resize_hashtable()
            return self._set__(key_hash, data, sign, stale_pos)

        # reserve the bytes, write the value, then its slot: the slot points to
        # a complete value
        while True:
            if written % ring_size + length > ring_size:
                pos = written - written % ring_size + ring_size  # no room left at the end: next turn
            else:
                pos = written
            current = self.written.compare_exchange(written, pos + length)
            if current == written:
                break
            written = current  # reserved by another process meanwhile
        if resized and resized != slots and pos > (resized + slots) * SLOT_SIZE:
            # far enough from the resizing: stop reading the old hashtable
            self.resized.store(slots)
        at = self.size - ring_size + pos % ring_size
        buffer[at:at + length] = data
        HASHTABLE_SLOT.pack_into(buffer, candidate, key_hash, length, pos, sign)

    def sign__(self, key_bytes: bytes, data: bytes) -> bytes:
        mac = hmac.new(self.__secret, key_bytes, 'sha256')
        mac.update(data)
        return mac.digest()[:SIGN_SIZE]

    def report(self) -> str:
        written = self.written.load()
        slots = self.slots.load()
        ring_size = self._ring_size(slots)
        return f"{slots} slots, ring {min(written - 1, ring_size) >> 20}/{ring_size >> 20} MB"

#####################################################


_shared: dict[str, SharedMemory] = {}


def init_shared_memory(sizes: dict[str, int]) -> None:
    """Initialize shared memory blocs."""
    _shared.update((name, SharedMemory(size)) for name, size in sizes.items() if size > 0)


get_shared_memory = _shared.__getitem__


def shared_memory_size() -> int:
    """ The size of the mappings, mapped in every process: it counts in their
    virtual memory, but it is not their own. """
    return sum(shm.size for shm in _shared.values())
