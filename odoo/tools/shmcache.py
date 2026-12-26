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
of the whole key.

The file takes memory up to its largest size, as it never shrinks: deleted
entries free pages that LMDB reuses for new entries. So, when a value is
stored, a few entries of the older generations of its scope are deleted, and
the new generation reuses their pages: the file stays close to the size of
the entries in use. When the entries take more than 85% of the map, entries
are evicted down to 70%: the lowest keys of the scope of the value first (its
older generations first), then the lowest keys of the cache.

The cache is only shared by the workers of a multi-process server (more than
one worker), with the library ``lmdb``: otherwise, there is nothing to share,
and :class:`odoo.orm.cache.shmcache` falls back on ``ormcache``.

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
import time

from .config import config

try:
    import lmdb
except ImportError:
    lmdb = None

_logger = logging.getLogger(__name__)

MAP_SIZE = 1024 * 1024 * 1024  # the maximum size of the file
# evict when the entries take more than EVICT_START of the map, down to
# EVICT_TARGET: LMDB needs free space, as its free pages get fragmented (a value
# needs contiguous pages), and a full map cannot even delete entries
EVICT_START = 0.85
EVICT_TARGET = 0.70


class SharedCache:
    """ The cache: the entries are in the LMDB database ``data``, and the
    statistics of its evictions, shared by all the processes, in the database
    ``stats`` (see :meth:`stats`), only written by evictions. """

    def __init__(self, map_size: int):
        self.directory = os.environ.get('ODOO_SHARED_CACHE_DIR') or f'/dev/shm/odoo-shmcache-{os.getuid()}'
        self.path = os.path.join(self.directory, 'cache')
        self.map_size = map_size
        self._env = None
        self._data = self._stats = None

    @property
    def enabled(self) -> bool:
        """ Whether the processes share the cache: the workers of a
        multi-process server, if ``lmdb`` is installed, except when running
        tests, which roll back data and signaling sequences. """
        return lmdb is not None and config['workers'] > 1 and not config['test_enable']

    @property
    def env(self) -> 'lmdb.Environment':
        if self._env is None:
            os.makedirs(self.directory, mode=0o700, exist_ok=True)
            env = lmdb.open(self.path, subdir=False, map_size=self.map_size, max_dbs=2, max_readers=1024, sync=False, metasync=False)
            env.reader_check()  # free the reader slots of dead processes, e.g. recycled workers
            self._data, self._stats = env.open_db(b'data'), env.open_db(b'stats')
            self._env = env
        return self._env

    def close(self) -> None:
        if self._env is not None:
            self._env.close()
            self._env = None
            self._data = self._stats = None

    def make_key(self, key) -> bytes:
        scope, generation = key[:2]
        tag = hashlib.blake2b(marshal.dumps(scope), digest_size=4).digest()
        return tag + struct.pack('>Q', generation) + hashlib.blake2b(marshal.dumps((sys.hexversion, key)), digest_size=16).digest()

    def get(self, key, default=None):
        with self.env.begin(buffers=True) as txn:
            value = txn.get(self.make_key(key), db=self._data)
            return default if value is None else marshal.loads(value)

    def set(self, key, value) -> None:
        try:
            data = marshal.dumps(value)
        except ValueError:
            return  # not marshallable: not cached
        key = self.make_key(key)
        eviction = None
        try:
            with self.env.begin(write=True) as txn:
                self._delete_older_generations(txn, key)
                used = self._used_size(txn) + len(key) + len(data)
                if used > self.map_size * EVICT_START:
                    start = time.monotonic()
                    self.env.reader_check()  # free the slots of dead readers, so that their pages can be reused
                    entries, size = self._evict(txn, key[:4], used - int(self.map_size * EVICT_TARGET))
                    eviction = (entries, size, time.monotonic() - start, used, self._used_size(txn))
                    self._record_eviction(txn)
                txn.put(key, data, db=self._data)
        except lmdb.MapFullError:
            try:
                self.clear()
                _logger.warning("Shared cache %s was full: cleared", self.path)
            except lmdb.MapFullError:
                _logger.warning("Shared cache %s is full and cannot be cleared", self.path)
        if eviction:
            entries, size, duration, before, after = eviction
            _logger.info("Shared cache: %d entries (%d MB) evicted in %d ms, from %.0f%% to %.0f%% of the map",
                         entries, size >> 20, duration * 1000, before * 100 / self.map_size, after * 100 / self.map_size)

    def clear(self) -> None:
        with self.env.begin(write=True) as txn:
            txn.drop(self._data, delete=False)

    def stats(self) -> dict:
        """ The size of the cache, and its evictions by all the processes:

        - ``map_size``, ``used``: the size of the map, and of the pages of the
          entries, in bytes;
        - ``memory``: the memory taken by the file, in bytes;
        - ``entries``: the number of entries;
        - ``evictions``: the number of evictions;
        - ``first_eviction``, ``last_eviction``: the time of the first and of
          the last eviction (timestamps), or ``None``.
        """
        with self.env.begin() as txn:
            stat = txn.stat(self._data)
            counters = {key.decode(): marshal.loads(value) for key, value in txn.cursor(db=self._stats)}
        return {
            'map_size': self.map_size,
            'used': (stat['branch_pages'] + stat['leaf_pages'] + stat['overflow_pages']) * stat['psize'],
            'memory': os.stat(self.path).st_blocks * 512,
            'entries': stat['entries'],
            'evictions': 0,
            'first_eviction': None,
            'last_eviction': None,
            **counters,
        }

    def format_stats(self) -> str:
        """ One line on :meth:`stats`, for the logs. """
        stats, mb = self.stats(), 1 << 20
        evictions = 'no evictions'
        if stats['evictions']:
            first, last = (time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stats[name])) for name in ('first_eviction', 'last_eviction'))
            evictions = f"{stats['evictions']} evictions, first: {first}, last: {last}"
        return (
            f"Shared cache: {stats['used'] / mb:.1f}/{stats['map_size'] // mb} MB used ({stats['used'] * 100 / stats['map_size']:.1f}%), "
            f"{stats['memory'] / mb:.1f} MB of memory, {stats['entries']} entries; {evictions}"
        )

    def _record_eviction(self, txn) -> None:
        now = marshal.dumps(time.time())
        count = txn.get(b'evictions', db=self._stats)
        txn.put(b'evictions', marshal.dumps(marshal.loads(count) + 1 if count else 1), db=self._stats)
        txn.put(b'first_eviction', now, db=self._stats, overwrite=False)
        txn.put(b'last_eviction', now, db=self._stats)

    def _delete_older_generations(self, txn, key: bytes, count: int = 10) -> None:
        # a few entries per write, to keep the write lock short: a new
        # generation brings about as many writes as the stale ones it
        # replaces, and reuses their pages
        tag, generation = key[:4], key[:12]
        with txn.cursor(db=self._data) as cursor:
            if cursor.set_range(tag):
                # delete() moves to the next entry
                while count and (k := cursor.key())[:4] == tag and k < generation and cursor.delete():
                    count -= 1

    def _used_size(self, txn) -> int:
        """ The size of the pages of the entries, in the transaction (unlike
        ``env.stat()``, it includes the deletions of the transaction). """
        stat = txn.stat(self._data)
        return (stat['branch_pages'] + stat['leaf_pages'] + stat['overflow_pages']) * stat['psize']

    def _evict(self, txn, tag: bytes, size: int) -> tuple[int, int]:
        """ Delete entries of about ``size`` bytes: the lowest keys of the
        scope ``tag`` (its older generations first), then those of the cache.
        Return the number of entries deleted, and their size. """
        entries = deleted = 0
        with txn.cursor(db=self._data) as cursor:
            for prefix in (tag, b''):
                if not cursor.set_range(prefix):
                    continue
                # delete() moves to the next entry
                while deleted < size and (key := cursor.key()).startswith(prefix) and key:
                    entry_size = len(key) + len(cursor.value())
                    if not cursor.delete():
                        break
                    entries += 1
                    deleted += entry_size
        return entries, deleted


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
    if _shared_cache._env is not None or (reserve and _shared_cache.enabled):
        return _shared_cache.map_size
    return 0
