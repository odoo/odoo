# Part of Odoo. See LICENSE file for full copyright and licensing details.
""" Memory shared by the processes of a prefork server, for the ormcache
(``api.ormcache(..., shared=True)``).

There is one LMDB environment per cache name, its map has the size given by
the option ``--shared-memory``. They are created by the prefork server before
forking the workers, in a temporary directory (in ``/dev/shm`` when it has room for the maps),
removed when the server stops. Each process opens them: an LMDB environment
must not be used across a fork.

The keys are ``db_name \\0 signaling sequences + hash of the key``, sorted
by database then state:

- the first write of a new state of a database removes its older states, a
  write of an older state is ignored (the process did not see the signaling);
- when the entries take more than 3/4 of the map, 10 % of the map is freed:
  whole databases at random, other than the one written, then if needed
  random entries of that one. LMDB reuses the freed pages two transactions
  later and needs room for copy-on-write, so it is not done when the map is
  full: then, as a last resort, the environment is emptied.
"""
from __future__ import annotations

import atexit
import glob
import hashlib
import logging
import os
import re
import shutil
import struct
import tempfile
import time

try:
    import lmdb
except ImportError:
    lmdb = None

_logger = logging.getLogger(__name__)

_DIR_PREFIX = 'odoo-shared-'
_SHM_DIR = '/dev/shm'
_HASH_SIZE = 16


def _used(txn, db) -> int:
    """ The bytes of the pages of the entries. """
    stat = txn.stat(db)
    return (stat['branch_pages'] + stat['leaf_pages'] + stat['overflow_pages']) * stat['psize']


def entry_key(db_name: str, seq: tuple[int, ...], key: str) -> bytes:
    """ Return the key of an entry: the database and its state in clear, the
    sequences big-endian so that the bytes compare like the tuples, and a
    hash of the key (LMDB keys are limited to 511 bytes). """
    return b'%s\0%s%s' % (
        db_name.encode(),
        struct.pack(f'>{len(seq)}Q', *seq),
        hashlib.blake2b(key.encode(), digest_size=_HASH_SIZE).digest(),
    )


class SharedMemory:
    """ The caches, ``sizes`` is ``{cache name: size of the map in bytes}``. """

    def __init__(self, sizes: dict[str, int]):
        self.sizes = sizes
        # in memory if /dev/shm has room for the maps, else no write would succeed
        in_shm = os.path.isdir(_SHM_DIR) and shutil.disk_usage(_SHM_DIR).free >= sum(sizes.values())
        self.path = tempfile.mkdtemp(prefix=f'{_DIR_PREFIX}{os.getpid()}-', dir=_SHM_DIR if in_shm else None)
        self._owner = os.getpid()
        self._pid = None
        self._envs = {}
        self._forked = []  # the environments of the parent: never close them

    def env(self, name: str):
        if self._pid != os.getpid():
            self._forked.extend(self._envs.values())
            self._envs = {}
            self._pid = os.getpid()
        env = self._envs.get(name)
        if env is None:
            env = self._envs[name] = lmdb.open(
                os.path.join(self.path, name), map_size=self.sizes[name],
                max_readers=8192,  # a slot per read transaction, 64 bytes each
                sync=False, metasync=False, readahead=False,
            )
        return env

    def close(self) -> None:
        """ Close the environments, and remove them in the process that created them. """
        if self._pid == os.getpid():
            for env in self._envs.values():
                env.close()
        self._envs = {}
        self._pid = None
        if self._owner == os.getpid():
            shutil.rmtree(self.path, ignore_errors=True)

    def get(self, name: str, key: bytes) -> bytes | None:
        try:
            with self.env(name).begin() as txn:
                return txn.get(key)
        except lmdb.ReadersFullError:
            return None

    def set(self, name: str, key: bytes, data: bytes) -> None:
        """ Insert the entry, unless it exists (a key identifies its value). """
        if len(data) > self.sizes[name] // 10:
            return
        env = self.env(name)
        limit = self.sizes[name] * 3 // 4
        try:
            if self._put(env, key, data) > limit:
                self._evict(env, name, key, limit - self.sizes[name] // 10)
        except lmdb.Error as exc:  # MapFullError, or no room in the directory
            self._drop(env, name, exc)

    def _put(self, env, key: bytes, data: bytes) -> int:
        """ Insert the entry, and return the bytes used by the entries. """
        prefix = key[:key.index(b'\0') + 1]
        state = key[len(prefix):-_HASH_SIZE]
        with env.begin(write=True) as txn:
            cursor = txn.cursor()
            # the states of the database, oldest first
            while cursor.set_range(prefix) and cursor.key().startswith(prefix):
                current = cursor.key()[len(prefix):-_HASH_SIZE]
                if current > state:
                    return 0  # a newer state exists: the value is outdated
                if current == state:
                    break
                # an older state: remove it
                while cursor.key().startswith(prefix) and cursor.key()[len(prefix):-_HASH_SIZE] == current:
                    if not cursor.delete():
                        break
            txn.put(key, data, overwrite=False)
            return _used(txn, env.open_db())

    def _evict(self, env, name: str, key: bytes, target: int) -> None:
        """ Reduce the entries to ``target`` bytes: whole databases at random
        other than the one of ``key``, then random entries of the latter. """
        start = time.monotonic()
        prefix = key[:key.index(b'\0') + 1]
        main = env.open_db()
        env.reader_check()  # the readers of killed workers keep pages

        def used(txn):
            return _used(txn, main)

        def db_prefix(cursor):
            return cursor.key()[:cursor.key().index(b'\0') + 1]

        evicted_dbs = evicted_entries = 0
        with env.begin(write=True) as txn:
            cursor = txn.cursor()
            while used(txn) > target:
                # the database after a random name, other than the one written
                if not (cursor.set_range(bytes(0x20 + b % 0x5f for b in os.urandom(4))) or cursor.first()):
                    break
                if db_prefix(cursor) == prefix and not (cursor.set_range(prefix[:-1] + b'\1') or cursor.first()):
                    break
                if (evicted := db_prefix(cursor)) == prefix:
                    break  # the only database left
                while cursor.key().startswith(evicted) and cursor.delete():
                    pass
                evicted_dbs += 1
            # then random entries of the database written (in its only state)
            if used(txn) > target and cursor.set_range(prefix) and cursor.key().startswith(prefix):
                state = cursor.key()[:-_HASH_SIZE]
                while used(txn) > target:
                    if not (cursor.set_range(state + os.urandom(4)) and cursor.key().startswith(state)):
                        if not (cursor.set_range(state) and cursor.key().startswith(state)):
                            break
                    cursor.delete()
                    evicted_entries += 1

        _logger.log(
            logging.WARNING if evicted_entries else logging.INFO,
            "shared memory %r: evicted %d databases and %d entries of %r in %.0f ms.%s",
            name, evicted_dbs, evicted_entries, prefix[:-1].decode(), (time.monotonic() - start) * 1000,
            " The cache is too small for this database." if evicted_entries else "",
        )

    def _drop(self, env, name: str, reason) -> None:
        _logger.warning("shared memory %r emptied: %s", name, reason)
        env.reader_check()
        main = env.open_db()
        with env.begin(write=True) as txn:
            txn.drop(main, delete=False)

    def report(self) -> list[str]:
        lines = []
        for name, size in self.sizes.items():
            env = self.env(name)
            with env.begin() as txn:
                used = _used(txn, env.open_db())
            lines.append(f"{name}: {env.stat()['entries']} entries, {used >> 20}/{size >> 20} MB")
        return lines


_shared: SharedMemory | None = None


def init_shared_memory() -> None:
    """ Create the shared memory from the option ``--shared-memory``, e.g.
    ``templates:64,stable:32`` (in MB). Call it before forking the workers. """
    global _shared  # noqa: PLW0603
    from odoo.tools import config  # noqa: PLC0415
    sizes = {
        name: int(size) << 20
        for name, size in re.findall(r'([\w.]+):(\d+)', config['shared_memory'] or '')
        if int(size)
    }
    if _shared is not None or not sizes or config['test_enable']:
        return
    if lmdb is None:
        _logger.warning("shared memory disabled: the python package 'lmdb' is not installed")
        return
    # remove the directories of the servers that were killed
    for path in glob.glob(f'{_SHM_DIR}/{_DIR_PREFIX}*') + glob.glob(f'{tempfile.gettempdir()}/{_DIR_PREFIX}*'):
        try:
            os.kill(int(path.rsplit(_DIR_PREFIX, 1)[1].split('-')[0]), 0)
        except ProcessLookupError:
            shutil.rmtree(path, ignore_errors=True)
        except (OSError, ValueError):
            pass  # alive, or not ours
    _shared = SharedMemory(sizes)
    atexit.register(_shared.close)
    _logger.info("shared memory in %s: %s", _shared.path, config['shared_memory'])


def get_shared_memory() -> SharedMemory | None:
    return _shared


def shared_memory_size() -> int:
    """ The size of the maps, mapped in every process: it counts in their
    virtual memory, but it is not their own. """
    return sum(_shared.sizes.values()) if _shared is not None else 0
