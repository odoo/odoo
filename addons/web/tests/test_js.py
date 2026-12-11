# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import os
import re
import uuid
from contextlib import suppress

import odoo.tests
from odoo.tests.result import Stat
from odoo.tools.misc import file_open
from werkzeug.urls import url_quote_plus

RE_FORBIDDEN_STATEMENTS = re.compile(r'test.*\.(only|debug)\(')
RE_ASSET_ADDON = re.compile(r'^/(\w+)/')
RE_HOOT_ROOT_SUITE_ENDED = re.compile(r'\[HOOT\] "@(?P<module>\w+)" ended \(.*time: (?P<time>\d+) ms\)$')
# test parameters are split before each filter (`@...`/`-@...`) and option (`key=value`), as
# filters may contain commas
RE_PARAM_SEPARATOR = re.compile(r',(?=-?@|\w+=)')
RE_PARAM_OPTION = re.compile(r'(\w+)=(.*)')
# options given as `key=value` test parameters, with the function parsing their value
PARAM_OPTIONS = {'windows': int}


def unit_test_error_checker(message):
    return '[HOOT]' not in message


def _get_filters(test_params):
    filters = []
    for sign, param in test_params:
        parts = RE_PARAM_SEPARATOR.split(param)
        for part in parts:
            part = part.strip()
            if not part or RE_PARAM_OPTION.fullmatch(part):
                continue
            part_sign = sign
            if part.startswith('-'):
                part = part[1:]
                part_sign = '-' if sign == '+' else '+'
            filters.append((part_sign, part))
    return sorted(filters)


def _get_options(test_params):
    """ Returns the ``key=value`` options among the given test parameters, e.g.
    ``windows=8`` in ``--test-tags /web:WebSuite[windows=8,@web]``. Later
    options override earlier ones.

    :raises ValueError: if an option is unknown, or given to an excluding tag
    """
    options = {}
    for sign, param in test_params:
        for part in RE_PARAM_SEPARATOR.split(param):
            match = RE_PARAM_OPTION.fullmatch(part.strip())
            if not match:
                continue
            key, value = match.groups()
            if key not in PARAM_OPTIONS:
                raise ValueError(f"Unknown test option {key!r} (known: {', '.join(PARAM_OPTIONS)})")
            if sign == '-':
                raise ValueError(f"Test option {key!r} cannot be given to an excluding tag")
            options[key] = PARAM_OPTIONS[key](value)
    return options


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

    def _get_hoot_filters(self, addons_from_asset_bundle, available_modules, tag=None):
        module_filter = self._get_hoot_module_filters(addons_from_asset_bundle, available_modules)
        if not module_filter:
            return None
        param_filter_elems = self._get_hoot_param_filters()
        if any(not f.startswith('-') for f in param_filter_elems):
            module_filter = ''
            # disable module filter if one of the params selects a test
            # note that this is not 100% correct since in reality we would like to have an AND between module filters and positive param filters, but the current behaviour is an OR by default
        elif tag:
            # only run tests with the given tag: as include filters are OR-ed, select the tag
            # and exclude the modules to skip instead of including the modules to test
            module_filter = f'&tag={tag}' + ''.join(
                f'&id=-{self._generate_hash(f"@{module}")}'
                for module in sorted(set(addons_from_asset_bundle) - set(available_modules))
            )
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
        super().browser_js(*args, error_checker=unit_test_error_checker, success_signal="[HOOT] Test suite succeeded", **kwargs)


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
        self._test_params = [('+', 'windows=8,@web/core,windows=4,-@web/core/autocomplete')]
        self.assertEqual(self._get_hoot_param_filters(), expected)

    def test_get_options(self):
        self.assertEqual(_get_options([]), {})
        self.assertEqual(_get_options([('+', '@web/core,-@web/core/autocomplete')]), {})
        self.assertEqual(_get_options([('+', '@web/core,windows=8')]), {'windows': 8})
        self.assertEqual(
            _get_options([('+', 'windows=8,@web/core'), ('+', 'windows=4')]), {'windows': 4},
        )
        with self.assertRaisesRegex(ValueError, "Unknown test option 'tabs'"):
            _get_options([('+', 'tabs=8')])
        with self.assertRaisesRegex(ValueError, "cannot be given to an excluding tag"):
            _get_options([('-', 'windows=8')])

    def test_get_hoot_filters(self):
        addons_from_asset_bundle = self._get_addons_from_asset_bundle('web.assets_unit_tests')
        self.assertEqual(self._get_hoot_filters(addons_from_asset_bundle, ['web']), '&id=001ee314', 'Web module should be tested')
        self._test_params = [('+', '@web/core')]
        self.assertEqual(self._get_hoot_filters(addons_from_asset_bundle, ['web']), '&id=e39ce9ba', '@web/core eplicitly selected')
        self._test_params = [('-', '@web/core')]
        self.assertEqual(self._get_hoot_filters(addons_from_asset_bundle, ['web']), '&id=001ee314&id=-e39ce9ba', '@web/core explicitly excluded')
        self._test_params = []
        self.assertEqual(
            self._get_hoot_filters(['account', 'mail', 'web'], ['web'], tag='mobile'),
            '&tag=mobile&id=-b21ec1ed&id=-03b8e5f7',
            'Only mobile tests of web module should be tested',
        )
        self.assertEqual(self._get_hoot_filters(['account', 'mail', 'web'], ['project'], tag='mobile'), None, 'No module to test')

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
    def browser_js(self, *args, **kwargs):
        super().browser_js(*args, console_hook=self._record_hoot_stats, stat_name=None, **kwargs)

    def _record_hoot_stats(self, message):
        match = RE_HOOT_ROOT_SUITE_ENDED.search(message)
        if match:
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
        windows = max(1, _get_options(self._test_params).get('windows', 1))
        shard = f'&shard={uuid.uuid4().hex}' if windows > 1 else ''
        self.browser_js(f'/web/tests?&headless&loglevel=2&preset=desktop&timeout=15000{shard}{filters}', "", "", login='admin', timeout=timeout, windows=windows)


@odoo.tests.tagged('hoot', 'post_install', '-at_install')
class MobileWebSuite(CrossModuleHoot):
    browser_size = '375x667'
    touch_enabled = True

    @odoo.tests.no_retry
    def test_unit_mobile(self, modules):
        # Unit tests suite (mobile)
        addons_from_asset_bundle = self._get_addons_from_asset_bundle('web.assets_unit_tests')
        # untagged tests already run in the desktop suite: builds can skip them
        # in mobile to save time (e.g. regular builds, but not nightly ones)
        tag = 'mobile' if os.environ.get('ODOO_HOOT_MOBILE_TAGGED_ONLY') else None
        filters = self._get_hoot_filters(addons_from_asset_bundle, modules, tag=tag)
        if not filters:
            return
        timeout = 5400 if self.is_test_all else 1800
        windows = max(1, _get_options(self._test_params).get('windows', 1))
        shard = f'&shard={uuid.uuid4().hex}' if windows > 1 else ''
        self.browser_js(f'/web/tests?&headless&loglevel=2&preset=mobile&tag=-headless&timeout=15000{shard}{filters}', "", "", login='admin', timeout=timeout, windows=windows)
