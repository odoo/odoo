# Part of Odoo. See LICENSE file for full copyright and licensing details.
import marshal
import os
import warnings
from unittest.mock import patch

from lxml import etree
from markupsafe import Markup

from odoo.orm import cache as orm_cache
from odoo.orm.cache import get_cache_key_counter, ormcache
from odoo.addons.base.models import ir_qweb
from odoo.exceptions import MissingError, ValidationError
from odoo.tests.common import BaseCase, TransactionCase
from odoo.tools.lru import LRU
from odoo.tools.shared_memory import SharedMemory, entry_key

VALUE = 20_000  # 5 pages of 4 KB: evictions start after ~37 entries in a map of 1 MB


class TestSharedMemory(BaseCase):

    def shm(self, sizes=None):
        shm = SharedMemory(sizes or {'test': 1 << 20})
        self.addCleanup(shm.close)
        return shm

    def count(self, shm, name='test'):
        return shm.env(name).stat()['entries']

    def fill(self, shm, keys, name='test'):
        for key in keys:
            shm.set(name, key, bytes(VALUE))

    def test_get_set(self):
        shm = self.shm()
        a, b, c = (entry_key('db', (1,), x) for x in 'abc')
        self.assertIsNone(shm.get('test', a))
        shm.set('test', a, b'value a')
        shm.set('test', b, b'')
        self.assertEqual(shm.get('test', a), b'value a')
        self.assertEqual(shm.get('test', b), b'')
        shm.set('test', a, b'other')
        self.assertEqual(shm.get('test', a), b'value a', "values are never replaced")
        shm.set('test', c, bytes(1 << 17))  # more than 10 %: ignored
        self.assertIsNone(shm.get('test', c))
        self.assertEqual(self.count(shm), 2)

    def test_key_order(self):
        """ The keys are sorted by database, then by state like the tuples. """
        keys = [entry_key(db, seq, 'x') for db, seq in [
            ('db', (1, 255)), ('db', (2, 0)), ('db', (256, 0)), ('db2', (0, 0)),
        ]]
        self.assertEqual(sorted(keys), keys)

    def test_old_states_removed(self):
        shm = self.shm()
        old = [entry_key('db', (1, 5), x) for x in 'ab']
        other = entry_key('db2', (1, 1), 'a')
        new = entry_key('db', (2, 5), 'a')
        for key in [*old, other, new]:
            shm.set('test', key, b'value')
        self.assertEqual([shm.get('test', key) for key in old], [None, None], "the new state removes the old one")
        self.assertEqual(shm.get('test', other), b'value', "the other databases are kept")
        self.assertEqual(shm.get('test', new), b'value')
        shm.set('test', old[0], b'value')
        self.assertIsNone(shm.get('test', old[0]), "a process that did not see the signaling writes nothing")
        self.assertEqual(self.count(shm), 2)

    def test_evict_other_databases(self):
        shm = self.shm({'test': 2 << 20})  # evictions after 16 entries
        others = [entry_key(db, (1,), str(i)) for db in ('a', 'b', 'c') for i in range(20)]
        self.fill(shm, others)
        mine = [entry_key('z', (1,), str(i)) for i in range(30)]
        with self.assertLogs('odoo.tools.shared_memory', 'INFO') as logs:
            self.fill(shm, mine)
        self.assertRegex(logs.output[0], r"^INFO:.*evicted [1-3] databases and 0 entries of 'z'")
        self.assertNotIn("emptied", str(logs.output))
        self.assertEqual([shm.get('test', key) is not None for key in mine], [True] * 30)
        kept = [shm.get('test', key) is not None for key in others]
        for i in range(0, 60, 20):
            self.assertIn(kept[i:i + 20], ([True] * 20, [False] * 20), "whole databases are evicted")
        self.assertLess(sum(kept), 60)

    def test_evict_entries_of_the_only_database(self):
        shm = self.shm({'test': 1 << 20, 'other': 1 << 20})
        shm.set('other', entry_key('db', (1,), 'kept'), b'value')
        keys = [entry_key('db', (1,), str(i)) for i in range(100)]
        with self.assertLogs('odoo.tools.shared_memory', 'WARNING') as logs:
            self.fill(shm, keys)
        self.assertIn("too small", logs.output[0])
        self.assertNotIn("emptied", str(logs.output))
        self.assertLess(self.count(shm), 40)
        self.assertGreater(self.count(shm), 25, "only a part is evicted")
        self.assertIsNotNone(shm.get('test', keys[-1]))
        self.assertEqual(shm.get('other', entry_key('db', (1,), 'kept')), b'value', "the other caches are untouched")

    def test_directory(self):
        shm = self.shm()
        shm.set('test', entry_key('db', (1,), 'a'), b'value a')
        self.assertTrue(os.path.basename(shm.path).startswith(f'odoo-shared-{os.getpid()}-'))
        self.assertTrue(os.path.isdir(os.path.join(shm.path, 'test')), "one environment per cache")
        shm.close()
        self.assertFalse(os.path.exists(shm.path), "removed by the process that created it")

    def test_shared_with_forked_processes(self):
        """ The processes forked after the creation share it (the parent does
        not open it before forking, like the prefork server). """
        shm = self.shm()

        def run(function):
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', DeprecationWarning)  # multi-threaded process
                pid = os.fork()
            if not pid:
                os._exit(0 if function() else 1)
            _pid, status = os.waitpid(pid, 0)
            return os.waitstatus_to_exitcode(status)

        key = entry_key('db', (1,), 'child')
        self.assertEqual(run(lambda: shm.set('test', key, b'from child') or True), 0)
        self.assertEqual(run(lambda: shm.get('test', key) == b'from child'), 0)
        self.assertEqual(shm.get('test', key), b'from child')

    def test_report(self):
        shm = self.shm()
        shm.set('test', entry_key('db', (1,), 'a'), b'value a')
        self.assertRegex(shm.report()[0], r"^test: 1 entries, \d+/1 MB$")

    def test_unknown_cache(self):
        with self.assertRaises(ValueError):
            ormcache('x', cache='unknown', shared=True)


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
        self.shm = SharedMemory({'templates': 4 << 20})
        self.addCleanup(self.shm.close)
        self.startPatcher(patch('odoo.orm.cache.get_shared_memory', lambda: self.shm))
        # as if the creation of the view was committed: the cache of the worker
        # is not invalidated by the transaction
        cache, _key, _counter = get_cache_key_counter(self.env['ir.qweb']._generate_code_cached, self.view.id)
        while hasattr(cache, 'parent'):
            if cache.parent is None:
                self.patch(cache, 'parent', LRU(1024))
            cache = cache.parent
        self.patch(self.env.registry, '_ormcache_shared__', {})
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
        cache, _key, _counter = get_cache_key_counter(self.env['ir.qweb']._generate_code_cached, self.view.id)
        while hasattr(cache, 'parent'):
            cache.data.clear()
            cache = cache.parent
        cache.clear()
        self.env.registry._ormcache_shared__.clear()
        self.env.cr.cache.pop('_ormcache_shared', None)

    def render(self):
        # as a transaction that did not write (unless self.wrote)
        with patch.object(self.env.transaction, '_wrote__', self.wrote):
            return str(self.env['ir.qweb']._render(self.view.id, {'name': 'World'}))

    def signal(self):
        """ Another state of the database: the 'templates' cache was invalidated
        by another worker. """
        registry_caches = dict(self.env.transaction._registry_caches__)
        seq, data = registry_caches['templates']
        registry_caches['templates'] = (seq + 1, data)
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

    def test_signaling_changes_the_key(self):
        self.render()
        self.cold_worker()
        self.signal()
        self.render()
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_no_shared_memory(self):
        with patch('odoo.orm.cache.get_shared_memory', lambda: None):
            self.render()
            self.cold_worker()
            self.render()
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_cache_not_shared(self):
        """ The shared memory has no table for the cache (size 0). """
        shm = SharedMemory({'stable': 1 << 20})
        self.addCleanup(shm.close)
        with patch('odoo.orm.cache.get_shared_memory', lambda: shm):
            self.assertEqual(self.render(), '<div>World</div>')
            self.cold_worker()
            self.render()
        self.assertEqual(self.compiled, [self.view.id, self.view.id])

    def test_registry_lru(self):
        """ A small LRU per registry in front of the shared memory. """
        self.patch(orm_cache, 'SHARED_LRU_SIZE', 2)
        self.patch(self.env.transaction, '_wrote__', False)
        calls = []

        def method(self, arg):
            calls.append(arg)
            return arg
        lookup = ormcache('arg', cache='templates', shared=True)(method)
        qweb = self.env['ir.qweb']
        self.assertEqual([lookup(qweb, arg) for arg in (1, 2, 1, 3, 1, 2)], [1, 2, 1, 3, 1, 2])
        self.assertEqual(calls, [1, 2, 3], "2 is out of the LRU: it comes from the shared memory")
        self.assertEqual(len(self.env.registry._ormcache_shared__[method]), 2)

    def test_values_of_a_writing_transaction(self):
        """ They stay in the transaction (like CacheLayer). """
        self.wrote = True
        self.render()
        self.assertFalse(self.env.registry._ormcache_shared__[self.method()], "not in the LRU of the registry")
        self.render()
        self.assertEqual(self.compiled, [self.view.id], "kept for the transaction")

    def method(self):
        return type(self.env['ir.qweb'])._generate_code_cached.__cache__.method

    def test_loaded_once_per_code_object(self):
        qweb = self.env['ir.qweb']
        code = qweb._compile_code(self.view.id)
        self.assertIs(qweb._IrQweb__load_code(code, 'x')[0], qweb._IrQweb__load_code(code, 'x')[0])
        copy = marshal.loads(marshal.dumps(code))
        self.assertIsNot(qweb._IrQweb__load_code(copy, 'x')[0], qweb._IrQweb__load_code(code, 'x')[0])
        key = id(copy[4])
        self.assertIn(key, ir_qweb._LOADED_CODE)
        del copy
        self.assertNotIn(key, ir_qweb._LOADED_CODE, "forgotten with the code object")

    def test_not_found_template_is_marshallable(self):
        qweb = self.env['ir.qweb']
        code = qweb._compile_code(-1)
        self.assertIsNone(code[4])
        functions, def_name, _options, _code = qweb._IrQweb__load_code(marshal.loads(marshal.dumps(code)), -1)
        with self.assertRaises(Exception) as shared:
            functions[def_name](qweb, {}, {}, None)
        with self.assertRaises(Exception) as local:
            qweb._IrQweb__load_code(code, -1)[0][def_name](qweb, {}, {}, None)
        self.assertIs(type(shared.exception), type(local.exception))
        self.assertNotEqual(type(shared.exception), Exception)

    def test_render_without_registry(self):
        """ The rendering outside a registry does not use the shared memory. """
        def loader(template_name):
            return etree.fromstring('<p t-out="name"/>'), template_name
        self.assertEqual(str(ir_qweb.render('abc', {'name': 'World'}, loader)), '<p>World</p>')
        self.assertEqual(self.count_shared(), 0)

    def count_shared(self):
        return self.shm.env('templates').stat()['entries']

    def test_error_class_by_name(self):
        """ The class of an error is one of the known exceptions, never a name
        resolved from the data (which a process may have written). """
        qweb = self.env['ir.qweb']
        for name in ('posix:system', 'system', 'Exception', 'ConcurrencyError'):
            code = ('', {}, 'not_found_template', (name, 'echo', ''), None)
            functions, def_name, _options, _code = qweb._IrQweb__load_code(code, 'x')
            with self.assertRaises(ValueError):
                functions[def_name](qweb, {}, {}, None)
        code = ('', {}, 'not_found_template', ('MissingError', 'missing', ''), None)
        functions, def_name, _options, _code = qweb._IrQweb__load_code(code, 'x')
        with self.assertRaises(MissingError):
            functions[def_name](qweb, {}, {}, None)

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
        """ Unmarshallable value or unstable key: an error of the developer. """
        qweb = self.env['ir.qweb']
        self.patch(self.env.transaction, '_wrote__', False)

        def method(self, arg):
            return Markup(arg)
        cache = ormcache('arg', cache='templates', shared=True)
        cache(method)
        with self.assertRaisesRegex(ValueError, "unmarshallable"):
            cache.lookup(qweb, 'a')

        cache = ormcache('arg', cache='templates', shared=True)
        cache(lambda self, arg: 1)
        with self.assertRaisesRegex(ValueError, "not stable between processes"):
            cache.lookup(qweb, object())
