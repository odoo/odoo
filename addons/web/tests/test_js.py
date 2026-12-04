# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import functools
import itertools
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, suppress
from urllib.parse import urljoin

import odoo.tests
from odoo.tests.common import (
    HOST,
    TEST_CURSOR_COOKIE_NAME,
    ChromeBrowser,
    ChromeBrowserException,
    flushing_cursor,
)
from odoo.tests.result import Stat
from odoo.tools.misc import file_open
from werkzeug.urls import url_quote_plus

RE_FORBIDDEN_STATEMENTS = re.compile(r'test.*\.(only|debug)\(')
RE_ASSET_ADDON = re.compile(r'^/(\w+)/')
RE_HOOT_ROOT_SUITE_ENDED = re.compile(r'\[HOOT\] "@(?P<module>\w+)" ended \(.*time: (?P<time>\d+) ms\)$')
HOOT_SUCCESS_SIGNAL = "[HOOT] Test suite succeeded"


def unit_test_error_checker(message):
    return '[HOOT]' not in message


def _get_filters(test_params):
    filters = []
    for sign, param in test_params:
        parts = re.split(r',(?=-?@)', param)
        for part in parts:
            part = part.strip()
            if not part:
                continue
            part_sign = sign
            if part.startswith('-'):
                part = part[1:]
                part_sign = '-' if sign == '+' else '+'
            filters.append((part_sign, part))
    return sorted(filters)


class HootCommon(odoo.tests.HttpCase):
    def _check_forbidden_statements(self, bundle):
        # As we currently are not in a request context, we cannot render `web.layout`.
        # We then re-define it as a minimal proxy template.
        self.env.ref('web.layout').write({'arch_db': '<t t-name="web.layout"><html><head><meta charset="utf-8"/><link/><script id="web.layout.odooscript"/><meta/><t t-out="head"/></head><body><t t-out="0"/></body></html></t>'})
        for asset in self._get_bundle_assets(bundle):
            filename = asset['filename']
            if not filename.endswith('.test.js'):
                continue
            with suppress(FileNotFoundError):
                with file_open(filename, 'rb', filter_ext=('.js',)) as fp:
                    if RE_FORBIDDEN_STATEMENTS.search(fp.read().decode('utf-8')):
                        self.fail("`only()` or `debug()` used in file %r" % asset['url'])

    def _generate_hash(self, test_string):
        hash = 0
        for char in test_string:
            hash = (hash << 5) - hash + ord(char)
            hash = hash & 0xFFFFFFFF
        return f'{hash:08x}'

    def _get_addons_from_asset_bundle(self, bundle):
        return {
            RE_ASSET_ADDON.match(asset['url'])[1]
            for asset in self._get_bundle_assets(bundle)
            if asset['filename'].endswith('.test.js')
        }

    def _get_bundle_assets(self, bundle):
        assets = self.env['ir.qweb']._get_asset_content(bundle)[0]
        if len(assets) == 0:
            self.fail("No assets found in the given test bundle")
        return assets

    def _get_hoot_module_filters(self, addons_from_asset_bundle, available_modules):
        module_filter = ''
        for module in available_modules:
            if module in addons_from_asset_bundle:
                module_filter += f'&id={self._generate_hash(f'@{module}')}'
        return module_filter

    def _get_hoot_param_filters(self):
        filters = _get_filters(self._test_params)
        result = []
        for sign, f in filters:
            h = self._generate_hash(f)
            if sign == '-':
                h = f'-{h}'
            # Since we don't know if the descriptor we have is a test or a suite, we need to provide the hash for a generic "job"
            result.append(h)
        return result

    def _get_hoot_filters(self, addons_from_asset_bundle, available_modules):
        module_filter = self._get_hoot_module_filters(addons_from_asset_bundle, available_modules)
        if not module_filter:
            return None
        param_filter_elems = self._get_hoot_param_filters()
        if any(not f.startswith('-') for f in param_filter_elems):
            module_filter = ''
            # disable module filter if one of the params selects a test
            # note that this is not 100% correct since in reality we would like to have an AND between module filters and positive param filters, but the current behaviour is an OR by default
        params_filter = ''.join([f'&id={h}' for h in param_filter_elems])
        return module_filter + params_filter

    def _get_canonical_tags_params(self, log=None):
        result = super()._get_canonical_tags_params(log)
        if log and hasattr(self, '_cross_module'):
            message = log.msg
            if log.args:
                message = log.msg % log.args
            if '[HOOT] Test "@' in message:
                match = re.search(r'\[HOOT\] Test "(@([^/]+)/[^"]+)"', message)
                if match:
                    test = match.group(1)
                    test = test.replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')
                    result['params'] = test
        return result

    def browser_js(self, *args, **kwargs):
        super().browser_js(*args, error_checker=unit_test_error_checker, success_signal=HOOT_SUCCESS_SIGNAL, **kwargs)


@odoo.tests.tagged('post_install', '-at_install')
class HootSuite(HootCommon):
    def test_check_suite(self):
        self._check_forbidden_statements('web.assets_unit_tests')

    def test_generate_hoot_hash(self):
        self.assertEqual(self._generate_hash('@web/core'), 'e39ce9ba')
        self.assertEqual(self._generate_hash('@web/core/autocomplete'), '69a6561d') # suite
        self.assertEqual(self._generate_hash('@web/core/autocomplete/open dropdown on input'), 'ee565d54') # test

    def test_get_hoot_module_filters(self):
        self.assertEqual(self._get_hoot_module_filters(['account', 'mail', 'web'], []), '')
        self.assertEqual(self._get_hoot_module_filters(['account', 'mail', 'web'], ['account']), '&id=b21ec1ed')
        self.assertEqual(self._get_hoot_module_filters(['account', 'mail', 'web'], ['mail']), '&id=03b8e5f7')
        self.assertEqual(self._get_hoot_module_filters(['account', 'mail', 'web'], ['web']), '&id=001ee314')
        self.assertEqual(self._get_hoot_module_filters(['account', 'mail', 'web'], ['account', 'web']), '&id=b21ec1ed&id=001ee314')
        self.assertEqual(self._get_hoot_module_filters(['account', 'mail', 'web'], ['account', 'mail', 'web']), '&id=b21ec1ed&id=03b8e5f7&id=001ee314')
        self.assertEqual(self._get_hoot_module_filters(['account', 'mail', 'web'], ['project']), '')
        self.assertEqual(self._get_hoot_module_filters(['account', 'mail', 'web'], ['project', 'web']), '&id=001ee314')

    def test_get_hoot_param_filters(self):
        self._test_params = []
        self.assertEqual(self._get_hoot_param_filters(), [])
        expected = ['e39ce9ba', '-69a6561d']
        self._test_params = [('+', '@web/core,-@web/core/autocomplete')]
        self.assertEqual(self._get_hoot_param_filters(), expected)
        self._test_params = [('+', '@web/core'), ('-', '@web/core/autocomplete')]
        self.assertEqual(self._get_hoot_param_filters(), expected)
        self._test_params = [('+', '-@web/core/autocomplete,-@web/core/autocomplete2')]
        self.assertEqual(self._get_hoot_param_filters(), ['-69a6561d', '-cb246db5'])
        self._test_params = [('-', '-@web/core/autocomplete,-@web/core/autocomplete2')]
        self.assertEqual(self._get_hoot_param_filters(), ['69a6561d', 'cb246db5'])
        self._test_params = [('+', '@web/core/autocomplete,@web/core/autocomplete,with,commas')]
        self.assertEqual(self._get_hoot_param_filters(), ['69a6561d', '0df1dad5'])
        self._test_params = [('-', '-@web/core/autocomplete,-@web/core/autocomplete,with,commas')]
        self.assertEqual(self._get_hoot_param_filters(), ['69a6561d', '0df1dad5'])

    def test_get_hoot_filters(self):
        addons_from_asset_bundle = self._get_addons_from_asset_bundle('web.assets_unit_tests')
        self.assertEqual(self._get_hoot_filters(addons_from_asset_bundle, ['web']), '&id=001ee314', 'Web module should be tested')
        self._test_params = [('+', '@web/core')]
        self.assertEqual(self._get_hoot_filters(addons_from_asset_bundle, ['web']), '&id=e39ce9ba', '@web/core eplicitly selected')
        self._test_params = [('-', '@web/core')]
        self.assertEqual(self._get_hoot_filters(addons_from_asset_bundle, ['web']), '&id=001ee314&id=-e39ce9ba', '@web/core explicitly excluded')

    def test_canonical_tags(self):
        def get_log(test_name):
            message = f'''[HOOT] Test "{test_name}" failed:
            Failed assertion:
            ...
            '''

            log = logging.LogRecord('', '', '', '', message, None, None)
            return log

        self.addCleanup(delattr, self, '_cross_module')
        self._cross_module = True

        self.assertEqual(
            self.get_canonical_tag(log=get_log('@web/core/some test')),
            '/web/tests/test_js.py:HootSuite.test_canonical_tags[@web/core/some test]',
        )
        self.assertEqual(
            self.get_canonical_tag(log=get_log(r'@web/test, with \ backslash and [brackets]')),
            r'/web/tests/test_js.py:HootSuite.test_canonical_tags[@web/test, with \\ backslash and \[brackets\]]',
            "Reserved characters should have been escaped",
        )
        # Note that in theory the file part won't be present in the tag since the test is cross-module,
        # but for the purpose of this test we keep it simple since this class don't inherit from CrossModule

    @odoo.tests.no_retry
    def test_hoot(self):
        # HOOT tests suite
        self.browser_js('/web/static/lib/hoot/tests/index.html?headless&loglevel=2', "", "", login='admin', timeout=1800)


class CrossModuleHoot(HootCommon, odoo.tests.CrossModule):
    _hoot_stats_lock = threading.Lock()

    def browser_js(self, url_path, *args, login=None, timeout=60, **kwargs):
        shards = max(1, int(os.environ.get('ODOO_HOOT_SHARDS') or 1))
        if shards > 1:
            self._browser_js_sharded(url_path, shards, login=login, timeout=timeout)
            return
        super().browser_js(url_path, *args, login=login, timeout=timeout, console_hook=self._record_hoot_stats, stat_name=None, **kwargs)

    def _browser_js_sharded(self, url_path, shards, login, timeout):
        """ Run the HOOT suite at ``url_path`` in ``shards`` browsers running
        concurrently. The browsers share the test files through the
        ``hootNextFile`` binding: a counter giving each browser the index of the
        next file to run (see ``makeNextModuleNameGetter`` in
        ``module_set.hoot.js``).
        """
        file_counter = itertools.count()
        file_counter_lock = threading.Lock()

        def next_file(browser, name, payload, executionContextId, **kw):
            if name != 'hootNextFile':
                return
            with file_counter_lock:
                index = next(file_counter)
            browser._websocket_send('Runtime.evaluate', params={
                'expression': f'hootNextFile.resolve({index})',
                'contextId': executionContextId,
            })

        with ExitStack() as browsers_stack:
            browsers = []
            for _index in range(shards):
                # spawned from the main thread: ChromeBrowser sets a signal handler
                browser = ChromeBrowser(self, success_signal=HOOT_SUCCESS_SIGNAL)
                browsers_stack.enter_context(browser.cleanup)
                browser._handlers['Runtime.bindingCalled'] = functools.partial(next_file, browser)
                browser._websocket_request('Runtime.addBinding', params={'name': 'hootNextFile'})
                browsers.append(browser)

            with self.allow_requests(browser=browsers[0]), ExitStack() as atexit:
                # same teardown order as browser_js: close browsers, then wait
                # for remaining requests, then flush
                atexit.enter_context(flushing_cursor(self.cr))
                atexit.callback(self._wait_remaining_requests)
                for browser in browsers:
                    atexit.enter_context(browser.cleanup)

                self.authenticate(login, login, browser=browsers[0])
                for browser in browsers[1:]:
                    browser.set_cookie(TEST_CURSOR_COOKIE_NAME, self.http_request_key, '/', HOST)
                    browser.set_cookie('session_id', self.session.sid, '/', HOST)

                def open_shard(index):
                    browser = browsers[index]
                    url = urljoin(self.base_url(), url_path)
                    self._logger.info('Open "%s" in browser %s/%s', url, index, shards)
                    browser.screencaster.start()
                    browser.navigate_to(url, wait_stop=True)
                    if not browser._wait_ready():
                        raise ChromeBrowserException('The page was never ready')

                def run_shard(index):
                    try:
                        if index:  # browser 0 is already opened
                            open_shard(index)
                        browsers[index]._wait_code_ok("", timeout, error_checker=unit_test_error_checker, console_hook=self._record_hoot_stats)
                    except ChromeBrowserException as e:
                        return f'[browser {index}/{shards}] {e}'
                    return None

                # open the first browser alone, so that the assets are generated
                # once before the other browsers request them
                open_shard(0)
                with ThreadPoolExecutor(max_workers=shards, thread_name_prefix='hoot_shard') as executor:
                    errors = [e for e in executor.map(run_shard, range(shards)) if e]

        if errors:
            self.fail('\n'.join(errors))

    def _record_hoot_stats(self, message):
        match = RE_HOOT_ROOT_SUITE_ENDED.search(message)
        if match:
            # called from the browser threads, concurrently when sharded
            with self._hoot_stats_lock:
                self._module_stats[match['module']] += Stat(time=int(match['time']) / 1000)


@odoo.tests.tagged('hoot', 'post_install', '-at_install')
class WebSuite(CrossModuleHoot):
    @odoo.tests.no_retry
    def test_unit_desktop(self, modules):
        # Unit tests suite (desktop)
        addons_from_asset_bundle = self._get_addons_from_asset_bundle('web.assets_unit_tests')
        filters = self._get_hoot_filters(addons_from_asset_bundle, modules)
        if not filters:
            return
        timeout = 5400 if self.is_test_all else 1800
        self.browser_js(f'/web/tests?&headless&loglevel=2&preset=desktop&timeout=15000{filters}', "", "", login='admin', timeout=timeout)


@odoo.tests.tagged('hoot', 'post_install', '-at_install')
class MobileWebSuite(CrossModuleHoot):
    browser_size = '375x667'
    touch_enabled = True

    @odoo.tests.no_retry
    def test_unit_mobile(self, modules):
        # Unit tests suite (mobile)
        addons_from_asset_bundle = self._get_addons_from_asset_bundle('web.assets_unit_tests')
        filters = self._get_hoot_filters(addons_from_asset_bundle, modules)
        if not filters:
            return
        timeout = 5400 if self.is_test_all else 1800
        self.browser_js(f'/web/tests?&headless&loglevel=2&preset=mobile&tag=-headless&timeout=15000{filters}', "", "", login='admin', timeout=timeout)
