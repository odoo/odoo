# Part of Odoo. See LICENSE file for full copyright and licensing details.
# decorator makes wrappers that have the same API as their wrapped function
from __future__ import annotations

from collections import defaultdict
from inspect import signature, Parameter
import functools
import hashlib
import logging
import marshal
import os
import sys
import signal
import threading
import time
import typing
import weakref

from odoo.tools.misc import SENTINEL, OrderedSet, get_object_size
from odoo.tools.shmcache import get_shared_cache

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from odoo.models import BaseModel
    from .environments import CacheLayer

unsafe_eval = eval

_logger = logging.getLogger(__name__)
_logger_lock = threading.RLock()
_logger_state: typing.Literal['wait', 'abort', 'run'] = 'wait'


class ormcache_counter:
    """ Statistic counters for cache entries. """
    __slots__ = ['cache_name', 'err', 'gen_time', 'hit', 'miss', 'tx_err', 'tx_hit', 'tx_miss']

    def __init__(self):
        self.hit: int = 0
        self.miss: int = 0
        self.err: int = 0
        self.gen_time: float = 0.0
        self.cache_name: str = ''
        self.tx_hit: int = 0
        self.tx_miss: int = 0
        self.tx_err: int = 0

    @property
    def ratio(self) -> float:
        return 100.0 * self.hit / (self.hit + self.miss or 1)

    @property
    def tx_ratio(self) -> float:
        return 100.0 * self.tx_hit / (self.tx_hit + self.tx_miss or 1)

    @property
    def tx_calls(self) -> int:
        return self.tx_hit + self.tx_miss


_COUNTERS: defaultdict[tuple[str, Callable], ormcache_counter] = defaultdict(ormcache_counter)
"""statistic counters dictionary, maps (dbname, method) to counter"""


class ormcache:
    """ LRU cache decorator for model methods.
    The parameters are strings that represent expressions referring to the
    signature of the decorated method, and are used to compute a cache key::

        @ormcache('model_name', 'mode')
        def _compute_domain(self, model_name, mode="read"):
            ...

    Methods implementing this decorator should never return a Recordset,
    because the underlying cursor will eventually be closed and raise a
    `psycopg2.InterfaceError`.
    """
    key: Callable[..., tuple]

    def __init__(self, *args: str, cache: str = 'default', **kwargs):
        self.args = args
        self.cache_name = cache

    def __call__[C: Callable](self, method: C) -> C:
        assert not hasattr(self, 'method'), "ormcache is already bound to a method"
        self.method = method
        self.determine_key()
        assert self.key is not None, "ormcache.key not initialized"

        @functools.wraps(method)
        def lookup(*args, **kwargs):
            return self.lookup(*args, **kwargs)
        lookup.__cache__ = self  # type: ignore
        return lookup

    def add_value(self, *args, cache_value=None, **kwargs) -> None:
        model: BaseModel = args[0]
        d = model.env.transaction.ormcaches__[self.cache_name]
        key = self.key(*args, **kwargs)
        d[key] = cache_value

    def get_value(self, *args, cache_default=None, **kwargs):
        """ Return the cached result of the call, or ``cache_default`` if it is
        not in the cache. Unlike ``lookup``, this never computes it. """
        model: BaseModel = args[0]
        try:
            d = model.env.transaction.ormcaches__[self.cache_name]
        except TypeError:
            if model.env.transaction is None:
                raise RuntimeError("Trying to get cache from a closed transaction") from None
            return cache_default
        key = self.key(*args, **kwargs)
        counter = _COUNTERS[model.pool.db_name, self.method]

        tx_lookups = model.env.cr.cache.setdefault('_ormcache_lookups', set())
        # tx: is it the first call in the transation for that key
        tx_key = tuple(map(hash, key))
        tx_first_lookup = tx_key not in tx_lookups
        if tx_first_lookup:
            counter.cache_name = self.cache_name
            tx_lookups.add(tx_key)

        try:
            value = d[key]
        except KeyError:
            counter.miss += 1
            counter.tx_miss += tx_first_lookup
            return cache_default
        counter.hit += 1
        counter.tx_hit += tx_first_lookup
        return value

    def determine_key(self) -> None:
        """ Determine the function that computes a cache key from arguments. """
        assert self.method is not None
        # build a string that represents function code and evaluate it
        args = ', '.join(
            # remove annotations because lambdas can't be type-annotated,
            str(params.replace(annotation=Parameter.empty))
            for params in signature(self.method).parameters.values()
        )
        values = ['self._name', 'method', *self.args]
        code = f"lambda {args}: ({''.join(a for arg in values for a in (arg, ','))})"
        self.key = unsafe_eval(code, {'method': self.method})

    def lookup(self, *args, **kwargs):
        model: BaseModel = args[0]
        try:
            d = model.env.transaction.ormcaches__[self.cache_name]
        except TypeError:
            if model.env.transaction is None:
                raise RuntimeError("Trying to get cache from a closed transaction") from None
            raise
        key = self.key(*args, **kwargs)
        counter = _COUNTERS[model.pool.db_name, self.method]

        tx_lookups = model.env.cr.cache.setdefault('_ormcache_lookups', set())
        # tx: is it the first call in the transation for that key
        tx_key = tuple(map(hash, key))
        tx_first_lookup = tx_key not in tx_lookups
        if tx_first_lookup:
            counter.cache_name = self.cache_name
            tx_lookups.add(tx_key)

        try:
            r = d[key]
            counter.hit += 1
            counter.tx_hit += tx_first_lookup
            return r
        except KeyError:
            counter.miss += 1
            counter.tx_miss += tx_first_lookup
            miss = True
        except TypeError:
            _logger.warning("cache lookup error on %r", key, exc_info=True)
            counter.err += 1
            counter.tx_err += tx_first_lookup
            miss = False

        if miss:
            start = time.monotonic()
            value = self.method(*args, **kwargs)
            counter.gen_time += time.monotonic() - start
            d[key] = value
            return value
        else:
            return self.method(*args, **kwargs)


class shmcache(ormcache):
    """ Like :class:`ormcache`, but the values are stored in a cache shared by
    all processes (see :mod:`odoo.tools.shmcache`), without local copy. Keys
    and values must be marshal-able. The values are invalidated like those of
    :class:`ormcache`: the key includes the database and the signaling
    sequences of the caches that invalidate ``cache``, and the code of the
    model (see :func:`get_code_fingerprint`).

    Without shared cache (a single process or worker, or ``lmdb`` is not
    installed), this is :class:`ormcache`. """

    def determine_key(self) -> None:
        super().determine_key()
        self.qualname = f'{self.method.__module__}.{self.method.__qualname__}'

    def lookup(self, *args, **kwargs):
        from .registry import _CACHES_BY_KEY  # noqa: PLC0415
        cache = get_shared_cache()
        if not cache.enabled:
            return super().lookup(*args, **kwargs)
        model: BaseModel = args[0]
        transaction = model.env.transaction
        if not is_cache_shared(transaction, self.cache_name):
            return self.method(*args, **kwargs)
        sequences = tuple(transaction._registry_caches__[name][0] for name, names in _CACHES_BY_KEY.items() if self.cache_name in names)
        # the sum of the sequences grows with each signaling: the generation;
        # the model and the method of the key are replaced by the qualname
        key = ((get_database_identity(model.env), self.qualname), sum(sequences), sequences,
               get_code_fingerprint(type(model)), *self.key(*args, **kwargs)[2:])
        counter = _COUNTERS[model.pool.db_name, self.method]
        counter.cache_name = f'shm:{self.cache_name}'
        value = cache.get(key, SENTINEL)
        if value is SENTINEL:
            counter.miss += 1
            start = time.monotonic()
            value = self.method(*args, **kwargs)
            counter.gen_time += time.monotonic() - start
            store = functools.partial(cache.set, key, value)
            # a transaction that wrote may compute values from uncommitted data
            if transaction._wrote__:
                model.env.cr.postcommit.add(store)
            else:
                store()
        else:
            counter.hit += 1
        return value


def is_cache_shared(transaction, cache_name: str) -> bool:
    """ Return whether the transaction sees the cache shared by transactions:
    the cache has not been invalidated in the transaction (savepoints included). """
    from .environments import CacheLayer  # noqa: PLC0415
    if not (shared := getattr(transaction, '_registry_caches__', None)) or cache_name not in shared:
        return False  # mocked transaction
    root, layer = shared[cache_name][1], transaction.ormcaches__.get(cache_name)
    while isinstance(layer, CacheLayer) and layer is not root:
        layer = layer.parent
    return layer is root


def get_code_fingerprint(cls) -> bytes:
    """ Identify the code of a model class: the files of its classes and
    their modification times, which change when modules are (un)installed or
    modified, as the shared cache survives server restarts. """
    if (fingerprint := _FINGERPRINTS.get(cls)) is None:
        files = OrderedSet(getattr(sys.modules.get(klass.__module__), '__file__', None) for klass in cls.__mro__)
        code = marshal.dumps(tuple((file, os.stat(file).st_mtime_ns) for file in files if file))
        fingerprint = _FINGERPRINTS[cls] = hashlib.blake2b(code, digest_size=16).digest()
    return fingerprint


_FINGERPRINTS: weakref.WeakKeyDictionary[type, bytes] = weakref.WeakKeyDictionary()


def get_database_identity(env) -> tuple:
    """ Identify the database: its name is not enough, as a database can be
    dropped and recreated (or restored) with the same name. """
    registry = env.registry
    if (identity := getattr(registry, '_database_identity', None)) is None:
        env.cr.execute("""
            SELECT current_database(), oid, (SELECT value FROM ir_config_parameter WHERE key = 'database.uuid')
              FROM pg_database WHERE datname = current_database()
        """)
        identity = registry._database_identity = env.cr.fetchone()
    return identity


def log_ormcache_stats(sig=None, frame=None):    # noqa: ARG001 (arguments are there for signals)
    # collect and log data in a separate thread to avoid blocking the main thread
    # and avoid using logging module directly in the signal handler
    # https://docs.python.org/3/library/logging.html#thread-safety
    global _logger_state  # noqa: PLW0603
    with _logger_lock:
        if _logger_state != 'wait':
            # send the signal again to stop the logging thread
            _logger_state = 'abort'
            return
        _logger_state = 'run'

    def check_continue_logging():
        if _logger_state == 'run':
            return True
        _logger.info('Stopping logging ORM cache stats')
        return False

    class StatsLine:
        def __init__(self, method, counter: ormcache_counter):
            self.sz_entries_sum: int = 0
            self.sz_entries_max: int = 0
            self.nb_entries: int = 0
            self.counter = counter
            self.method = method

    def _log_ormcache_stats():
        """ Log statistics of ormcache usage by database, model, and method. """
        from odoo.modules.registry import Registry  # noqa: PLC0415
        try:
            # {dbname: {method: StatsLine}}
            cache_stats: defaultdict[str, dict[Callable, StatsLine]] = defaultdict(dict)
            # {dbname: (cache_name, entries, count, total_size)}
            cache_usage: defaultdict[str, list[tuple[str, int, int, int]]] = defaultdict(list)

            # browse the values in cache
            registries = Registry.registries.snapshot
            class_slots = {}
            for i, (dbname, registry) in enumerate(registries.items(), start=1):
                if not check_continue_logging():
                    return
                _logger.info("Processing database %s (%d/%d)", dbname, i, len(registries))
                db_cache_stats = cache_stats[dbname]
                db_cache_usage = cache_usage[dbname]
                for cache_name, (_seq, cache) in registry.registry_caches__.items():
                    cache_total_size = 0
                    for cache_key, cache_value in cache.snapshot.items():
                        method = cache_key[1]
                        stats = db_cache_stats.get(method)
                        if stats is None:
                            stats = db_cache_stats[method] = StatsLine(method, _COUNTERS[dbname, method])
                        stats.nb_entries += 1
                        if not show_size:
                            continue
                        size = get_object_size((cache_key, cache_value), cache_info=method.__qualname__, class_slots=class_slots)
                        cache_total_size += size
                        stats.sz_entries_sum += size
                        stats.sz_entries_max = max(stats.sz_entries_max, size)
                    db_cache_usage.append((cache_name, len(cache), cache.count, cache_total_size))

            # add counters that have no values in cache
            for (dbname, method), counter in _COUNTERS.copy().items():  # copy to avoid concurrent modification
                if not check_continue_logging():
                    return
                db_cache_stats = cache_stats[dbname]
                stats = db_cache_stats.get(method)
                if stats is None:
                    db_cache_stats[method] = StatsLine(method, counter)

            # Output the stats
            log_msgs = ['Caches stats:']
            if (shared_cache := get_shared_cache()).enabled:
                log_msgs.append(shared_cache.format_stats())
            size_column_info = (
                f"{'Memory %':>10},"
                f"{'Memory SUM':>12},"
                f"{'Memory MAX':>12},"
            ) if show_size else ''
            column_info = (
                f"{'Cache Name':>25},"
                f"{'Entry':>7},"
                f"{size_column_info}"
                f"{'Hit':>6},"
                f"{'Miss':>6},"
                f"{'Err':>6},"
                f"{'Gen Time [s]':>13},"
                f"{'Hit Ratio':>10},"
                f"{'TX Hit Ratio':>13},"
                f"{'TX Call':>8},"
                "  Method"
            )

            for dbname, db_cache_stats in sorted(cache_stats.items(), key=lambda k: k[0] or '~'):
                if not check_continue_logging():
                    return
                log_msgs.append(f'Database {dbname or "<no_db>"}:')
                log_msgs.extend(
                    f" * {cache_name}: {entries}/{count}{' (' if cache_total_size else ''}{cache_total_size or ''}{' bytes)' if cache_total_size else ''}"
                    for cache_name, entries, count, cache_total_size in db_cache_usage
                )
                log_msgs.append('Details:')

                # sort by -sz_entries_sum and method_name
                db_cache_stat = sorted(db_cache_stats.items(), key=lambda k: (-k[1].sz_entries_sum, k[0].__name__))
                sz_entries_all = sum(stat.sz_entries_sum for _, stat in db_cache_stat)
                log_msgs.append(column_info)
                for method, stat in db_cache_stat:
                    size_data = (
                        f'{stat.sz_entries_sum / (sz_entries_all or 1) * 100:9.1f}%,'
                        f'{stat.sz_entries_sum:12d},'
                        f'{stat.sz_entries_max:12d},'
                    ) if show_size else ''
                    log_msgs.append(
                        f'{stat.counter.cache_name:>25},'
                        f'{stat.nb_entries:7d},'
                        f'{size_data}'
                        f'{stat.counter.hit:6d},'
                        f'{stat.counter.miss:6d},'
                        f'{stat.counter.err:6d},'
                        f'{stat.counter.gen_time:13.3f},'
                        f'{stat.counter.ratio:9.1f}%,'
                        f'{stat.counter.tx_ratio:12.1f}%,'
                        f'{stat.counter.tx_calls:8d},'
                        f'  {method.__qualname__}'
                    )
            _logger.info('\n'.join(log_msgs))
        except Exception:  # noqa: BLE001
            _logger.exception("Failed to log ormcache stats")
        finally:
            global _logger_state  # noqa: PLW0603
            with _logger_lock:
                _logger_state = 'wait'

    show_size = False
    if sig == signal.SIGUSR1:
        threading.Thread(target=_log_ormcache_stats,
                         name="odoo.signal.log_ormcache_stats").start()
    elif sig == signal.SIGUSR2:
        show_size = True
        threading.Thread(target=_log_ormcache_stats,
                         name="odoo.signal.log_ormcache_stats_with_size").start()
    elif sig is True:  # for debugging / manual call
        show_size = True
        _log_ormcache_stats()


def get_cache_key_counter(bound_method: Callable, *args, **kwargs) -> tuple[CacheLayer, tuple, ormcache_counter]:
    """ Return the cache, key and stat counter for the given call. """
    # Used for testing only.
    model: BaseModel = bound_method.__self__  # type: ignore
    ormcache_instance: ormcache = bound_method.__cache__  # type: ignore
    cache = model.env.transaction.ormcaches__[ormcache_instance.cache_name]
    key = ormcache_instance.key(model, *args, **kwargs)
    counter = _COUNTERS[model.pool.db_name, ormcache_instance.method]
    return cache, key, counter
