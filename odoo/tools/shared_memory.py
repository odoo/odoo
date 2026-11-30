# Part of Odoo. See LICENSE file for full copyright and licensing details.
""" Memory shared by the processes of a prefork server, for the ormcache
(``api.ormcache_shared``).

There is one LMDB environment per cache name, its map has the size given by
the option ``--shared-memory``. They are created by the prefork server before
forking the workers, in a temporary directory (in ``/dev/shm`` when it has room for the maps),
removed when the server stops. Each process opens them: an LMDB environment
must not be used across a fork.

The keys contain the signaling sequences of the database: when an environment
is full, it is emptied, its entries are mostly the ones of old states.
"""
from __future__ import annotations

import atexit
import glob
import logging
import os
import re
import shutil
import tempfile

try:
    import lmdb
except ImportError:
    lmdb = None

_logger = logging.getLogger(__name__)

_DIR_PREFIX = 'odoo-shared-'
_SHM_DIR = '/dev/shm'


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
                max_readers=1024, sync=False, metasync=False, readahead=False,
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
        with self.env(name).begin() as txn:
            return txn.get(key)

    def set(self, name: str, key: bytes, data: bytes) -> None:
        """ Insert the entry, unless it exists (a key identifies its value). """
        if len(data) > self.sizes[name] // 10:
            return
        env = self.env(name)
        try:
            with env.begin(write=True) as txn:
                txn.put(key, data, overwrite=False)
        except lmdb.Error as exc:  # MapFullError, or no room in the directory
            _logger.info("shared memory %r emptied: %s", name, exc)
            env.reader_check()  # the readers of killed workers keep pages
            main = env.open_db()
            with env.begin(write=True) as txn:
                txn.drop(main, delete=False)

    def report(self) -> list[str]:
        lines = []
        for name, size in self.sizes.items():
            env = self.env(name)
            used = (env.info()['last_pgno'] + 1) * env.stat()['psize']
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
