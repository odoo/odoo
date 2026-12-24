# Part of Odoo. See LICENSE file for full copyright and licensing details.
import ctypes
import fcntl
import marshal
import os
import random
import signal
import struct
import threading
import warnings
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import partial
from unittest.mock import patch

from lxml import etree
from markupsafe import Markup

from odoo.api import ormcache
from odoo.addons.base.models import ir_qweb
from odoo.exceptions import MissingError, ValidationError
from odoo.tests.common import BaseCase, TransactionCase
from odoo.tools.lru import LRU
from odoo.tools.misc import OrderedSet, frozendict
from odoo.tools.translate import StoredTranslations
from odoo.tools import shared_memory
from odoo.tools.shared_memory import FOOTER_SIZE, HASH_SIZE, HASHTABLE_SLOT, KEY_LENGTH, TAIL_SIZE, SharedMemory, deserialize, serialize

FOOTER = struct.Struct('=QQ')  # written, slots, at the end of the mapping


def key(name):
    return ('db', (1,), name)


def data(k, value):
    """ The bytes written in the ring for the ``value`` of ``k``, without its tail. """
    k_bytes = repr(k).encode()
    kind, value_bytes = serialize(value)
    return KEY_LENGTH.pack(len(k_bytes)) + k_bytes + bytes((kind,)) + value_bytes


def entry(k, value):
    """ The bytes written in the ring for ``value``, but its tail. """
    return data(k, value) + bytes(TAIL_SIZE)


def get(shm, k):
    try:
        return shm.get__(k)
    except KeyError:
        return None


def slots_of(shm, k_hash, slots):
    """ The offsets of the 3 candidate slots of the key hash ``k_hash``. """
    hashtable = shm.size - FOOTER_SIZE - HASHTABLE_SLOT.size * slots
    return [hashtable + HASHTABLE_SLOT.size * (probe % slots) for probe in shm._probes(k_hash)]


def slot_of(shm, k):
    """ The offset of the slot holding the key ``k``. """
    _k_bytes, k_hash = shm._hash(k)
    return next(
        slot for slot in slots_of(shm, k_hash, shm.slots.value)
        if HASHTABLE_SLOT.unpack_from(shm.buffer, slot)[0] == k_hash[:HASH_SIZE]
    )


def run_forked(*functions):
    """ Run each function in a forked process, at the same time; return their
    exit codes (the result of the function, 255 if it raised). """
    pids = []
    for function in functions:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)  # multi-threaded process
            pid = os.fork()
        if not pid:
            try:
                code = function()
            except BaseException:  # noqa: BLE001
                code = 255
            os._exit(code)
        pids.append(pid)
    return [os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) for pid in pids]


class TestSharedMemory(BaseCase):

    def test_get_set(self):
        shm = SharedMemory(1 << 20)
        a, b, c = key('a'), key('b'), key('c')
        with self.assertRaises(KeyError):
            shm.get__(a)
        shm.set__(a, b'value a')
        shm.set__(b, b'')
        self.assertEqual(shm.get__(a), b'value a')
        self.assertEqual(shm.get__(b), b'')
        shm.set__(c, bytes(1 << 17))  # more than 10 % of the ring: ignored
        self.assertIsNone(get(shm, c))

    def test_ring(self):
        """ The newest values overwrite the oldest ones. """
        shm = SharedMemory(1 << 20)
        other = SharedMemory(1 << 20)
        other.set__(key('kept'), b'value')
        keys = [key(str(i)) for i in range(100)]
        for k in keys:
            shm.set__(k, bytes(20_000))  # ~47 values in the ring
        found = [get(shm, k) is not None for k in keys]
        self.assertFalse(any(found[:50]))
        self.assertTrue(all(found[60:]))
        self.assertEqual(other.get__(key('kept')), b'value', "the other caches are untouched")

    def test_damaged_value(self):
        """ A value with another tail, of another kind, or with another key, is
        a miss. """
        shm = SharedMemory(1 << 20)
        a = key('a')
        shm.set__(a, b'value a')
        offset = shm.buffer.rfind(repr(a).encode()) + len(repr(a).encode()) - 3  # the 'a' of the serialized key
        self.assertEqual(shm.buffer[offset], ord('a'))
        shm.buffer[offset] = ord('b')
        self.assertIsNone(get(shm, a), "another key")
        shm.buffer[offset] = ord('a')
        kind = shm.buffer.rfind(b'value a') - 1  # the kind of the value
        self.assertEqual(shm.buffer[kind], shared_memory.BYTES)
        shm.buffer[kind] = 0xff
        self.assertIsNone(get(shm, a), "not a value")
        shm.buffer[kind] = shared_memory.MARSHAL
        self.assertIsNone(get(shm, a), "not unmarshalled")
        shm.buffer[kind] = shared_memory.BYTES
        tail = shm.buffer.rfind(b'value a') + len(b'value a')  # pos + secret
        pos = HASHTABLE_SLOT.unpack_from(shm.buffer, slot_of(shm, a))[2]
        self.assertNotEqual(shm.buffer[tail:tail + TAIL_SIZE], pos.to_bytes(TAIL_SIZE, 'little'), "not the pos alone")
        shm.buffer[tail] ^= 0xff
        with patch.object(shared_memory, 'deserialize', side_effect=AssertionError("deserialized")):
            self.assertIsNone(get(shm, a), "another tail, not deserialized")
        shm.buffer[tail] ^= 0xff
        self.assertEqual(shm.get__(a), b'value a')

    def test_length_out_of_bounds(self):
        """ A length that cannot be the one of a value is a miss, without copying. """
        shm = SharedMemory(1 << 20)
        a = key('a')
        shm.set__(a, b'value a')
        s = slot_of(shm, a)
        k_hash, _length, pos = HASHTABLE_SLOT.unpack_from(shm.buffer, s)
        HASHTABLE_SLOT.pack_into(shm.buffer, s, k_hash, 200_000, pos)  # more than 10 % of the ring
        with patch.object(shared_memory, 'deserialize', side_effect=AssertionError("copied and unmarshalled")):
            self.assertIsNone(get(shm, a))

    def test_equal_keys(self):
        """ Equal keys are the same key, whatever their reference counts (the
        references of marshal). """
        shm = SharedMemory(1 << 20)
        a = key((0, 258))
        held = {a: 1}  # noqa: F841
        shm.set__(a, b'value a')
        self.assertEqual(shm.get__(key((0, 258))), b'value a')

    def test_not_shareable(self):
        """ A value that can be neither marshalled nor pickled, or whose
        unpickling needs a global out of PICKLE_GLOBALS, or a key whose repr
        has an address: an error. """
        shm = SharedMemory(1 << 20)
        with self.assertRaises(TypeError):
            shm.set__(key('a'), (i for i in ()))  # a generator
        with self.assertRaises(TypeError):
            shm.set__(key('a'), timedelta(days=1))  # datetime.timedelta
        with self.assertRaises(TypeError):
            shm.set__(key('a'), defaultdict(int))  # builtins.int
        with self.assertRaises(TypeError):
            shm.set__(key('a'), (range(3), OrderedSet()))  # builtins.range
        self.assertIsNone(get(shm, key('a')))
        with self.assertRaisesRegex(TypeError, "not stable between processes"):
            shm.set__(key(object()), 1)  # a key with an address

    def test_pickled_values(self):
        """ The values that marshal does not support are pickled. """
        shm = SharedMemory(1 << 20)
        values = {
            'dict': {'a': (1, 'b')},
            'frozendict': frozendict(a=frozendict(b=(1, 2)), c=[OrderedSet(['x'])]),
            'OrderedSet': OrderedSet([3, 1, 2]),
            'builtins': ({1}, frozenset({2}), 1.5, 10 ** 30, [{'a': (1,)}], defaultdict(dict, a={1: 2}), OrderedSet()),
            'fields': (Decimal('0.01'), date(2026, 12, 23), datetime(2026, 12, 23, 12), Markup('<b>a</b>'),
                       StoredTranslations({'en_US': 'a', 'fr_FR': 'b'})),
        }
        for name, value in values.items():
            shm.set__(key(name), value)
        for name, value in values.items():
            self.assertEqual(shm.get__(key(name)), value)
        self.assertEqual(serialize(values['dict'])[0], shared_memory.MARSHAL)
        self.assertEqual(serialize(values['frozendict'])[0], shared_memory.PICKLE)
        self.assertEqual(serialize(b'abc'), (shared_memory.BYTES, b'abc'))
        self.assertIsInstance(shm.get__(key('frozendict'))['a'], type(frozendict()), "still a frozendict")
        self.assertIsInstance(shm.get__(key('OrderedSet')), OrderedSet)
        self.assertEqual([type(v) for v in shm.get__(key('fields'))], [type(v) for v in values['fields']], "same types")

    def test_forged_pickle(self):
        """ A pickled value that loads another global, e.g. forged: a miss,
        without loading the global. """
        shm = SharedMemory(1 << 20)
        k = key('a')
        k_bytes, k_hash = shm._hash(k)
        shm._set__(k_hash, (k_bytes, bytes((shared_memory.PICKLE,)), b"cos\nsystem\n(S'echo forged'\ntR."))
        with patch('os.system') as system:
            self.assertIsNone(get(shm, k))
        system.assert_not_called()

    def test_shared_with_forked_processes(self):
        shm = SharedMemory(1 << 20)
        k = key('child')
        self.assertEqual(run_forked(lambda: shm.set__(k, b'from child') or 0), [0])
        self.assertEqual(run_forked(lambda: 0 if shm.get__(k) == b'from child' else 1), [0])
        self.assertEqual(shm.get__(k), b'from child')

    def test_code_object(self):
        """ Code objects are shared, at any depth. """
        shm = SharedMemory(1 << 20)
        code = compile('result = 6 * 7', '<test>', 'exec')
        shm.set__(key('code'), ('x', {'code': code}))
        name, value = shm.get__(key('code'))
        self.assertEqual(name, 'x')
        self.assertEqual(value['code'], code)
        self.assertIsNot(value['code'], code)
        namespace = {}
        exec(value['code'], namespace)  # noqa: S102
        self.assertEqual(namespace['result'], 42)

    def test_grow(self):
        """ An insert finds its 3 candidate slots alive with more than MAX_LOAD
        of the slots alive, in the first turn of the ring: the hashtable
        doubles over the end of the ring, and the values stay. """
        shm = SharedMemory(1 << 20)
        steps = [1638, 3276, 6552, 13104]  # 5%, 10%, 20%, 40% of the mapping
        n = 0
        while shm.slots.value == steps[0]:
            shm.set__(key(n), bytes(900))
            n += 1
        self.assertGreater(n, 0.25 * steps[0], "more than MAX_LOAD of the slots alive")
        self.assertEqual(shm.slots.value, steps[1])
        found = [get(shm, key(i)) for i in range(n)]
        self.assertEqual({v for v in found if v is not None}, {bytes(900)}, "no wrong value")
        self.assertGreater(sum(v is not None for v in found), 0.95 * n, "the values stay")
        self.assertEqual(shm.get__(key(n - 1)), bytes(900), "written in the new layout")
        self.assertEqual(shm.alive_values(), sum(v is not None for v in found), "a value counts once, in two slots")
        self.assertEqual(shm._layout[1], (1 << 20) - FOOTER_SIZE - steps[1] * HASHTABLE_SLOT.size, "the ring shrinks")
        shm = SharedMemory(1 << 20)
        slots = []
        for i in range(100_000):  # small values: the hashtable doubles up to its last step
            shm.set__(key(i), bytes(50))
            if shm.slots.value not in slots:
                slots.append(shm.slots.value)
        self.assertEqual(slots, steps, "up to 40 % of the mapping")
        self.assertEqual(shm.get__(key(99_999)), bytes(50))

    def test_no_grow_end_written(self):
        """ The end of the ring that the hashtable would take is written: the
        hashtable no longer grows. """
        shm = SharedMemory(1 << 20)
        ring_size = shm._layout[1]
        n = 0
        while shm.written.value < ring_size - 1638 * HASHTABLE_SLOT.size:
            shm.set__(key(n), bytes(10_000))
            n += 1
        with patch.object(shared_memory, 'MAX_LOAD', 0):  # grow whatever the alive slots
            self.assertFalse(shm._grow__(shm.written.value, 1638, ring_size))
        self.assertEqual(shm.slots.value, 1638)

    def test_no_grow(self):
        """ Large values: the ring turns, no insert loses an alive value, the
        hashtable does not grow. """
        shm = SharedMemory(1 << 20)
        for i in range(500):  # ~10 turns of ~47 values
            shm.set__(key(i), bytes(20_000))
        self.assertEqual(shm.slots.value, 1638)
        self.assertEqual(shm.get__(key(499)), bytes(20_000))

    def test_no_grow_after_first_turn(self):
        """ Once the ring turned, the hashtable no longer grows, even when the
        inserts lose alive values. """
        shm = SharedMemory(1 << 20)
        for i in range(60):  # a turn of large values
            shm.set__(key(('large', i)), bytes(20_000))
        for i in range(20_000):  # small values: more than MAX_LOAD of the slots alive
            shm.set__(key(i), bytes(50))
        self.assertGreater(shm.alive_values(), 0.25 * 1638)
        self.assertEqual(shm.slots.value, 1638)

    def test_size(self):
        """ The size of the mapping is a multiple of 64 bytes, at least 64 KB. """
        with self.assertRaises(ValueError):
            SharedMemory((1 << 20) + 32)
        with self.assertRaises(ValueError):
            SharedMemory(32 * 1024)
        self.assertEqual(SharedMemory((1 << 20) + 64).size, (1 << 20) + 64)

    def test_report(self):
        shm = SharedMemory(1 << 20)
        shm.set__(key('a'), b'value a')
        length = len(entry(key('a'), b'value a'))
        self.assertEqual(shm.report(), f"1 alive values in 1638 slots (0.1%), ring {length}.00 bytes/972.75 Kb")
        for i in range(2000):
            shm.set__(key(i), bytes(3000))  # ~20 % of the slots alive: the hashtable does not grow
        alive = shm.alive_values()
        with patch.object(shared_memory, 'REFRESH_RATIO', 0):  # the lookups do not write the old values again
            found = sum(get(shm, k) is not None for k in [key('a'), *map(key, range(2000))])
        self.assertEqual(alive, found, "the values that a lookup finds")
        self.assertRegex(shm.report(), rf"^{alive} alive values in 1638 slots \(\d+\.\d%\), ring 972\.75 Kb/972\.75 Kb$")


def fork(function):
    """ Run ``function`` in a forked process, which exits after it; return
    its pid. """
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', DeprecationWarning)  # multi-threaded process
        pid = os.fork()
    if not pid:
        try:
            function()
        finally:
            os._exit(0)
    return pid


class TestSharedMemoryHeader(BaseCase):
    """ The header of the shared memory: integers of the mapping. """

    def test_header(self):
        shm = SharedMemory(1 << 20)
        self.assertIsInstance(shm.written, ctypes.c_uint64)
        self.assertEqual(FOOTER.unpack_from(shm.buffer, shm.size - FOOTER_SIZE), (1, 1638))
        shm.set__(key('a'), b'value a')
        length = len(entry(key('a'), b'value a'))
        self.assertEqual(FOOTER.unpack_from(shm.buffer, shm.size - FOOTER_SIZE), (1 + length, 1638), "in the mapping itself")

    def test_stress(self):
        """ Processes reading and writing at the same time a small shared
        memory: the ring turns (large values first, then small ones),
        writers are late... A lookup returns the value written for the key,
        or misses: never another value. """
        shm = SharedMemory(256 * 1024)  # the hashtable grows while the processes read and write

        def expected(i, version, size):
            return (i, version, bytes([(i * 31 + version) % 256]) * size)

        def run(p):
            rnd = random.Random(p)
            wrong = hits = 0
            for n in range(20_000):
                i = rnd.randrange(400)
                size = 2000 if n < 5000 else rnd.randrange(10, 200)
                if rnd.random() < 0.3:
                    shm.set__(key(i), expected(i, rnd.randrange(1000), size))
                    continue
                value = get(shm, key(i))
                if value is not None:
                    hits += 1
                    i_, version, payload = value
                    wrong += value != expected(i, version, len(payload)) or i_ != i
            return 1 if wrong else 2 if hits < 1000 else 0

        self.assertEqual(run_forked(*(partial(run, p) for p in range(6))), [0] * 6,
                         "1: a wrong value, 2: too few hits")

    def test_stress_grow(self):
        """ Processes reading and writing small values at the same time: the
        hashtable grows while they do. A lookup returns the value written for
        the key, or misses: never another value. """
        shm = SharedMemory(256 * 1024)

        def expected(i, version, size):
            return (i, version, bytes([(i * 31 + version) % 256]) * size)

        def run(p):
            rnd = random.Random(p)
            wrong = hits = 0
            for _n in range(20_000):
                i = rnd.randrange(3000)
                if rnd.random() < 0.3:
                    shm.set__(key(i), expected(i, rnd.randrange(1000), rnd.randrange(10, 60)))
                    continue
                value = get(shm, key(i))
                if value is not None:
                    hits += 1
                    i_, version, payload = value
                    wrong += value != expected(i, version, len(payload)) or i_ != i
            return 1 if wrong else 2 if hits < 1000 else 0

        self.assertEqual(run_forked(*(partial(run, p) for p in range(6))), [0] * 6,
                         "1: a wrong value, 2: too few hits")
        self.assertGreater(shm.slots.value, 409, "the hashtable grew")

    def test_write_lock_held(self):
        """ Another process writes: a write waits for it, and the lookups do
        not wait. """
        shm = SharedMemory(1 << 20)
        shm.set__(key('a'), b'value a')
        locked_r, locked_w = os.pipe()
        release_r, release_w = os.pipe()

        def hold_the_lock():
            fcntl.lockf(shm._lock_file, fcntl.LOCK_EX)
            os.write(locked_w, b'x')
            os.read(release_r, 1)

        pid = fork(hold_the_lock)
        try:
            os.read(locked_r, 1)
            writer = threading.Thread(target=shm.set__, args=(key('b'), b'value b'))
            writer.start()
            writer.join(0.1)
            self.assertTrue(writer.is_alive(), "the write waits")
            self.assertIsNone(get(shm, key('b')), "not written yet")
            self.assertEqual(shm.get__(key('a')), b'value a', "the lookups do not wait")
        finally:
            os.write(release_w, b'x')
            os.waitpid(pid, 0)
            for fd in (locked_r, locked_w, release_r, release_w):
                os.close(fd)
        writer.join(5)
        self.assertFalse(writer.is_alive())
        self.assertEqual(shm.get__(key('b')), b'value b', "written once the lock is released")

    def test_write_lock_of_a_killed_process(self):
        """ A process killed while it writes does not keep the lock: the
        kernel releases it. """
        shm = SharedMemory(1 << 20)

        def killed_while_writing():
            fcntl.lockf(shm._lock_file, fcntl.LOCK_EX)
            os.kill(os.getpid(), signal.SIGKILL)

        os.waitpid(fork(killed_while_writing), 0)
        shm.set__(key('a'), b'value a')
        self.assertEqual(shm.get__(key('a')), b'value a')

    def test_reservation_next_turn(self):
        """ No room left at the end of the ring: the reservation skips it. """
        shm = SharedMemory(1 << 20)
        ring_size = shm._layout[1]
        shm.written.value = 2 * ring_size - 5
        a = key('a')
        shm.set__(a, b'value a')
        self.assertEqual(shm.written.value, 2 * ring_size + len(entry(a, b'value a')))
        self.assertEqual(shm.get__(a), b'value a')

    def test_concurrent_writers(self):
        """ The processes writing at the same time write distinct bytes: the
        writes wait for each other. """
        shm = SharedMemory(16 << 20)  # ~5 % of the slots used: hardly a collision
        values = {key((p, i)): bytes([i % 256]) * (50 + i) for p in range(4) for i in range(300)}

        def write(p):
            for i in range(300):
                shm.set__(key((p, i)), values[key((p, i))])
            return 0

        self.assertEqual(run_forked(*(partial(write, p) for p in range(4))), [0, 0, 0, 0])
        found = {k: v for k in values if (v := get(shm, k)) is not None}
        self.assertEqual(found, {k: values[k] for k in found}, "no wrong value")
        self.assertEqual(shm.written.value, 1 + sum(len(entry(k, v)) for k, v in found.items()), "no bytes written twice")
        self.assertGreater(len(found), 0.95 * len(values))

class TestSharedQwebCode(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.view = cls.env['ir.ui.view'].create({
            'name': 'test shared code',
            'type': 'qweb',
            'arch': '<t t-name="test_shared_code"><div t-out="name"/></t>',
        })

    def setUp(self):
        super().setUp()
        # the versions of the templates, and the memo of the compiled code by version
        self.shm = SharedMemory(4 << 20)
        self.code_shm = SharedMemory(4 << 20)
        self.startPatcher(patch.dict(shared_memory._shared, {'templates': self.shm, 'templates.code': self.code_shm}, clear=True))
        # as if the creation of the view was committed: the cache of the worker
        # is not invalidated by the transaction
        for name in ('templates', 'templates.code'):
            cache = self.env.transaction.ormcaches__[name]
            while hasattr(cache, 'parent'):
                if cache.parent is None:
                    self.patch(cache, 'parent', LRU(1024))
                cache = cache.parent
        self.wrote = False
        self.cold_worker()
        self.compiled = []
        generate_code = type(self.env['ir.qweb'])._generate_code

        def counting_generate_code(qweb, template):
            self.compiled.append(template)
            return generate_code(qweb, template)

        self.patch(type(self.env['ir.qweb']), '_generate_code', counting_generate_code)

    def cold_worker(self):
        """ Forget the code like a new worker: empty the worker's caches,
        without invalidating them. """
        for name in ('templates', 'templates.code'):
            cache = self.env.transaction.ormcaches__[name]
            while hasattr(cache, 'parent'):
                cache.data.clear()
                cache = cache.parent
            cache.clear()
        self.env.cr.cache.pop('_shared_values', None)

    def render(self):
        # as a transaction that did not write (unless self.wrote)
        with patch.object(self.env.transaction, '_wrote__', self.wrote):
            return str(self.env['ir.qweb']._render(self.view.id, {'name': 'World'}))

    def signal(self, *names):
        """ Another state of the database: the caches were invalidated by
        another worker (by default 'templates'). """
        registry_caches = dict(self.env.transaction._registry_caches__)
        for name in names or ['templates']:
            seq, data = registry_caches[name]
            registry_caches[name] = (seq + 1, data)
        self.patch(self.env.transaction, '_registry_caches__', registry_caches)

    def test_cold_worker_reuses_shared_code(self):
        self.assertEqual(self.render(), '<div>World</div>')
        self.assertEqual(self.compiled, [self.view.id])
        self.cold_worker()
        self.assertEqual(self.render(), '<div>World</div>')
        self.assertEqual(self.compiled, [self.view.id], "the code comes from the shared memory")

    def test_not_shared_after_invalidation(self):
        self.render()
        self.env.transaction.invalidate_ormcache('templates')
        self.view.arch = '<t t-name="test_shared_code"><span t-out="name"/></t>'
        self.assertEqual(self.render(), '<span>World</span>')
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_not_shared_after_commit(self):
        """ ``cr.cache`` survives the commit: the values of the previous
        transaction are not used with the new state of the cache. """
        self.render()
        self.view.arch = '<t t-name="test_shared_code"><span t-out="name"/></t>'
        # as the commit: new cache layers (CacheLayer), and a new sequence for the workers
        CacheLayer = type(self.env.transaction.ormcaches__['templates'])
        with patch.dict(self.env.transaction.ormcaches__, templates=CacheLayer(LRU(1024))):
            self.signal()
            self.assertEqual(self.render(), '<span>World</span>')
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_other_database(self):
        """ Same template id and same signaling sequences in another database:
        the shared entry of a database is never used by another one. """
        self.render()
        self.cold_worker()
        self.patch(self.env.registry, 'db_name', 'other_database')
        self.render()
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_not_shared_when_wrote(self):
        self.wrote = True
        self.render()
        self.cold_worker()
        self.render()
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_not_read_when_wrote(self):
        self.render()
        self.cold_worker()
        self.wrote = True
        self.render()
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_code_memo_survives_stable_signaling(self):
        """ The memo of the code by version is not invalidated with 'stable'. """
        self.render()
        self.cold_worker()
        self.signal('templates', 'stable')
        self.render()
        self.assertEqual(self.compiled, [self.view.id])

    def test_code_memo_survives_templates_signaling(self):
        """ Another template changed: the code of this one comes from the memo
        of its version, in the shared memory. """
        self.render()
        self.cold_worker()
        self.signal()
        self.assertEqual(self.render(), '<div>World</div>')
        self.assertEqual(self.compiled, [self.view.id])

    def test_code_memo_by_version(self):
        """ The changed template is recompiled, its previous version is still in the memo. """
        CacheLayer = type(self.env.transaction.ormcaches__['templates'])
        self.render()
        self.view.arch = '<t t-name="test_shared_code"><span t-out="name"/></t>'
        # as the commit: new cache layers, and a new sequence for the workers
        with patch.dict(self.env.transaction.ormcaches__, templates=CacheLayer(LRU(1024))):
            self.signal()
            self.assertEqual(self.render(), '<span>World</span>')
        self.view.arch = '<t t-name="test_shared_code"><div t-out="name"/></t>'
        with patch.dict(self.env.transaction.ormcaches__, templates=CacheLayer(LRU(1024))):
            self.signal()
            self.assertEqual(self.render(), '<div>World</div>')
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_no_shared_memory(self):
        with patch.dict(shared_memory._shared, clear=True):
            self.render()
            self.cold_worker()
            self.render()
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_cache_not_shared(self):
        """ The shared memory has no mapping for the cache. """
        shm = {'stable': SharedMemory(1 << 20)}
        with patch.dict(shared_memory._shared, shm, clear=True):
            self.assertEqual(self.render(), '<div>World</div>')
            self.cold_worker()
            self.render()
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_values_of_a_writing_transaction(self):
        """ They stay in the cache layers of the transaction, not in the shared memory. """
        self.wrote = True
        self.render()
        self.assertFalse(self.wrote_shared())
        self.render()
        self.assertEqual(self.compiled, [self.view.id], "kept for the transaction")

    def test_not_found_template_is_marshallable(self):
        """ The error keeps its class (e.g. MissingError, see http_routing). """
        qweb = self.env['ir.qweb']
        code = qweb._compile_code(-1)
        self.assertIsNone(code[4])
        functions, def_name, _options, _code = qweb._IrQweb__load_code(deserialize(*serialize(code)), -1)
        with self.assertRaises(MissingError):
            functions[def_name](qweb, {}, {}, None)

    def test_render_without_registry(self):
        """ The rendering outside a registry does not use the shared memory. """
        def loader(template_name):
            return etree.fromstring('<p t-out="name"/>'), template_name
        self.assertEqual(str(ir_qweb.render('abc', {'name': 'World'}, loader)), '<p>World</p>')
        self.assertFalse(self.wrote_shared())

    def wrote_shared(self):
        return self.shm.written.value != 1 or self.code_shm.written.value != 1  # the positions of the rings

    def test_compiled_code_shared_once(self):
        """ The cache 'templates' shares the version and the info of the
        template only, its code is in the memo. """
        self.render()
        self.assertLess(self.shm.written.value - 1, 1024)
        self.assertGreater(self.code_shm.written.value - 1, 1024)

    def test_server_action_cannot_load_code(self):
        action_values = {'name': 'load', 'model_id': self.env.ref('base.model_res_partner').id, 'state': 'code'}
        with self.assertRaises((NameError, ValidationError)):
            self.env['ir.actions.server'].create({
                **action_values, 'code': "env['ir.qweb']._IrQweb__load_code(('', {}, 'x', None, None), 'x')",
            })
        action = self.env['ir.actions.server'].create({
            **action_values, 'code': "env['ir.qweb']._load_code(('', {}, 'x', ('builtins', 'ValueError', 'm', ''), None), 'x')",
        })
        with self.assertRaises(ValueError):  # AttributeError in safe_eval
            action.run()

    def test_shared_key_of_the_invalidating_signalings(self):
        """ The key of a value in the shared memory holds the sequences of all
        the signalings that invalidate its cache: a signaling of 'groups'
        invalidates the cache 'templates' (see _CACHES_BY_KEY). """
        qweb = self.env['ir.qweb']
        self.patch(self.env.transaction, '_wrote__', False)
        cache = ormcache('arg', cache='templates')
        cache(lambda self, arg: arg)
        key = cache.key(qweb, 'a')
        shared_key = cache.shared_key(qweb, key)
        self.assertIsNotNone(shared_key)
        caches = self.env.transaction._registry_caches__
        for name in ('templates', 'groups'):
            sequence, data = caches[name]
            with patch.dict(caches, {name: (sequence + 1, data)}):
                self.assertNotEqual(cache.shared_key(qweb, key), shared_key, f"signaling of {name!r}")
        sequence, data = caches['assets']
        with patch.dict(caches, {'assets': (sequence + 1, data)}):
            self.assertEqual(cache.shared_key(qweb, key), shared_key, "the signaling of 'assets' does not invalidate 'templates'")

    def test_not_shareable(self):
        """ A value that can not be shared, in a shared cache: an error, the
        method must use a cache that is not shared, or share=False. """
        qweb = self.env['ir.qweb']
        self.patch(self.env.transaction, '_wrote__', False)

        def method(self, arg):
            return (char for char in arg)
        cache = ormcache('arg', cache='templates')
        cache(method)
        with self.assertRaisesRegex(TypeError, "can not be shared"):
            cache.lookup(qweb, 'a')

        # the rollback of the savepoint of assertRaises marks the transaction as written
        self.patch(self.env.transaction, '_wrote__', False)
        cache = ormcache('arg', cache='templates', share=False)
        cache(lambda self, arg: Markup(arg))
        written = self.shm.written.value
        self.assertEqual(cache.lookup(qweb, 'b'), Markup('b'), "share=False: not shared")
        self.assertEqual(self.shm.written.value, written)

        cache = ormcache('arg', cache='templates.unshare')
        cache(lambda self, arg: Markup(arg))
        self.assertEqual(cache.lookup(qweb, 'a'), Markup('a'))
        self.assertIs(cache.lookup(qweb, 'a'), cache.lookup(qweb, 'a'))
