# Part of Odoo. See LICENSE file for full copyright and licensing details.
import pickle
from collections import OrderedDict, defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from lxml import etree
from markupsafe import Markup

from odoo import api
from odoo.api import SUPERUSER_ID, ormcache, sharedcache
from odoo.addons.base.models import ir_qweb
from odoo.exceptions import MissingError, ValidationError
from odoo.modules.registry import Registry
from odoo.tests import tagged
from odoo.tests.common import BaseCase, get_db_name
from odoo.tools.misc import OrderedSet, frozendict
from odoo.tools.translate import StoredTranslations
from odoo.tools import shared_memory
from odoo.tools.shared_memory import SharedMemory, deserialize

ARCH_DIV = '<t t-name="test_shared_code"><div t-out="name"/></t>'
ARCH_SPAN = '<t t-name="test_shared_code"><span t-out="name"/></t>'


def key(name):
    return ('db', (1,), name)


def get(shm, k):
    try:
        return shm.get__(k)
    except KeyError:
        return None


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

    def test_successive_fills(self):
        """ The cache filled completely, again and again, with values of
        various sizes, the keys written again with other values: a lookup
        returns the last value written for the key, or misses; the latest
        values are found; the other caches are untouched. """
        shm = SharedMemory(1 << 20)
        other = SharedMemory(1 << 20)
        other.set__(key('kept'), b'value')
        last = {}  # the last value written for each key
        for fill, size in enumerate([20_000, 50, 3000, 900, 20_000, 10, 300]):
            count = min(3 * shm.size // (size + 50), 30_000)  # a few times the size of the cache
            for i in range(count):
                last[key(i)] = value = (fill, bytes([(fill * 7 + i) % 256]) * size)
                shm.set__(key(i), value)
            found = {k: v for k in last if (v := get(shm, k)) is not None}
            self.assertEqual(found, {k: last[k] for k in found}, f"fill {fill}: no other value")
            for i in range(count - 10, count):
                self.assertEqual(shm.get__(key(i)), last[key(i)], f"fill {fill}: the latest values are found")
        self.assertEqual(other.get__(key('kept')), b'value', "the other caches are untouched")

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
            shm.set__(key('a'), defaultdict(OrderedDict))  # collections.OrderedDict
        with self.assertRaises(TypeError):
            shm.set__(key('a'), (OrderedSet(), OrderedDict()))  # at any depth
        self.assertIsNone(get(shm, key('a')))
        with self.assertRaisesRegex(TypeError, "not stable between processes"):
            shm.set__(key(object()), 1)  # a key with an address

    def test_marshalled_values(self):
        """ The values that marshal supports, with their types. """
        shm = SharedMemory(1 << 20)
        values = {
            'dict': {'a': (1, 'b'), ('x', 2): None},
            'builtins': ({1}, frozenset({2}), 1.5, 10 ** 30, 1j, [{'a': (1,)}], True, Ellipsis),
            'bytes': b'raw',
            'str': 'value',
        }
        for name, value in values.items():
            shm.set__(key(name), value)
        for name, value in values.items():
            self.assertEqual(shm.get__(key(name)), value)
        self.assertEqual([type(v) for v in shm.get__(key('builtins'))], [type(v) for v in values['builtins']], "same types")
        self.assertIs(shm.get__(key('builtins'))[-1], ..., "a singleton, e.g. INVALID_VALUE of ir.config_parameter")

    def test_pickled_values(self):
        """ The values that marshal does not support are pickled. """
        shm = SharedMemory(1 << 20)
        values = {
            'frozendict': frozendict(a=frozendict(b=(1, 2)), c=[OrderedSet(['x'])]),
            'OrderedSet': OrderedSet([3, 1, 2]),
            'builtins': ({1}, frozenset({2}), 1.5, 10 ** 30, [{'a': (1,)}], defaultdict(dict, a={1: 2}), OrderedSet()),
            'factories': (defaultdict(int, a=1), defaultdict(list), range(3), slice(1, 2), 1j, bytearray(b'x'), OrderedSet()),
            'fields': (Decimal('0.01'), date(2026, 12, 23), datetime(2026, 12, 23, 12), Markup('<b>a</b>'),
                       StoredTranslations({'en_US': 'a', 'fr_FR': 'b'})),
        }
        for name, value in values.items():
            shm.set__(key(name), value)
        for name, value in values.items():
            self.assertEqual(shm.get__(key(name)), value)
        self.assertIsInstance(shm.get__(key('frozendict'))['a'], type(frozendict()), "still a frozendict")
        self.assertIsInstance(shm.get__(key('OrderedSet')), OrderedSet)
        self.assertEqual([type(v) for v in shm.get__(key('fields'))], [type(v) for v in values['fields']], "same types")

    def test_forged_pickle(self):
        """ A pickled value that loads another global: an error, without
        loading the global. """
        with patch('os.system') as system, self.assertRaisesRegex(pickle.UnpicklingError, "cannot be unpickled"):
            deserialize(shared_memory.PICKLE, b"cos\nsystem\n(S'echo forged'\ntR.")
        system.assert_not_called()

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

    def test_size(self):
        """ The size of the mapping is a multiple of 64 bytes, at least 64 KB. """
        with self.assertRaises(ValueError):
            SharedMemory((1 << 20) + 32)
        with self.assertRaises(ValueError):
            SharedMemory(32 * 1024)
        self.assertEqual(SharedMemory((1 << 20) + 64).size, (1 << 20) + 64)


@tagged('post_install', '-at_install')
class TestSharedOrmcache(BaseCase):
    """ The ormcache values shared by the workers, through real transactions:
    each one starts from the caches of the registry, and its commit signals
    its invalidations to the other workers. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.registry = Registry(get_db_name())
        with cls.transaction() as env:
            cls.view_id = env['ir.ui.view'].create({
                'name': 'test shared code',
                'type': 'qweb',
                'arch': ARCH_DIV,
            }).id
        cls.addClassCleanup(cls.unlink_view)

    @classmethod
    def unlink_view(cls):
        with cls.transaction() as env:
            env['ir.ui.view'].browse(cls.view_id).unlink()

    @classmethod
    @contextmanager
    def transaction(cls):
        """ A transaction of a worker, committed at the end. """
        with cls.registry.cursor() as cr:
            yield api.Environment(cr, SUPERUSER_ID, {})

    @contextmanager
    def rolled_back(self):
        """ A transaction of a worker, rolled back at the end. """
        with self.transaction() as env:
            try:
                yield env
            finally:
                env.cr.rollback()

    def setUp(self):
        super().setUp()
        self.startPatcher(patch.dict(shared_memory._shared, {
            'templates': SharedMemory(1 << 20),
            'templates.code': SharedMemory(4 << 20),
        }, clear=True))
        self.addCleanup(self.set_arch, ARCH_DIV)
        self.cold_worker()

        # a cached method that counts its computations
        computed = self.computed = []

        def method(self, arg):
            computed.append(arg)
            return f'value {arg}'
        self.cache = sharedcache('arg', cache='templates')
        self.cache(method)

    def lookup(self, env=None):
        if env is None:
            with self.transaction() as env:
                return self.lookup(env)
        return self.cache.lookup(env['ir.qweb'], 'a')

    def render(self, view_id=None):
        with self.transaction() as env:
            return str(env['ir.qweb']._render(view_id or self.view_id, {'name': 'World'}))

    def cold_worker(self):
        """ Another worker: the caches of the registry are empty. """
        for name in ('templates', 'templates.code'):
            self.registry.registry_caches__[name][1].clear()

    def invalidate(self, name):
        """ A transaction that invalidates the caches of ``name``, committed. """
        with self.transaction() as env:
            env.transaction.invalidate_ormcache(name)

    def set_arch(self, arch):
        with self.transaction() as env:
            env['ir.ui.view'].browse(self.view_id).arch = arch

    def write(self, env):
        """ A write unrelated to the cache, in the database. """
        env.user.partner_id.comment = 'wrote'
        env.flush_all()

    def test_cold_worker(self):
        """ A worker reads the values computed by another one. """
        self.assertEqual(self.lookup(), 'value a')
        self.cold_worker()
        self.assertEqual(self.lookup(), 'value a')
        self.assertEqual(self.computed, ['a'])

    def test_invalidation(self):
        """ A committed invalidation of the cache, or of a cache it depends
        on ('groups' for 'templates'), recomputes the values in every worker;
        another one does not. """
        self.lookup()
        for name in ('templates', 'groups', 'assets'):
            self.invalidate(name)
            self.cold_worker()
            self.lookup()
        self.assertEqual(self.computed, ['a', 'a', 'a'], "recomputed after 'templates' and 'groups', not 'assets'")

    def test_transaction_that_wrote(self):
        """ The values of a transaction that wrote may depend on its writes:
        it neither shares them, nor reads the shared ones. """
        with self.rolled_back() as env:
            self.write(env)
            self.lookup(env)
        self.cold_worker()
        self.lookup()
        self.cold_worker()
        with self.rolled_back() as env:
            self.write(env)
            self.lookup(env)
        self.assertEqual(self.computed, ['a', 'a', 'a'])

    def test_no_shared_memory(self):
        with patch.dict(shared_memory._shared, clear=True):
            self.lookup()
            self.cold_worker()
            self.lookup()
        self.assertEqual(self.computed, ['a', 'a'])

    def test_ormcache_not_shared(self):
        """ A plain ormcache on a cache with shared memory keeps its values
        in the process. """
        computed = []

        def method(self, arg):
            computed.append(arg)
            return timedelta(days=len(arg))  # not serializable: fine, not shared
        cache = ormcache('arg', cache='templates')
        cache(method)
        with self.transaction() as env:
            cache.lookup(env['ir.qweb'], 'a')
        self.cold_worker()
        with self.transaction() as env:
            self.assertEqual(cache.lookup(env['ir.qweb'], 'a'), timedelta(days=1))
        self.assertEqual(computed, ['a', 'a'])

    def test_not_in_registry(self):
        """ The shared values stay in the transaction, through its savepoints,
        not in the caches of the registry; without shared memory, they do. """
        def registry_keys():
            return [k for k in self.registry.registry_caches__['templates'][1].snapshot if k[1] is self.cache.method]

        with self.transaction() as env:
            with env.cr.savepoint():
                self.lookup(env)
            self.assertEqual(self.lookup(env), 'value a')
        self.assertEqual(self.computed, ['a'], "kept through the savepoint")
        self.assertEqual(registry_keys(), [])
        self.lookup()
        self.assertEqual(self.computed, ['a'], "read from the shared memory")

        with patch.dict(shared_memory._shared, clear=True):
            self.lookup()
        self.assertEqual(len(registry_keys()), 1)

    def test_not_serializable(self):
        """ A value that cannot be shared is an error, even when it would not
        be shared (e.g. in a transaction that wrote). """
        def method(self, arg):
            return timedelta(days=1)
        cache = sharedcache('arg', cache='templates')
        cache(method)
        with self.rolled_back() as env, self.assertRaisesRegex(TypeError, "cannot be serialized"):
            cache.lookup(env['ir.qweb'], 'a')
        with self.rolled_back() as env, self.assertRaisesRegex(TypeError, "cannot be serialized"):
            self.write(env)
            cache.lookup(env['ir.qweb'], 'a')

    def test_no_shared_cache(self):
        """ A sharedcache needs a cache with shared memory, routing is never shared. """
        with self.assertRaisesRegex(AssertionError, "no shared memory for cache 'routing'"):
            sharedcache('arg', cache='routing')

    def test_template_changed(self):
        """ The shared code of a template follows its changes. """
        self.assertEqual(self.render(), '<div>World</div>')
        self.cold_worker()
        self.assertEqual(self.render(), '<div>World</div>')
        self.set_arch(ARCH_SPAN)
        self.cold_worker()
        self.assertEqual(self.render(), '<span>World</span>')

    def test_missing_template(self):
        """ The error keeps its class in another worker (e.g. MissingError, see http_routing). """
        with self.assertRaises(MissingError):
            self.render(-1)
        self.cold_worker()
        with self.assertRaises(MissingError):
            self.render(-1)

    def test_render_without_registry(self):
        def loader(template_name):
            return etree.fromstring('<p t-out="name"/>'), template_name
        self.assertEqual(str(ir_qweb.render('abc', {'name': 'World'}, loader)), '<p>World</p>')

    def test_server_action_cannot_load_code(self):
        with self.rolled_back() as env:
            action_values = {'name': 'load', 'model_id': env.ref('base.model_res_partner').id, 'state': 'code'}
            with self.assertRaises((NameError, ValidationError)):
                env['ir.actions.server'].create({
                    **action_values, 'code': "env['ir.qweb']._IrQweb__load_code(('', {}, 'x', None, None), 'x')",
                })
            action = env['ir.actions.server'].create({
                **action_values, 'code': "env['ir.qweb']._load_code(('', {}, 'x', ('builtins', 'ValueError', 'm', ''), None), 'x')",
            })
            with self.assertRaises(ValueError):  # AttributeError in safe_eval
                action.run()
