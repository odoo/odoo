# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import re
import uuid
from contextlib import suppress
from urllib.parse import urlencode

import odoo.tests
from odoo.tests.result import Stat
from odoo.tools.misc import file_open

RE_FORBIDDEN_STATEMENTS = re.compile(r'test.*\.(only|debug)\(')
RE_ASSET_ADDON = re.compile(r'^/(\w+)/')
RE_HOOT_ROOT_SUITE_ENDED = re.compile(r'\[HOOT\] "@(?P<module>\w+)" ended \(.*time: (?P<time>\d+) ms\)$')
# names are quoted by Hoot with the first of these characters that they do not contain: " ' `
RE_HOOT_TEST_FAILED = re.compile(r'''\[HOOT\] Test (["'`])(?P<name>@[^/]+/.+)\1 failed:''')
# test parameters are split before each filter (`@...`/`-@...`) and option (`key=value`), as
# filters may contain commas
RE_PARAM_SEPARATOR = re.compile(r',(?=-?@|\w+=)')
RE_PARAM_OPTION = re.compile(r'(\w+)=(.*)')
# options given as `key=value` test parameters, with the function parsing their value
PARAM_OPTIONS = {'timeout': int, 'windows': int}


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
    # Hoot disables CSS animations, and its tests wait for many Owl renders
    browser_frame_rate_limit = False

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

    def _get_hoot_filters(self, addons_from_asset_bundle, available_modules):
        """ Returns the full names of the Hoot suites and tests to run, the
        excluded ones being prefixed with ``-``.
        """
        module_filters = [f'@{module}' for module in available_modules if module in addons_from_asset_bundle]
        if not module_filters:
            return []
        param_filters = _get_filters(self._test_params)
        if any(sign == '+' for sign, _name in param_filters):
            # disable module filter if one of the params selects a test
            # note that this is not 100% correct since in reality we would like to have an AND between module filters and positive param filters, but the current behaviour is an OR by default
            module_filters = []
        return module_filters + [f'-{name}' if sign == '-' else name for sign, name in param_filters]

    def _get_canonical_tags_params(self, log=None):
        result = super()._get_canonical_tags_params(log)
        if log and hasattr(self, '_cross_module'):
            message = log.msg
            if log.args:
                message = log.msg % log.args
            match = RE_HOOT_TEST_FAILED.search(message)
            if match:
                test = match['name']
                test = test.replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')
                result['params'] = test
        return result

    def browser_js(self, *args, **kwargs):
        super().browser_js(*args, error_checker=unit_test_error_checker, success_signal="[HOOT] Test suite succeeded", **kwargs)


@odoo.tests.tagged('post_install', '-at_install')
class HootSuite(HootCommon):
    def test_check_suite(self):
        self._check_forbidden_statements('web.assets_unit_tests')

    def test_get_options(self):
        self.assertEqual(_get_options([]), {})
        self.assertEqual(_get_options([('+', '@web/core,-@web/core/autocomplete')]), {})
        self.assertEqual(_get_options([('+', '@web/core,windows=8')]), {'windows': 8})
        self.assertEqual(
            _get_options([('+', 'timeout=0,@web/core,windows=8')]), {'timeout': 0, 'windows': 8},
        )
        self.assertEqual(
            _get_options([('+', 'windows=8,@web/core'), ('+', 'windows=4')]), {'windows': 4},
        )
        with self.assertRaisesRegex(ValueError, "Unknown test option 'tabs'"):
            _get_options([('+', 'tabs=8')])
        with self.assertRaisesRegex(ValueError, "cannot be given to an excluding tag"):
            _get_options([('-', 'windows=8')])

    def test_get_hoot_filters(self):
        def check(modules, test_params, expected):
            self._test_params = test_params
            with self.subTest(modules=modules, test_params=test_params):
                self.assertEqual(self._get_hoot_filters(['account', 'mail', 'web'], modules), expected)

        # Modules
        check([], [], [])
        check(['project'], [], [])
        check(['project', 'web'], [], ['@web'])
        check(['account', 'mail', 'web'], [], ['@account', '@mail', '@web'])
        check(['project'], [('+', '@web/core')], [])

        # Parameters
        core, autocomplete = '@web/core', '@web/core/autocomplete'
        check(['web'], [('+', core)], [core])
        check(['web'], [('-', core)], ['@web', f'-{core}'])
        check(['web'], [('+', f'{core},-{autocomplete}')], [core, f'-{autocomplete}'])
        check(['web'], [('+', core), ('-', autocomplete)], [core, f'-{autocomplete}'])
        check(['web'], [('+', f'-{autocomplete},-{autocomplete}2')], ['@web', f'-{autocomplete}', f'-{autocomplete}2'])
        check(['web'], [('-', f'-{autocomplete},-{autocomplete}2')], [autocomplete, f'{autocomplete}2'])
        check(['web'], [('+', f'{autocomplete},{autocomplete},with,commas')], [autocomplete, f'{autocomplete},with,commas'])
        check(['web'], [('-', f'-{autocomplete},-{autocomplete},with,commas')], [autocomplete, f'{autocomplete},with,commas'])
        check(['web'], [('+', f'timeout=0,windows=8,{core},windows=4,-{autocomplete}')], [core, f'-{autocomplete}'])

    def test_get_addons_from_asset_bundle(self):
        self.assertIn('web', self._get_addons_from_asset_bundle('web.assets_unit_tests'))

    def test_canonical_tags(self):
        def get_log(test_name, quote='"'):
            message = f'''[HOOT] Test {quote}{test_name}{quote} failed:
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
        for quote, test_name in [
            ('"', "@web/core/it's a test"),
            ("'", '@web/core/some "quoted" test'),
            ('`', """@web/core/it's a "quoted" test"""),
        ]:
            self.assertEqual(
                self.get_canonical_tag(log=get_log(test_name, quote)),
                f'/web/tests/test_js.py:HootSuite.test_canonical_tags[{test_name}]',
                "Quotes should be supported in test names",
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

    def _run_unit_tests(self, modules, preset, **params):
        addons_from_asset_bundle = self._get_addons_from_asset_bundle('web.assets_unit_tests')
        filters = self._get_hoot_filters(addons_from_asset_bundle, modules)
        if not filters:
            return
        options = _get_options(self._test_params)
        params = {
            'headless': '',
            'loglevel': 2,
            'preset': preset,
            'timeout': options.get('timeout', 15000),
            'id': filters,
            **params,
        }
        windows = max(1, options.get('windows', 1))
        if windows > 1:
            params['shard'] = uuid.uuid4().hex
        query = urlencode(params, doseq=True, safe='@/')
        timeout = 5400 if self.is_test_all else 1800
        self.browser_js(f'/web/tests?{query}', "", "", login='admin', timeout=timeout, windows=windows)


@odoo.tests.tagged('hoot', 'post_install', '-at_install')
class WebSuite(CrossModuleHoot):
    @odoo.tests.no_retry
    def test_unit_desktop(self, modules):
        # Unit tests suite (desktop)
        self._run_unit_tests(modules, 'desktop')


@odoo.tests.tagged('hoot', 'post_install', '-at_install')
class MobileWebSuite(CrossModuleHoot):
    browser_size = '375x667'
    touch_enabled = True

    @odoo.tests.no_retry
    def test_unit_mobile(self, modules):
        # Unit tests suite (mobile)
        self._run_unit_tests(modules, 'mobile', tag='-headless')
