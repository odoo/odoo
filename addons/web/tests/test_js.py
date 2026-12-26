# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import re
from contextlib import suppress
from unittest import SkipTest
from unittest.mock import patch

import odoo.tests
from odoo.tools.misc import file_open
from werkzeug.urls import url_quote_plus

RE_FORBIDDEN_STATEMENTS = re.compile(r'test.*\.(only|debug)\(')
RE_ONLY = re.compile(r'QUnit\.(only|debug)\(')
RE_ASSET_ADDON = re.compile(r'^/(\w+)/')


def unit_test_error_checker(message):
    return '[HOOT]' not in message


def qunit_error_checker(message):
    # ! DEPRECATED
    # We don't want to stop qunit if a qunit is breaking.

    # '%s/%s test failed.' case: end message when all tests are finished
    if  'tests failed.' in message:
        return True

    # "QUnit test failed" case: one qunit failed. don't stop in this case
    if "QUnit test failed:" in message:
        return False

    return True  # in other cases, always stop (missing dependency, ...)


def _get_filters(test_params, hoot=True):
    filters = []
    for sign, param in test_params:
        if hoot:
            parts = re.split(r',(?=-?@)', param)
        else:
            parts = param.split(',')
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

@odoo.tests.tagged('post_install', '-at_install')
class QunitCommon(odoo.tests.HttpCase):

    def setUp(self):
        super().setUp()
        self.qunit_filters = self.get_qunit_filters()

    def get_qunit_regex(self, test_params):
        filters = _get_filters(test_params, hoot=False)
        positive = [f'({re.escape(f)}.*)' for sign, f in filters if sign == '+']
        negative = [f'({re.escape(f)}.*)' for sign, f in filters if sign == '-']
        filter = ''
        if filters:
            positive_re = '|'.join(positive) or '.*'
            negative_re = '|'.join(negative)
            negative_re = f'(?!{negative_re})' if negative_re else ''
            filter = f'^({negative_re})({positive_re})$'
        return filter

    def get_qunit_filters(self):
        filter_param = ''
        filter = self.get_qunit_regex(self._test_params)
        if filter:
            url_filter = url_quote_plus(filter)
            filter_param = f'&filter=/{url_filter}/'
        return filter_param

    def test_get_qunit_regex(self):
        f = self.get_qunit_regex([('+', 'utils,mail,-utils > bl1,-utils > bl2')])
        f2 = self.get_qunit_regex([('+', 'utils'), ('-', 'utils > bl1,utils > bl2'), ('+', 'mail')])
        self.assertEqual(f, f2)
        self.assertRegex('utils', f)
        self.assertRegex('mail', f)
        self.assertRegex('utils > something', f)

        self.assertNotRegex('utils > bl1', f)
        self.assertNotRegex('utils > bl2', f)
        self.assertNotRegex('web', f)

        f2 = self.get_qunit_regex([('+', '-utils > bl1,-utils > bl2')])
        f3 = self.get_qunit_regex([('-', 'utils > bl1,utils > bl2')])
        for f in (f2, f3):
            self.assertRegex('utils', f)
            self.assertRegex('mail', f)
            self.assertRegex('utils > something', f)
            self.assertRegex('web', f)

            self.assertNotRegex('utils > bl1', f)
            self.assertNotRegex('utils > bl2', f)

@odoo.tests.tagged('post_install', '-at_install')
class HOOTCommon(odoo.tests.HttpCase):

    def setUp(self):
        super().setUp()
        self.hoot_filters = self.get_hoot_filters()

    def _generate_hash(self, test_string):
        hash = 0
        for char in test_string:
            hash = (hash << 5) - hash + ord(char)
            hash = hash & 0xFFFFFFFF
        return f'{hash:08x}'

    def get_hoot_filters(self):
        filters = _get_filters(self._test_params)
        filter = ''
        for sign, f in filters:
            h = self._generate_hash(f)
            if sign == '-':
                h = f'-{h}'
            # Since we don't know if the descriptor we have is a test or a suite, we need to provide the hash for a generic "job"
            filter += f'&id={h}'
        return filter

    def _get_canonical_tags_params(self, log=None):
        result = super()._get_canonical_tags_params(log)
        if log:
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

    def test_generate_hoot_hash(self):
        self.assertEqual(self._generate_hash('@web/core'), 'e39ce9ba')
        self.assertEqual(self._generate_hash('@web/core/autocomplete'), '69a6561d') # suite
        self.assertEqual(self._generate_hash('@web/core/autocomplete/open dropdown on input'), 'ee565d54') # test

    def test_get_hoot_filter(self):
        self._test_params = []
        self.assertEqual(self.get_hoot_filters(), '')
        expected = '&id=e39ce9ba&id=-69a6561d'
        self._test_params = [('+', '@web/core,-@web/core/autocomplete')]
        self.assertEqual(self.get_hoot_filters(), expected)
        self._test_params = [('+', '@web/core'), ('-', '@web/core/autocomplete')]
        self.assertEqual(self.get_hoot_filters(), expected)
        self._test_params = [('+', '-@web/core/autocomplete,-@web/core/autocomplete2')]
        self.assertEqual(self.get_hoot_filters(), '&id=-69a6561d&id=-cb246db5')
        self._test_params = [('-', '-@web/core/autocomplete,-@web/core/autocomplete2')]
        self.assertEqual(self.get_hoot_filters(), '&id=69a6561d&id=cb246db5')
        self._test_params = [('+', '@web/core/autocomplete,@web/core/autocomplete,with,commas')]
        self.assertEqual(self.get_hoot_filters(), '&id=69a6561d&id=0df1dad5')
        self._test_params = [('-', '-@web/core/autocomplete,-@web/core/autocomplete,with,commas')]
        self.assertEqual(self.get_hoot_filters(), '&id=69a6561d&id=0df1dad5')

    def test_canonical_tags(self):
        def get_log(test_name):
            message = f'''[HOOT] Test "{test_name}" failed:
            Failed assertion:
            ...
            '''

            log = logging.LogRecord('', '', '', '', message, None, None)
            return log

        self.assertEqual(
            self.get_canonical_tag(log=get_log('@web/core/some test')),
            '/web/tests/test_js.py:HOOTCommon.test_canonical_tags[@web/core/some test]',
        )
        self.assertEqual(
            self.get_canonical_tag(log=get_log(r'@web/test, with \ backslash and [brackets]')),
            r'/web/tests/test_js.py:HOOTCommon.test_canonical_tags[@web/test, with \\ backslash and \[brackets\]]',
            "Reserved characters should have been escaped",
        )


@odoo.tests.tagged('post_install', '-at_install')
class WebSuite(QunitCommon, HOOTCommon):

    @odoo.tests.no_retry
    def test_unit_desktop(self):
        # Unit tests suite (desktop)
        self.browser_js(f'/web/tests?headless&loglevel=2&preset=desktop&timeout=15000{self.hoot_filters}', "", "", login='admin', timeout=3600, success_signal="[HOOT] Test suite succeeded", error_checker=unit_test_error_checker)

    @odoo.tests.no_retry
    def test_hoot(self):
        # HOOT tests suite
        self.browser_js(f'/web/static/lib/hoot/tests/index.html?headless&loglevel=2{self.hoot_filters}', "", "", login='admin', timeout=1800, success_signal="[HOOT] Test suite succeeded", error_checker=unit_test_error_checker)

    @odoo.tests.no_retry
    def test_qunit_desktop(self):
        # ! DEPRECATED
        self.browser_js(f'/web/tests/legacy?mod=web{self.qunit_filters}', "", "", login='admin', timeout=1800, success_signal="QUnit test suite done.", error_checker=qunit_error_checker)

    def test_check_suite(self):
        self._check_forbidden_statements('web.assets_unit_tests')
        # Checks that no test is using `only` or `debug` as it prevents other tests to be run
        self._check_only_call('web.qunit_suite_tests')

    def _check_forbidden_statements(self, bundle):
        # As we currently are not in a request context, we cannot render `web.layout`.
        # We then re-define it as a minimal proxy template.
        self.env.ref('web.layout').write({'arch_db': '<t t-name="web.layout"><html><head><meta charset="utf-8"/><link/><script id="web.layout.odooscript"/><meta/><t t-esc="head"/></head><body><t t-out="0"/></body></html></t>'})

        assets = self.env['ir.qweb']._get_asset_content(bundle)[0]
        if len(assets) == 0:
            self.fail("No assets found in the given test bundle")

        for asset in assets:
            filename = asset['filename']
            if not filename.endswith('.test.js'):
                continue
            with suppress(FileNotFoundError):
                with file_open(filename, 'rb', filter_ext=('.js',)) as fp:
                    if RE_FORBIDDEN_STATEMENTS.search(fp.read().decode('utf-8')):
                        self.fail("`only()` or `debug()` used in file %r" % asset['url'])

    def _check_only_call(self, suite):
        # ! DEPRECATED
        # As we currently aren't in a request context, we can't render `web.layout`.
        # redefinied it as a minimal proxy template.
        self.env.ref('web.layout').write({'arch_db': '<t t-name="web.layout"><html><head><meta charset="utf-8"/><link/><script id="web.layout.odooscript"/><meta/><t t-esc="head"/></head><body><t t-out="0"/></body></html></t>'})

        assets = self.env['ir.qweb']._get_asset_content(suite)[0]
        if len(assets) == 0:
            self.fail("No assets found in the given test suite")

        for asset in assets:
            filename = asset['filename']
            if not filename.endswith('.js'):
                continue
            with suppress(FileNotFoundError):
                with file_open(filename, 'rb', filter_ext=('.js',)) as fp:
                    if RE_ONLY.search(fp.read().decode('utf-8')):
                        self.fail("`QUnit.only()` or `QUnit.debug()` used in file %r" % asset['url'])


@odoo.tests.tagged('post_install', '-at_install')
class MobileWebSuite(QunitCommon, HOOTCommon):
    browser_size = '375x667'
    touch_enabled = True

    @odoo.tests.no_retry
    def test_unit_mobile(self):
        # Unit tests suite (mobile)
        self.browser_js(f'/web/tests?headless&loglevel=2&preset=mobile&tag=-headless&timeout=15000{self.hoot_filters}', "", "", login='admin', timeout=2100, success_signal="[HOOT] Test suite succeeded", error_checker=unit_test_error_checker)


@odoo.tests.tagged('post_install_l10n')
class L10nHOOTCommon(HOOTCommon):
    """ Run the HOOT tests of the localization modules in the l10n builds, the
    only builds where they are installed.
    """

    def get_hoot_filters(self):
        filters = super().get_hoot_filters()
        if any(sign == '+' for sign, _ in _get_filters(self._test_params)):
            # specific tests are selected
            return filters
        assets = self.env['ir.qweb']._get_asset_content('web.assets_unit_tests')[0]
        addons = {
            RE_ASSET_ADDON.match(asset['url'])[1]
            for asset in assets
            if asset['filename'].endswith('.test.js')
        }
        l10n_addons = sorted(addon for addon in addons if 'l10n' in addon)
        if not l10n_addons:
            self.skipTest("No HOOT tests in the installed localization modules")
        return ''.join(f"&id={self._generate_hash(f'@{addon}')}" for addon in l10n_addons) + filters

    def test_get_l10n_hoot_filter(self):
        assets = [
            {'url': '/l10n_be/static/tests/a.test.js', 'filename': 'l10n_be/static/tests/a.test.js'},
            {'url': '/test_l10n_be/static/tests/b.test.js', 'filename': 'test_l10n_be/static/tests/b.test.js'},
            {'url': '/web/static/tests/l10n/c.test.js', 'filename': 'web/static/tests/l10n/c.test.js'},
            {'url': '/l10n_fr/static/src/d.js', 'filename': 'l10n_fr/static/src/d.js'},
        ]
        IrQweb = self.registry['ir.qweb']
        self._test_params = []
        with patch.object(IrQweb, '_get_asset_content', return_value=(assets, [])):
            self.assertEqual(self.get_hoot_filters(), ''.join(
                f"&id={self._generate_hash(f'@{addon}')}" for addon in ('l10n_be', 'test_l10n_be')
            ))
        with patch.object(IrQweb, '_get_asset_content', return_value=(assets[2:], [])), \
                self.assertRaises(SkipTest):
            self.get_hoot_filters()
        # an explicit selection is kept as is, without looking at the assets
        self._test_params = [('+', '@web/core')]
        self.assertEqual(self.get_hoot_filters(), '&id=e39ce9ba')


class L10nWebSuite(L10nHOOTCommon, WebSuite):

    @odoo.tests.no_retry
    def test_unit_desktop(self):
        super().test_unit_desktop()


class L10nMobileWebSuite(L10nHOOTCommon, MobileWebSuite):

    @odoo.tests.no_retry
    def test_unit_mobile(self):
        super().test_unit_mobile()
