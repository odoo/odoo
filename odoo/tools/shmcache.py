# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""
Cache shared by all the processes of the server, stored in shared memory
(``/dev/shm``) with LMDB, in a single file for all the cached methods. Keys
and values are any :mod:`marshal`-able value; values are decoded directly
from the memory map (``buffers=True``).

There is no invalidation: keys must fully determine their value. A key is
``(scope, generation, ...)``: a new generation of a scope (e.g. a database,
after signaling) makes its older generations stale. LMDB keys are ordered:
the 4-byte hash of the scope, then the generation (big-endian), then the hash
of the whole key. When a value is stored, a few entries of the older
generations of its scope are deleted. When the entries take half of the map, 5% of them
are evicted: a contiguous range starting at a random position, which is a
random sample of the entries of a scope.

The cache is a file in ``/dev/shm`` (tmpfs): it survives the server processes
and is only freed when deleted, or at reboot. Run the server as a systemd
service with ``TemporaryFileSystem=/dev/shm:mode=1777`` to free it when the
service stops (see ``debian/odoo.service``), or set ``ODOO_SHARED_CACHE_DIR``.
"""
import hashlib
import logging
import marshal
import os
import struct
import sys

import lmdb

_logger = logging.getLogger(__name__)

MAP_SIZE = 1024 * 1024 * 1024  # the maximum size of the file


class SharedCache:
    def __init__(self, map_size: int):
        self.directory = os.environ.get('ODOO_SHARED_CACHE_DIR') or f'/dev/shm/odoo-shmcache-{os.getuid()}'
        self.path = os.path.join(self.directory, 'cache')
        self.map_size = map_size
        self._env = None
        self._tags = {}

    @property
    def env(self) -> lmdb.Environment:
        if self._env is None:
            os.makedirs(self.directory, mode=0o700, exist_ok=True)
            self._env = lmdb.open(self.path, subdir=False, map_size=self.map_size, max_readers=1024, sync=False, metasync=False)
            self._env.reader_check()  # free the reader slots of dead processes, e.g. recycled workers
        return self._env

    def close(self) -> None:
        if self._env is not None:
            self._env.close()
            self._env = None

    def make_key(self, key) -> bytes:
        scope, generation = key[:2]
        if (tag := self._tags.get(scope)) is None:
            tag = self._tags[scope] = hashlib.blake2b(marshal.dumps(scope), digest_size=4).digest()
        return tag + struct.pack('>Q', generation) + hashlib.blake2b(marshal.dumps((sys.hexversion, key)), digest_size=16).digest()

    def get(self, key, default=None):
        with self.env.begin(buffers=True) as txn:
            value = txn.get(self.make_key(key))
            return default if value is None else marshal.loads(value)

    def set(self, key, value) -> None:
        try:
            data = marshal.dumps(value)
        except ValueError:
            return  # not marshallable: not cached
        key = self.make_key(key)
        try:
            with self.env.begin(write=True) as txn:
                self._delete_older_generations(txn, key)
                stat = txn.stat()
                # evict at half the map: LMDB needs free space, as its free
                # pages get fragmented (a value needs contiguous pages), and a
                # full map cannot even delete entries
                if (stat['branch_pages'] + stat['leaf_pages'] + stat['overflow_pages']) * stat['psize'] + len(data) > self.map_size // 2:
                    self.env.reader_check()  # free the slots of dead readers, so that their pages can be reused
                    self._evict(txn, max(1, stat['entries'] // 20))
                txn.put(key, data)
        except lmdb.MapFullError:
            try:
                self.clear()
            except lmdb.MapFullError:
                _logger.warning("shared cache %s is full and cannot be cleared", self.path)

    def clear(self) -> None:
        with self.env.begin(write=True) as txn:
            txn.drop(self.env.open_db(), delete=False)

    @staticmethod
    def _delete_older_generations(txn, key: bytes, count: int = 10) -> None:
        # a few entries per write, to keep the write lock short: a new
        # generation brings about as many writes as the stale ones it replaces
        tag, generation = key[:4], key[:12]
        with txn.cursor() as cursor:
            if cursor.set_range(tag):
                # delete() moves to the next entry
                while count and (k := cursor.key())[:4] == tag and k < generation and cursor.delete():
                    count -= 1

    def _evict(self, txn, count: int) -> None:
        with txn.cursor() as cursor:
            if not cursor.set_range(os.urandom(28)) and not cursor.first():
                return
            for _ in range(count):
                # delete() moves to the next entry: wrap around at the end
                if not cursor.delete() or (not cursor.key() and not cursor.first()):
                    break


_shared_cache = SharedCache(MAP_SIZE)
# an LMDB environment must not be used across fork(), nor be closed in the
# child process, as it would release the parent's reader slots: the parent
# closes it, and the child does not inherit its map
os.register_at_fork(before=_shared_cache.close)


def get_shared_cache() -> SharedCache:
    return _shared_cache


def mapped_size(*, reserve: bool = False) -> int:
    """ Return the virtual memory of the map of the shared cache in the current
    process, if opened, or with ``reserve``, if it may be opened later. A map
    takes its whole size of address space, but only its pages in use take
    memory, shared by all the processes: it is not the memory of the process. """
    return _shared_cache.map_size if reserve or _shared_cache._env is not None else 0
