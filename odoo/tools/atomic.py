# Part of Odoo. See LICENSE file for full copyright and licensing details.
r"""
Atomic unsigned 64-bit integers in a buffer shared between processes.

::

              ████
            ██░░░░██
            ██▒▒▒▒██
            ████████
        ████        ████
      ██                ██
    ██    ░░░░░░░░░░░░    ██
    ██  ░░████░░░░████░░  ██
    ██  ░░████░░░░████░░  ██
    ██  ░░████░░░░████░░  ██
    ██  ░░████░░░░████░░  ██
      ██    ░░░░░░░░    ██
        ████        ████
          ████████████
      ████  ██▓▓▓▓██  ████
    ██░░░░████    ████░░░░██
    ██▒▒▒▒██  ████  ██▒▒▒▒██
      ██████  ████  ██████
      ██░░░░▒▒████▒▒░░░░██
      ██░░░░▒▒████▒▒░░░░██
      ██▒▒▒▒██    ██▒▒▒▒██
      ▓▓██████    ██████▓▓

The forked workers of the server share the same mmap (see
:mod:`odoo.tools.shared_memory`). Its header is made of integers that several
workers update at the same time, like two players dropping a bomb on the same
tile: without atomic operations, both read the same value and only one write
survives.

:class:`AtomicInt` maps such an integer, at an offset aligned on 8 bytes, and
calls the ``__atomic_*_8`` functions of GCC's ``libatomic`` through ``ctypes``,
with the sequentially consistent memory order. The operations are those of
C11's ``<stdatomic.h>``:

* :meth:`~AtomicInt.load` and :meth:`~AtomicInt.store`;
* :meth:`~AtomicInt.fetch_add`: add a value and return the previous one, e.g.
  a counter;
* :meth:`~AtomicInt.compare_exchange`: set a value only if the current one is
  the expected one, e.g. to reserve a range of a ring buffer, or to let a
  single worker win a race.

When ``libatomic`` is missing, :class:`AtomicInt` is :class:`LockedInt`: the
same operations under a ``multiprocessing.Lock`` (a semaphore), shared by the
processes forked after the creation of the integer only, and slower.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import logging
import multiprocessing
import threading

_logger = logging.getLogger(__name__)

ATOMIC_SEQ_CST = 5              # __ATOMIC_SEQ_CST, the memory order of the atomic operations


def _load_libatomic():
    """ The atomic operations of GCC's libatomic, or ``None``. """
    for name in ('libatomic.so.1', ctypes.util.find_library('atomic')):
        if not name:
            continue
        try:
            lib = ctypes.CDLL(name)
        except OSError:
            continue
        u64, ptr, order = ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int
        lib.__atomic_load_8.argtypes = [ptr, order]
        lib.__atomic_load_8.restype = u64
        lib.__atomic_store_8.argtypes = [ptr, u64, order]
        lib.__atomic_store_8.restype = None
        lib.__atomic_fetch_add_8.argtypes = [ptr, u64, order]
        lib.__atomic_fetch_add_8.restype = u64
        # bool __atomic_compare_exchange_8(u64 *mem, u64 *expected, u64 desired, int success, int failure)
        lib.__atomic_compare_exchange_8.argtypes = [ptr, ctypes.POINTER(u64), u64, order, order]
        lib.__atomic_compare_exchange_8.restype = ctypes.c_bool
        return lib
    return None


_libatomic = _load_libatomic()
if _libatomic is not None:
    # module-level names: "__atomic_*" would be mangled in a class
    _atomic_load = _libatomic.__atomic_load_8
    _atomic_store = _libatomic.__atomic_store_8
    _atomic_fetch_add = _libatomic.__atomic_fetch_add_8
    _atomic_compare_exchange = _libatomic.__atomic_compare_exchange_8


class AtomicInt:
    """ An unsigned 64-bit integer at an aligned offset of a shared buffer,
    read and modified atomically (sequentially consistent) by the processes
    that share it.

    :param buffer: a writable buffer, e.g. a ``mmap.mmap`` shared by the
        processes; it cannot be resized or closed while the integer exists
    :param offset: the position of the integer in ``buffer``, a multiple of 8
    :raise ValueError: if the integer is not aligned on 8 bytes
    """
    __slots__ = ('__address', '__value')

    def __init__(self, buffer, offset: int):
        # keep the ctypes object: it holds an export of the buffer
        self.__value = ctypes.c_uint64.from_buffer(buffer, offset)
        self.__address = ctypes.addressof(self.__value)
        if self.__address % 8:
            msg = "an atomic integer must be aligned on 8 bytes"
            raise ValueError(msg)

    def load(self) -> int:
        """ Return the value. """
        return _atomic_load(self.__address, ATOMIC_SEQ_CST)

    def store(self, value: int) -> None:
        """ Set the value. """
        _atomic_store(self.__address, value, ATOMIC_SEQ_CST)

    def fetch_add(self, value: int) -> int:
        """ Add ``value``, return the previous value. """
        return _atomic_fetch_add(self.__address, value, ATOMIC_SEQ_CST)

    def compare_exchange(self, expected: int, desired: int) -> int:
        """ Set ``desired`` if the value is ``expected``; return the previous
        value, i.e. ``expected`` on success. """
        current = ctypes.c_uint64(expected)
        _atomic_compare_exchange(
            self.__address, ctypes.byref(current), desired, ATOMIC_SEQ_CST, ATOMIC_SEQ_CST)
        return current.value


class LockedInt:
    """ The fallback of :class:`AtomicInt` without libatomic, same API: a
    lock makes the operations atomic between the threads, and between the
    processes forked after the creation of the integer, which inherit the
    lock; not between unrelated processes. """
    __slots__ = ('__lock', '__value')

    def __init__(self, buffer, offset: int):
        self.__value = ctypes.c_uint64.from_buffer(buffer, offset)
        try:
            lock = multiprocessing.get_context('fork').Lock()
        except ValueError:
            # fallback for Windows where fork is not supported
            lock = threading.Lock()
        self.__lock = lock

    def load(self) -> int:
        with self.__lock:
            return self.__value.value

    def store(self, value: int) -> None:
        with self.__lock:
            self.__value.value = value

    def fetch_add(self, value: int) -> int:
        with self.__lock:
            previous = self.__value.value
            self.__value.value = previous + value
            return previous

    def compare_exchange(self, expected: int, desired: int) -> int:
        with self.__lock:
            current = self.__value.value
            if current == expected:
                self.__value.value = desired
            return current


if _libatomic is None:
    _logger.info("libatomic not found: the atomic integers use a lock")
    AtomicInt = LockedInt  # noqa: F811
