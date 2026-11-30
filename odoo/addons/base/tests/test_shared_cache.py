# Part of Odoo. See LICENSE file for full copyright and licensing details.
import mmap
import os
import struct
import sys
import unittest
import warnings
from functools import partial
from unittest.mock import patch

from lxml import etree
from markupsafe import Markup

from odoo.api import ormcache
from odoo.addons.base.models import ir_qweb
from odoo.exceptions import MissingError, ValidationError
from odoo.tests.common import BaseCase, TransactionCase
from odoo.tools.lru import LRU
from odoo.tools import atomic, shared_memory
from odoo.tools.atomic import AtomicInt, LockedInt
from odoo.tools.shared_memory import HASHTABLE_SLOT, SharedMemory, deserialize, serialize

HEADER = struct.Struct('=QQQ')  # written, slots, resized


def key(name):
    return ('db', (1,), name)


def get(shm, k):
    try:
        return shm.get__(k)
    except KeyError:
        return None


def slot_of(shm, k):
    """ The offset of the slot holding the key ``k``. """
    _k_bytes, k_hash = shm._hash(k)
    return next(
        slot for slot in shm._slots(k_hash, shm.slots.load())
        if HASHTABLE_SLOT.unpack_from(shm.buffer, slot)[0] == k_hash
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

    def test_resize(self):
        """ Small values: the hashtable grows once; the values of the old
        hashtable are recovered until the write position passes the size of
        both hashtables. """
        shm = SharedMemory(1 << 20)
        slots = shm.slots.load()
        i = 0
        while not shm.resized.load():
            shm.set__(key(i), i)
            i += 1
        before = [n for n in range(i - 1) if get(shm, key(n)) == n]
        new_slots, resized = shm.slots.load(), shm.resized.load()
        self.assertEqual(resized, slots, "the old hashtable is still read")
        self.assertGreater(new_slots, slots)
        self.assertGreater(len(before), (i - 1) * 0.9, "recovered from the old hashtable")

        n = i
        while shm.resized.load() != new_slots:  # the old hashtable is not read anymore
            shm.set__(key(('turn', n)), bytes(1000))
            n += 1
        self.assertLessEqual(n - i, (resized + new_slots) * HASHTABLE_SLOT.size // 1000 + 1)
        for m in range(10 * new_slots):
            shm.set__(key(('after', m)), m)
        found = sum(get(shm, key(('after', m))) == m for m in range(10 * new_slots - 1000, 10 * new_slots))
        self.assertGreater(found, 950)

    def test_damaged_value(self):
        """ A value being written or overwritten by another process is a miss. """
        shm = SharedMemory(1 << 20)
        a = key('a')
        shm.set__(a, b'value a')
        offset = shm.buffer.rfind(b'value a')
        shm.buffer[offset] = ord('V')
        self.assertIsNone(get(shm, a))
        shm.buffer[offset] = ord('v')
        self.assertEqual(shm.get__(a), b'value a')

    def test_forged_slot(self):
        """ The slots may be overwritten by values (e.g. after the hashtable
        grew over the ring): a slot forged with the public key hash, or the
        slot of another server (another secret), is a miss. """
        shm = SharedMemory(1 << 20)
        other = SharedMemory(1 << 20)
        a, b = key('a'), key('b')
        other.set__(b, b'payload')
        shm.set__(a, b'payload')
        s = slot_of(shm, a)
        _hash, length, pos, sign = HASHTABLE_SLOT.unpack_from(shm.buffer, s)
        HASHTABLE_SLOT.pack_into(shm.buffer, s, shm._hash(b)[1], length, pos, sign)
        for s in shm._slots(shm._hash(b)[1], shm.slots.load()):
            shm.buffer[s:s + HASHTABLE_SLOT.size] = other.buffer[slot_of(other, b):slot_of(other, b) + HASHTABLE_SLOT.size]
        self.assertIsNone(get(shm, b))

    def test_length_out_of_bounds(self):
        """ A length that cannot be the one of a value is a miss, without copying. """
        shm = SharedMemory(1 << 20)
        a = key('a')
        shm.set__(a, b'value a')
        s = slot_of(shm, a)
        k_hash, _length, pos, sign = HASHTABLE_SLOT.unpack_from(shm.buffer, s)
        HASHTABLE_SLOT.pack_into(shm.buffer, s, k_hash, 200_000, pos, sign)  # more than 10 % of the ring
        with patch.object(SharedMemory, 'sign__', side_effect=AssertionError("copied and hashed")):
            self.assertIsNone(get(shm, a))

    def test_not_shareable(self):
        shm = SharedMemory(1 << 20)
        with self.assertRaises(TypeError):
            shm.set__(key(object()), 1)
        with self.assertRaises(TypeError):
            shm.get__(key(object()))
        with self.assertRaises(TypeError):
            shm.set__(key('a'), (i for i in ()))  # a generator

    def test_shared_with_forked_processes(self):
        shm = SharedMemory(1 << 20)
        k = key('child')
        self.assertEqual(run_forked(lambda: shm.set__(k, b'from child') or 0), [0])
        self.assertEqual(run_forked(lambda: 0 if shm.get__(k) == b'from child' else 1), [0])
        self.assertEqual(shm.get__(k), b'from child')

    def test_code_object(self):
        """ Code objects are pickled with marshal, at any depth. """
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

    def test_report(self):
        shm = SharedMemory(1 << 20)
        shm.set__(key('a'), b'value a')
        self.assertEqual(shm.report(), "819 slots, ring 0/0 MB")


class RacingInt:
    """ An atomic integer of the header, modified by "another process" just
    before the next compare-and-swap of this one. """

    def __init__(self, atomic, other_process):
        self.atomic = atomic
        self.other_process = other_process

    def load(self):
        return self.atomic.load()

    def store(self, value):
        self.atomic.store(value)

    def compare_exchange(self, expected, desired):
        if self.other_process:
            self.other_process, other_process = None, self.other_process
            other_process(self.atomic)
        return self.atomic.compare_exchange(expected, desired)


class TestSharedMemoryAtomic(BaseCase):
    """ The header of the shared memory: atomic integers (see odoo.tools.atomic). """

    def test_header(self):
        shm = SharedMemory(1 << 20)
        self.assertIsInstance(shm.written, AtomicInt)
        self.assertEqual(HEADER.unpack_from(shm.buffer), (1, 819, 0), "written, slots, resized")
        shm.set__(key('a'), b'value a')
        length = len(serialize(b'value a'))
        self.assertEqual(HEADER.unpack_from(shm.buffer), (1 + length, 819, 0), "in the mapping itself")

    def test_atomic_int(self):
        for cls in {AtomicInt, LockedInt}:
            with self.subTest(cls=cls.__name__):
                buffer = mmap.mmap(-1, 64)
                value = cls(buffer, 8)
                self.assertEqual(value.load(), 0)
                value.store(5)
                self.assertEqual(int.from_bytes(buffer[8:16], sys.byteorder), 5, "at its offset")
                self.assertEqual(value.fetch_add(3), 5)
                self.assertEqual(value.load(), 8)
                self.assertEqual(value.compare_exchange(7, 1), 8, "not the expected value: unchanged")
                self.assertEqual(value.load(), 8)
                self.assertEqual(value.compare_exchange(8, 1), 8)
                self.assertEqual(value.load(), 1)
                value.store(2 ** 64 - 1)
                self.assertEqual(value.fetch_add(1), 2 ** 64 - 1)
                self.assertEqual(value.load(), 0, "unsigned 64-bit")

    @unittest.skipIf(atomic._libatomic is None, "no libatomic")
    def test_atomic_int_aligned(self):
        with self.assertRaises(ValueError):
            AtomicInt(mmap.mmap(-1, 64), 4)

    def test_atomic_int_forked(self):
        """ No lost update between the forked processes. """
        for cls in {AtomicInt, LockedInt}:
            with self.subTest(cls=cls.__name__):
                value = cls(mmap.mmap(-1, 64), 0)

                def add():
                    for _i in range(5000):
                        value.fetch_add(1)
                    return 0

                self.assertEqual(run_forked(add, add, add, add), [0, 0, 0, 0])
                self.assertEqual(value.load(), 20_000)

    def test_reservation_retry(self):
        """ Another process reserved bytes of the ring meanwhile: the value
        goes after them. """
        shm = SharedMemory(1 << 20)
        self.patch(shm, 'written', RacingInt(shm.written, lambda written: written.fetch_add(1000)))
        a = key('a')
        shm.set__(a, b'value a')
        length = len(serialize(b'value a'))
        self.assertEqual(shm.written.load(), 1 + 1000 + length)
        self.assertEqual(HASHTABLE_SLOT.unpack_from(shm.buffer, slot_of(shm, a))[2], 1001, "pos")
        self.assertEqual(shm.get__(a), b'value a')

    def test_reservation_next_turn(self):
        """ No room left at the end of the ring: the reservation skips it. """
        shm = SharedMemory(1 << 20)
        slots = shm.slots.load()
        shm.resized.store(slots)  # already resized
        ring_size = shm._ring_size(slots)
        shm.written.store(2 * ring_size - 5)
        a = key('a')
        shm.set__(a, b'value a')
        self.assertEqual(shm.written.load(), 2 * ring_size + len(serialize(b'value a')))
        self.assertEqual(shm.get__(a), b'value a')

    def test_concurrent_writers(self):
        """ The processes writing at the same time reserve distinct bytes. """
        with patch('odoo.tools.shared_memory.DEFAULT_HASHTABLE_RATIO', 0.2):
            shm = SharedMemory(16 << 20)  # ~2 % of the slots used: no collision
        shm.resized.store(shm.slots.load())  # no resizing
        values = {key((p, i)): bytes([i % 256]) * (50 + i) for p in range(4) for i in range(300)}

        def write(p):
            for i in range(300):
                shm.set__(key((p, i)), values[key((p, i))])
            return 0

        self.assertEqual(run_forked(*(partial(write, p) for p in range(4))), [0, 0, 0, 0])
        self.assertEqual(shm.written.load(), 1 + sum(len(serialize(v)) for v in values.values()))
        self.assertEqual({k: get(shm, k) for k in values}, values)

    def test_single_resizer(self):
        """ The processes resizing at the same time: a single one does. """
        shm = SharedMemory(1 << 20)
        for i in range(100):
            shm.set__(key(i), i)
        slots = shm.slots.load()

        def resize():
            with patch.object(shared_memory._logger, 'info') as info:
                shm._resize_hashtable()
            return info.call_count

        self.assertEqual(sum(run_forked(resize, resize, resize, resize)), 1)
        self.assertEqual(shm.resized.load(), slots)
        self.assertGreater(shm.slots.load(), slots)

    def test_resized_by_another_process(self):
        """ Another process resized between the check and the compare-and-swap:
        the hashtable is left as it is. """
        shm = SharedMemory(1 << 20)
        for i in range(100):
            shm.set__(key(i), i)
        slots = shm.slots.load()
        self.patch(shm, 'resized', RacingInt(shm.resized, lambda resized: resized.store(slots)))
        with self.assertNoLogs(shared_memory._logger, 'INFO'):
            shm._resize_hashtable()
        self.assertEqual(shm.slots.load(), slots)
        self.assertEqual([get(shm, key(i)) for i in range(100)], list(range(100)))

    def test_locked_int_fallback(self):
        """ Without libatomic: the lock of the header is inherited by the forked processes. """
        with patch('odoo.tools.shared_memory.AtomicInt', LockedInt):
            shm = SharedMemory(1 << 20)
        self.assertIsInstance(shm.written, LockedInt)
        k = key('child')
        self.assertEqual(run_forked(lambda: shm.set__(k, b'from child') or 0), [0])
        self.assertEqual(shm.get__(k), b'from child')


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

    def test_not_found_template_is_picklable(self):
        """ The error keeps its class (e.g. MissingError, see http_routing). """
        qweb = self.env['ir.qweb']
        code = qweb._compile_code(-1)
        self.assertIsNone(code[4])
        functions, def_name, _options, _code = qweb._IrQweb__load_code(deserialize(serialize(code)), -1)
        with self.assertRaises(MissingError):
            functions[def_name](qweb, {}, {}, None)

    def test_render_without_registry(self):
        """ The rendering outside a registry does not use the shared memory. """
        def loader(template_name):
            return etree.fromstring('<p t-out="name"/>'), template_name
        self.assertEqual(str(ir_qweb.render('abc', {'name': 'World'}, loader)), '<p>World</p>')
        self.assertFalse(self.wrote_shared())

    def wrote_shared(self):
        return self.shm.written.load() != 1 or self.code_shm.written.load() != 1  # the positions of the rings

    def test_compiled_code_shared_once(self):
        """ The cache 'templates' shares the version and the info of the
        template only, its code is in the memo. """
        self.render()
        self.assertLess(self.shm.written.load() - 1, 1024)
        self.assertGreater(self.code_shm.written.load() - 1, 1024)

    def test_server_action_cannot_load_code(self):
        action_values = {'name': 'load', 'model_id': self.env.ref('base.model_res_partner').id, 'state': 'code'}
        with self.assertRaises((NameError, ValidationError)):
            self.env['ir.actions.server'].create({
                **action_values, 'code': "env['ir.qweb']._IrQweb__load_code(('', {}, 'x', None, None), 'x')",
            })
        action = self.env['ir.actions.server'].create({
            **action_values, 'code': "env['ir.qweb']._load_code(('', {}, 'x', ('ValueError', 'm', ''), None), 'x')",
        })
        with self.assertRaises(ValueError):  # AttributeError in safe_eval
            action.run()

    def test_not_shareable(self):
        """ Unpicklable value or unstable key in a shared cache: an error,
        the method must use a cache that is not shared. """
        qweb = self.env['ir.qweb']
        self.patch(self.env.transaction, '_wrote__', False)

        def method(self, arg):
            return (char for char in arg)
        cache = ormcache('arg', cache='templates')
        cache(method)
        with self.assertRaisesRegex(TypeError, "not picklable"):
            cache.lookup(qweb, 'a')

        # the rollback of the savepoint of assertRaises marks the transaction as written
        self.patch(self.env.transaction, '_wrote__', False)
        cache = ormcache('arg', cache='templates')
        cache(lambda self, arg: 1)
        with self.assertRaisesRegex(TypeError, "not stable between processes"):
            cache.lookup(qweb, object())

        cache = ormcache('arg', cache='templates.unshare')
        cache(lambda self, arg: Markup(arg))
        self.assertEqual(cache.lookup(qweb, 'a'), Markup('a'))
        self.assertIs(cache.lookup(qweb, 'a'), cache.lookup(qweb, 'a'))
