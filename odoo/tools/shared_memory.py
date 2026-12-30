# Part of Odoo. See LICENSE file for full copyright and licensing details.
r"""
Memory shared by the processes of a prefork server: a cache of values by
key, in an anonymous shared mapping.

A :class:`SharedMemory` is a mapping of a given size, created before forking
the workers. The hashtable takes 5% of it, then grows with the number of
values (see :meth:`SharedMemory._grow__`)::

    footer:
    +---------+---------+---------+---------+---------+-----------+
    | written | slots   | used    | cycled  | cycled  | (free)    |
    |         |         |         | last    | before  |           |
    | 8 bytes | 8 bytes | 8 bytes | 8 bytes | 8 bytes | 24 bytes  |
    | Q       | Q       | Q       | d       | d       | 24x       |
    +---------+---------+---------+---------+---------+-----------+

    hashtable:
    +-----------+---------+---------+
    | key hash  | len     | pos     |
    | 20 bytes  | 4 bytes | 8 bytes |
    | 20s       | I       | Q       |
    +-----------+---------+---------+

    +--------------------------------------------+-----------+--------+
    | value 1 |                                  | hashtable | footer |
    | value 1 | value 2 | value 3 | ...          | hashtable | footer |
    | value 6 | value 7 | ue 3 | value 4 | ...   | hashtable | footer |
    +--------------------------------------------+-----------+--------+

- footer (64 bytes, its own cache line, 3 integers): ``written``, the
    absolute write position in the ring (from 1, never wraps), the
    number of slots, which gives the ring size, and ``used``, the number of
    slots an insert took while not alive (see the growth below), and the
    times (``time.time()``) of the last two starts of a new turn of the ring,
    for the statistics: their difference is the time a value stays in the
    ring.
- ring: a value goes at ``pos % ring size``; a value never
    crosses the end of the ring, the writing goes back to its start and
    overwrites the oldest values.
- slot (32 bytes, two per cache line): ``key hash (20) | len (4) | pos (8)``;
    the key hash is the 20-byte BLAKE2b digest of the serialized key (its
    ``repr``), and gives the 3 candidate slots of the key; pos is
    ``written`` at write time; len includes the tail.
- value: the length of the serialized key (4 bytes), the serialized key,
    the kind of the value (1 byte) and the serialized value (see
    :func:`serialize`), then its tail: ``pos`` plus the secret (8 bytes).
    The key checks the start of the value (compared as bytes, before
    deserializing), the tail its end.

The mapping is anonymous: only the server and its forked workers map it.
The code evaluated by ``safe_eval`` (server actions, QWeb) can neither read
it nor call ``get__`` / ``set__`` (names with ``__``): it may only choose the
content of some values written by the callers (e.g. a view arch, a
translation).

The secret is random, drawn before forking the workers, and kept in the
memory of the processes, never in the shared memory. It makes the tail
unpredictable from the content of the values: when a slot and the ring are
out of sync (a race, an overwritten value), bytes chosen by a user at the
end of another value cannot pass for the tail of a value. It is not a
signature: whoever reads the mapping deduces it from any tail (tail - pos),
but that needs to run code in a worker, where the secret is in memory
anyway (and where the marshalled code objects get executed).

A slot is alive when ``written - ring size <= pos`` and ``pos + len <=
written``. An insert takes the first candidate slot that has the same key
or is not alive, else the oldest one: with too small a hashtable, alive
values get lost (see the alive values in :meth:`SharedMemory.report`).
A lookup copies the value if the key hash matches, checks that ``written``
did not pass it during the copy, its tail, its key and its kind, then
deserializes it: the checked bytes are the ones written for the key. Else it
tries the next candidate.

Growth: with more than ``MAX_LOAD`` of the slots used, the hashtable
doubles, up to ``MAX_HASHTABLE_RATIO`` of the mapping (5%, 10%, 20%, 40%),
as long as the end of the ring it takes was not written yet: then, the ring
holds as many values as it ever does. Until then, no value got overwritten
in the ring, and ``used`` is the number of values: an insert that takes an
alive slot (same key, or the oldest value lost) does not count. The old
hashtable is copied over the end of the ring, and is both halves of the new
one: the slot ``i`` of a key is the slot ``i`` or ``i + slots``. The copy
that no probe of the key reaches counts as free: in the first turn of the
ring (``pos < ring size``, the only values that may have been copied), an
insert takes a slot that no probe of its key reaches, and
:meth:`SharedMemory.alive_values` does not count it. Otherwise the load
would not halve (and ``used`` would undercount it). Every value stays at
``pos``, in either layout. The layout is read from the footer at each
operation: a lookup racing a growth reads a dead slot or other bytes, i.e. a
miss.

LRU: a value read in the oldest part of the ring (``pos < written - ring
size * (1 - REFRESH_RATIO)``) is written again at the head of the ring, so the
values in use are not overwritten. The refresh is skipped when another writer
holds the lock: the value is returned, and the next read tries again.

The footer values are integers of the mapping (``ctypes``), read with plain
reads (an aligned 8-byte read is not torn).

The writes are serialized by a ``fcntl.lockf`` lock of a temporary file
opened before forking the workers, and a thread lock in the process (a
``lockf`` lock belongs to a process, not to a thread). The kernel releases
it when its process dies, e.g. a worker killed while it writes; a
``multiprocessing.Lock`` (a semaphore) would stay acquired, and block every
writer. A write waits for the other writers, without timeout: it holds the
lock for a copy of at most a tenth of the ring. Two writers never write the
same bytes, nor the same slot.

No lock for the lookups: a value written or overwritten during its copy
fails its checks (``written`` passed it, another tail, key or kind), i.e. a
miss. A lookup never waits for the lock, not even to refresh a value (see LRU).

The ``bytes`` values are kept as they are (``BYTES`` kind), the other
values are marshalled (``MARSHAL``), else pickled (``PICKLE``), e.g. a
``frozendict`` or an ``OrderedSet``. Unpickling may only load the classes of
``PICKLE_GLOBALS``: no other function nor class can be called by unpickling
a value, and a value that needs another one is not shared.
"""

from __future__ import annotations

import ctypes
import hashlib
import io
import logging
import marshal
import mmap
import os
import pickle
import struct
import tempfile
import threading
import time
import typing
from types import MappingProxyType

from .misc import human_size

if typing.TYPE_CHECKING:
    from collections.abc import Buffer

try:
    import fcntl
except ImportError:  # Windows: no fork, a single process
    fcntl = None

_logger = logging.getLogger(__name__)

# footer: 3 unsigned 64-bit integers and 2 doubles, in their own cache line, at the end
FOOTER_SIZE = 64
WRITTEN = 0                     # absolute position of the next value in the ring
SLOTS = 8                       # number of hashtable slots
USED = 16                       # number of slots taken while not alive
CYCLED = 24                     # the times of the last two turns of the ring: last, before (two doubles)

HASHTABLE_SLOT = struct.Struct('=20sIQ')  # key hash, len, pos: 32 bytes, two per cache line
HASH_SIZE = 20                  # the bytes of the digest of the key in its slot
SLOT_SIZE = HASHTABLE_SLOT.size
PROBES = struct.Struct('>3I')    # the 3 probes of a key, from its key hash
KEY_LENGTH = struct.Struct('<I')  # the length of the serialized key, at the start of a value
TAIL = struct.Struct('<Q')      # the pos of the value plus the secret, after it
TAIL_SIZE = TAIL.size
SECRET_SIZE = 32
MASK = (1 << 64) - 1

assert SLOT_SIZE == 32, "slots must be aligned with memory"

HASHTABLE_RATIO = 0.05          # the part of the mapping taken by the hashtable at first
MAX_HASHTABLE_RATIO = 0.40      # the hashtable doubles up to that part of the mapping
MAX_LOAD = 0.25                 # the hashtable grows when more of its slots are used
MAX_VALUE_RATIO = 10            # a value takes at most a tenth of the ring
REFRESH_RATIO = 0.2             # a value read in the oldest 20% of the ring is written again

# the kind of a value, the byte before it
BYTES = ord('B')                # bytes, as they are
MARSHAL = ord('M')              # marshalled
PICKLE = ord('P')               # pickled
KINDS = frozenset({BYTES, MARSHAL, PICKLE})
# the only globals that unpickling a value may load: the classes that marshal
# does not support (the builtin containers and numbers are pickle opcodes)
PICKLE_GLOBALS = frozenset({
    ('odoo.tools.misc', 'frozendict'),
    ('odoo.tools.misc', 'OrderedSet'),
    ('odoo.tools.translate', 'StoredTranslations'),
    ('collections', 'defaultdict'),
    ('builtins', 'set'),
    ('builtins', 'frozenset'),
    ('builtins', 'int'),
    ('builtins', 'float'),
    ('builtins', 'complex'),
    ('builtins', 'range'),
    ('builtins', 'slice'),
    ('builtins', 'bytearray'),
    ('builtins', 'dict'),
    ('builtins', 'list'),
    ('decimal', 'Decimal'),
    ('datetime', 'date'),
    ('datetime', 'datetime'),
    ('markupsafe', 'Markup'),
})


class _Pickler(pickle.Pickler):
    """ Pickle the ``frozendict`` values (``MappingProxyType``), at any depth. """

    def reducer_override(self, obj):
        if type(obj) is MappingProxyType:
            from .misc import frozendict  # noqa: PLC0415
            return frozendict, (dict(obj),)
        return NotImplemented


class _Unpickler(pickle.Unpickler):
    """ Unpickle a value that loads the classes of ``PICKLE_GLOBALS`` only. """

    def find_class(self, module, name):
        if (module, name) not in PICKLE_GLOBALS:
            raise pickle.UnpicklingError(f"shared memory: {module}.{name} cannot be unpickled")
        return super().find_class(module, name)


def serialize(obj) -> tuple[int, bytes]:
    """ Return the kind and the bytes of the value: ``BYTES`` and the value
    itself, else ``MARSHAL`` and the marshalled value, else ``PICKLE`` and
    the pickled value. Raise ``TypeError`` if the value can be neither
    marshalled nor pickled, or if unpickling it needs a global out of
    ``PICKLE_GLOBALS`` (checked here, once per write). """
    if type(obj) in (bytes, bytearray, memoryview):
        return BYTES, bytes(obj)
    try:
        return MARSHAL, marshal.dumps(obj)
    except ValueError:
        pass
    try:
        buffer = io.BytesIO()
        _Pickler(buffer, protocol=pickle.HIGHEST_PROTOCOL).dump(obj)
        data = buffer.getvalue()
        deserialize(PICKLE, data)  # only the allowed globals
        return PICKLE, data
    except Exception as e:  # noqa: BLE001
        cause = e
    raise TypeError(f"shared memory: the value cannot be serialized: {cause}")


def deserialize(kind: int, data: Buffer):
    """ Return the value of the bytes-like ``data`` of the given kind (see
    :func:`serialize`). """
    if kind == BYTES:
        return bytes(data)
    if kind == MARSHAL:
        return marshal.loads(data)
    if kind == PICKLE:
        return _Unpickler(io.BytesIO(data)).load()
    raise ValueError("shared memory: not a value")


def _alive(length: int, pos: int, written: int, ring_size: int) -> bool:
    """ Whether the value of a slot is still in the ring (not overwritten). """
    return (
        pos
        and written - ring_size <= pos
        and pos + length <= written
        and TAIL_SIZE < length <= ring_size // MAX_VALUE_RATIO
        and pos % ring_size + length <= ring_size
    )


class SharedMemory:

    def __init__(self, size: int):
        if size < 64 * 1024:
            raise ValueError(f"Shared memory size too small: {size}, needs 64k")
        if size % 64:
            # the footer in its own cache line, the slots aligned
            raise ValueError(f"Shared memory size not a multiple of 64: {size}")
        self.size = size  # the size of the mapping
        self.buffer = mmap.mmap(-1, size)  # anonymous and MAP_SHARED: inherited by the forked processes
        footer = size - FOOTER_SIZE
        self.written = ctypes.c_uint64.from_buffer(self.buffer, footer + WRITTEN)
        self.slots = ctypes.c_uint64.from_buffer(self.buffer, footer + SLOTS)
        self.used = ctypes.c_uint64.from_buffer(self.buffer, footer + USED)
        self.cycled = (ctypes.c_double * 2).from_buffer(self.buffer, footer + CYCLED)
        self.written.value = 1
        self.slots.value = int(size * HASHTABLE_RATIO) // SLOT_SIZE
        self._set_layout__(self.slots.value)
        # in the memory of the processes only, inherited by the forked
        # workers, never in the shared memory
        secret = os.urandom(SECRET_SIZE)
        self.__tail_secret = TAIL.unpack_from(secret)[0]
        # the lock of the writes: a lockf lock is held by a process, the
        # thread lock excludes the other threads of the process
        self._lock_file = tempfile.TemporaryFile() if fcntl else None  # noqa: SIM115
        self._thread_lock = threading.Lock()

    def _hash(self, key) -> tuple[bytes, bytes]:
        """ The start of the values of ``key``: the length of the serialized
        key (its ``repr``) and the serialized key, and the hash of the key,
        which identifies it in the slots.

        :returns: the start of the values, and the 20-byte BLAKE2b digest of
            the serialized key
        :raises TypeError: if the ``repr`` of the key is not the same in the
            other processes (an address)
        """
        key_bytes = repr(key).encode()
        if b' at 0x' in key_bytes:
            raise TypeError(f"shared memory: the repr of the key is not stable between processes: {key_bytes}")
        digest = hashlib.blake2b(key_bytes, digest_size=HASH_SIZE).digest()
        return KEY_LENGTH.pack(len(key_bytes)) + key_bytes, digest

    # the 3 probes of a key, from its key hash
    _probes = staticmethod(PROBES.unpack_from)

    def _set_layout__(self, slots: int) -> tuple[int, int]:
        """ Set and return ``_layout`` for ``slots``: the number of slots and
        the ring size (the offset of the hashtable). It is checked against the
        footer at each operation: the hashtable may grow (see
        :meth:`_grow__`). """
        self._layout = layout = (slots, self.size - FOOTER_SIZE - slots * SLOT_SIZE)
        return layout

    def get__(self, key):
        """ Return the value of ``key``, or raise ``KeyError``. Raise
        ``TypeError`` if the key can not be shared. """
        buffer = self.buffer
        unpack_from = HASHTABLE_SLOT.unpack_from
        key_bytes, key_hash = self._hash(key)
        key_length = len(key_bytes)
        slots, ring_size = self._layout
        if slots != self.slots.value:  # the hashtable grew, see _grow__
            slots, ring_size = self._set_layout__(self.slots.value)

        written = self.written.value
        for probe in self._probes(key_hash):
            # see _alive()
            slot_hash, length, pos = unpack_from(buffer, ring_size + SLOT_SIZE * (probe % slots))
            if (slot_hash != key_hash or not _alive(length, pos, written, ring_size)):
                continue  # other key, old or not a value: do not copy it
            at = pos % ring_size
            # copy before checking: the checked bytes are the returned ones
            entry = buffer[at:at + length]
            if pos < self.written.value - ring_size:
                continue  # overwritten during the copy
            if TAIL.unpack_from(entry, -TAIL_SIZE)[0] != (pos + self.__tail_secret) & MASK:
                continue  # its end overwritten, or not written at pos
            if not entry.startswith(key_bytes):
                continue  # another key with the same slot
            kind = entry[key_length]
            if kind not in KINDS:
                continue  # not a value
            # its tail and its key are the ones written: it deserializes
            try:
                value = deserialize(kind, memoryview(entry)[key_length + 1:-TAIL_SIZE])
            except Exception:  # noqa: BLE001
                # not the bytes written (e.g. a race on a weakly ordered CPU): a miss
                _logger.warning("shared memory: cannot deserialize the value of %r", key, exc_info=True)
                continue
            if pos < written - ring_size * (1 - REFRESH_RATIO):
                # LRU: the value is in use, write it again before it gets overwritten
                self._set__(key_hash, (memoryview(entry)[:-TAIL_SIZE],), pos, blocking=False)
            return value
        raise KeyError(key)

    def set__(self, key, value) -> None:
        """ Write ``value`` for ``key``; a value larger than a tenth of the
        ring is ignored. Raise ``TypeError`` if the key or the value can not
        be shared. """
        key_bytes, key_hash = self._hash(key)
        kind, data = serialize(value)
        # the parts of the value, written one after the other: no copy
        self._set__(key_hash, (key_bytes, bytes((kind,)), data))

    def _set__(self, key_hash: bytes, parts: tuple[Buffer, ...], stale_pos: int = 0, blocking: bool = True) -> None:
        """ Write the bytes-like ``parts`` for the key of ``key_hash``, one
        after the other, under the lock. A refresh gives ``stale_pos``, the
        position of the value read: the same value at another position is
        not written again. Without ``blocking`` (a refresh), nothing is
        written if another writer holds the lock. """
        if not self._thread_lock.acquire(blocking):
            return
        try:
            if self._lock_file is None:
                self._write__(key_hash, parts, stale_pos)
                return
            try:
                fcntl.lockf(self._lock_file, fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (BlockingIOError, PermissionError):  # EAGAIN or EACCES: held by another process
                return
            try:
                self._write__(key_hash, parts, stale_pos)
            finally:
                fcntl.lockf(self._lock_file, fcntl.LOCK_UN)
        finally:
            self._thread_lock.release()

    def _write__(self, key_hash: bytes, parts: tuple[Buffer, ...], stale_pos: int) -> None:
        """ Write ``parts`` for the key of ``key_hash``, under the lock. """
        buffer = self.buffer
        slots, ring_size = self._layout
        if slots != self.slots.value:  # the hashtable grew, see _grow__
            slots, ring_size = self._set_layout__(self.slots.value)
        written = self.written.value

        size = sum(map(len, parts))
        length = size + TAIL_SIZE
        if length > ring_size // MAX_VALUE_RATIO:
            return
        if self._grow__(written, slots, ring_size):
            slots, ring_size = self._layout

        candidate = None
        oldest_pos = None
        for probe in self._probes(key_hash):
            index = probe % slots
            slot = ring_size + SLOT_SIZE * index
            slot_hash, slot_length, slot_pos = HASHTABLE_SLOT.unpack_from(buffer, slot)
            if not _alive(slot_length, slot_pos, written, ring_size) or (
                # in the first turn of the ring, a copy made by _grow__ that no
                # probe of its key reaches: free
                slot_pos < ring_size
                and all(p % slots != index for p in self._probes(slot_hash))
            ):
                candidate = slot  # not alive: overwrite it
                self.used.value += 1
                break
            if slot_hash == key_hash:
                if slot_pos != stale_pos and slot_length == length:
                    at = slot_pos % ring_size
                    for part in parts:
                        if buffer[at:at + len(part)] != part:
                            break
                        at += len(part)
                    else:
                        # same value (e.g. computed or refreshed by several
                        # workers at once): do not write it again
                        return
                candidate = slot  # same key, other value: overwrite it
                break
            if oldest_pos is None or slot_pos < oldest_pos:
                oldest_pos, candidate = slot_pos, slot  # else the oldest alive value is lost

        # reserve the bytes, write the value, then its slot: the slot points to
        # a complete value
        at = written % ring_size
        if at + length > ring_size:
            pos, at = written - at + ring_size, 0  # no room left at the end: next turn
        else:
            pos = written
        if pos // ring_size != (written - 1) // ring_size:
            # a new turn of the ring (under the lock)
            cycled = self.cycled
            cycled[1] = cycled[0]
            cycled[0] = time.time()
        self.written.value = pos + length
        for part in parts:
            buffer[at:at + len(part)] = part
            at += len(part)
        TAIL.pack_into(buffer, at, (pos + self.__tail_secret) & MASK)
        HASHTABLE_SLOT.pack_into(buffer, candidate, key_hash, length, pos)

    def _grow__(self, written: int, slots: int, ring_size: int) -> bool:
        """ Before an insert, under the lock: while the values fit in the
        ring without the end the hashtable would take, double the hashtable if
        more than ``MAX_LOAD`` of its slots are used, up to
        ``MAX_HASHTABLE_RATIO`` of the mapping, and return whether it grew.

        The hashtable grows over the end of the ring, where no value was
        written yet: the old one is copied there, and is both halves of the
        new one, where the slot ``i`` of a key is the slot ``i`` or ``i +
        slots``; the copy that no probe of its key reaches is freed by the
        next insert that probes it (see :meth:`_write__`). The values stay at
        ``pos``. """
        if self.used.value <= MAX_LOAD * slots:
            return False
        new_slots = 2 * slots
        new_ring_size = ring_size - slots * SLOT_SIZE
        if written >= new_ring_size or new_slots * SLOT_SIZE > self.size * MAX_HASHTABLE_RATIO:
            return False  # the end of the ring is written, or no step left: no longer grows
        self.buffer.move(new_ring_size, ring_size, slots * SLOT_SIZE)
        self.slots.value = new_slots
        self._set_layout__(new_slots)
        _logger.info("shared memory: the hashtable grows from %d to %d slots", slots, new_slots)
        return True

    def alive_values(self) -> int:
        """ The number of values still in the ring, by their slots: above
        ~25% of the slots, the 3 candidate slots of a new value are often all
        taken, and alive values get lost (the hashtable is too small). Reads
        the whole hashtable, for the statistics only. """
        slots, ring_size = self._layout
        if slots != self.slots.value:  # the hashtable grew, see _grow__
            slots, ring_size = self._set_layout__(self.slots.value)
        written = self.written.value
        with memoryview(self.buffer) as buffer, buffer[ring_size:self.size - FOOTER_SIZE] as table:
            return sum(
                1
                for index, (key_hash, length, pos) in enumerate(HASHTABLE_SLOT.iter_unpack(table))
                if pos and _alive(length, pos, written, ring_size) and (
                    # in the first turn of the ring, not a copy made by _grow__
                    # that no probe of its key reaches
                    pos >= ring_size
                    or any(p % slots == index for p in self._probes(key_hash))
                )
            )

    def report(self) -> str:
        slots, ring_size = self._set_layout__(self.slots.value)
        alive = self.alive_values()
        used = min(self.written.value - 1, ring_size)
        report = (
            f"{alive} alive values in {slots} slots ({alive / slots:.1%}), "
            f"ring {human_size(used) or '0 bytes'}/{human_size(ring_size)}"
        )
        last, before = self.cycled
        if used == ring_size and last:
            report += f", cycled {time.time() - last:.1f}s ago"
            if before:
                report += f", cycle time {last - before:.1f}s"
        return report


#####################################################


_shared: dict[str, SharedMemory] = {}


if hasattr(os, 'register_at_fork'):
    def _after_fork_in_child():
        """ A fresh thread lock in the forked process: a thread of the parent
        may have held it while forking, and that thread does not exist in the
        child, which would wait forever. (The ``lockf`` lock is not inherited.) """
        for shm in _shared.values():
            shm._thread_lock = threading.Lock()

    os.register_at_fork(after_in_child=_after_fork_in_child)


def init_shared_memory(sizes: dict[str, int]) -> None:
    """ Initialize the shared memory blocks: ``{cache name: size in bytes}``. """
    _shared.update(
        (name, SharedMemory(size))
        for name, size in sizes.items()
        if size > 0
    )


get_shared_memory = _shared.__getitem__


def reset_shared_memory() -> None:
    """ Replace the shared memory blocs with empty ones. For the tests: they
    set the signaling sequences back after each test, the values shared during
    a test would be used with the same sequences by the next ones. """
    for name, shm in _shared.items():
        _shared[name] = SharedMemory(shm.size)


def shared_memory_size() -> int:
    """ The size of the mappings, mapped in every process: it counts in their
    virtual memory, but it is not their own. """
    return sum(shm.size for shm in _shared.values())
