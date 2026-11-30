# Part of Odoo. See LICENSE file for full copyright and licensing details.
import os
import warnings
from unittest.mock import patch

from markupsafe import Markup

from odoo.orm.cache import get_cache_key_counter, ormcache_shared
from odoo.tests.common import BaseCase, TransactionCase
from odoo.tools.lru import LRU
from odoo.tools.shared_memory import SharedMemory

VALUE = 90_000  # 22 pages of 4 KB: about 10 entries fit in a map of 1 MB


class TestSharedMemory(BaseCase):

    def shm(self, sizes=None):
        shm = SharedMemory(sizes or {'test': 1 << 20})
        self.addCleanup(shm.close)
        return shm

    def count(self, shm, name='test'):
        return shm.env(name).stat()['entries']

    def test_get_set(self):
        shm = self.shm()
        self.assertIsNone(shm.get('test', b'a'))
        shm.set('test', b'a', b'value a')
        shm.set('test', b'b', b'')
        self.assertEqual(shm.get('test', b'a'), b'value a')
        self.assertEqual(shm.get('test', b'b'), b'')
        shm.set('test', b'a', b'other')
        self.assertEqual(shm.get('test', b'a'), b'value a', "values are never replaced")
        shm.set('test', b'c', bytes(1 << 17))  # more than 10 %: ignored
        self.assertIsNone(shm.get('test', b'c'))
        self.assertEqual(self.count(shm), 2)

    def test_directory(self):
        shm = self.shm()
        shm.set('test', b'a', b'value a')
        self.assertTrue(os.path.basename(shm.path).startswith(f'odoo-shared-{os.getpid()}-'))
        self.assertTrue(os.path.isdir(os.path.join(shm.path, 'test')), "one environment per cache")
        shm.close()
        self.assertFalse(os.path.exists(shm.path), "removed by the process that created it")

    def test_emptied_when_full(self):
        shm = self.shm({'test': 1 << 20, 'other': 1 << 20})
        shm.set('other', b'kept', b'value')
        with self.assertLogs('odoo.tools.shared_memory', 'INFO') as logs:
            for i in range(20):
                shm.set('test', b'%d' % i, bytes(VALUE))
        self.assertIn("'test' emptied", logs.output[0])
        self.assertLess(self.count(shm), 10)
        shm.set('test', b'again', b'again')
        self.assertEqual(shm.get('test', b'again'), b'again')
        self.assertEqual(shm.get('other', b'kept'), b'value', "the other caches are not emptied")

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

        self.assertEqual(run(lambda: shm.set('test', b'child', b'from child') or True), 0)
        self.assertEqual(run(lambda: shm.get('test', b'child') == b'from child'), 0)
        self.assertEqual(shm.get('test', b'child'), b'from child')

    def test_report(self):
        shm = self.shm()
        shm.set('test', b'a', b'value a')
        self.assertRegex(shm.report()[0], r"^test: 1 entries, \d+/1 MB$")

    def test_unknown_cache(self):
        with self.assertRaises(ValueError):
            ormcache_shared('x', cache='unknown')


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
        cache, _key, _counter = get_cache_key_counter(self.env['ir.qweb']._compile_code_shared, self.view.id)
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
        cache, _key, _counter = get_cache_key_counter(self.env['ir.qweb']._compile_code_shared, self.view.id)
        while hasattr(cache, 'parent'):
            cache.data.clear()
            cache = cache.parent
        cache.clear()
        self.env.registry._template_code__.clear()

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

    def test_not_shareable(self):
        """ Unmarshallable value or unstable key: an error of the developer. """
        qweb = self.env['ir.qweb']
        self.patch(self.env.transaction, '_wrote__', False)

        def method(self, arg):
            return Markup(arg)
        cache = ormcache_shared('arg', cache='templates')
        cache(method)
        with self.assertRaisesRegex(ValueError, "unmarshallable"):
            cache.lookup(qweb, 'a')

        cache = ormcache_shared('arg', cache='templates')
        cache(lambda self, arg: 1)
        with self.assertRaisesRegex(ValueError, "not stable between processes"):
            cache.lookup(qweb, object())
