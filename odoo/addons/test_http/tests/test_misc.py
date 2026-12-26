# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import logging
import re
from importlib import metadata
from io import StringIO
from http import HTTPStatus
from socket import gethostbyname
from unittest.mock import patch

import psycopg2

from odoo.http.dispatcher import conceal_debug_traceback, serialize_exception
from odoo.http.requestlib import Request
from odoo.http.router import root
from odoo.http.stream import content_disposition
from odoo.tests import Like, tagged
from odoo.tests.common import HOST, BaseCase, get_db_name, new_test_user
from odoo.tools import DotDict, config, file_path, mute_logger, parse_version

from .test_common import TestHttpBase
from odoo.addons import test_http
from odoo.addons.test_http.controllers import CT_JSON
from odoo.addons.test_http.utils import TEST_IP

werkzeug_version = metadata.version('werkzeug')


@tagged('post_install', '-at_install')
class TestHttpMisc(TestHttpBase):
    def test_misc00_redirect(self):
        res = self.nodb_url_open('/test_http//greeting')
        awaited_codes = [404]
        if parse_version('2.2.0') <= parse_version(werkzeug_version) <= parse_version('3.0.1'):
            # Bug in werkzeug from 2.2.0 up to 3.0.1 (shipped in Ubuntu Noble 24.04)
            # not a big deal but should be removed once fixed upstream.
            awaited_codes.append(308)
        self.assertIn(res.status_code, awaited_codes)

    def test_misc01_reverse_proxy(self):
        # client <-> reverse-proxy <-> odoo
        client_ip = '127.0.0.16'
        reverseproxy_ip = gethostbyname(HOST)
        host = 'mycompany.odoo.com'

        headers = {
            'Host': '',
            'X-Forwarded-For': client_ip,
            'X-Forwarded-Host': host,
            'X-Forwarded-Proto': 'https',
        }

        # Don't trust client-sent forwarded headers
        with patch.object(config, 'options', {**config.options, 'proxy_mode': False}):
            res = self.nodb_url_open('/test_http/wsgi_environ', headers=headers)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()['REMOTE_ADDR'], reverseproxy_ip)
            self.assertEqual(res.json()['HTTP_HOST'], '')

        # Trust proxy-sent forwarded headers
        with patch.object(config, 'options', {**config.options, 'proxy_mode': True}):
            res = self.nodb_url_open('/test_http/wsgi_environ', headers=headers)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()['REMOTE_ADDR'], client_ip)
            self.assertEqual(res.json()['HTTP_HOST'], host)

    def test_misc02_local_redirect(self):
        def local_redirect(path):
            fake_req = DotDict(db=False)
            return Request.redirect(fake_req, path, local=True).headers['Location']
        self.assertEqual(local_redirect('https://www.example.com/hello?a=b'), '/hello?a=b')
        self.assertEqual(local_redirect('http://user:pass@www.example.com/hello?a=b'), '/hello?a=b')
        self.assertEqual(local_redirect('/hello?a=b'), '/hello?a=b')
        self.assertEqual(local_redirect('hello?a=b'), '/hello?a=b')
        self.assertEqual(local_redirect('www.example.com/hello?a=b'), '/www.example.com/hello?a=b')
        self.assertEqual(local_redirect('https://www.example.comhttps://www.example2.com/hello?a=b'), '/www.example2.com/hello?a=b')
        self.assertEqual(local_redirect('https://https://www.example.com/hello?a=b'), '/www.example.com/hello?a=b')
        # https://infra.spec.whatwg.org/#c0-control
        cO_control = [chr(i) for i in range(0x20)]
        for char in cO_control:
            with self.subTest(f"Redirect with control character {char.encode()}"):
                self.assertEqual(local_redirect(f'{char}/hello?a=b'), '/hello?a=b')

        # https://infra.spec.whatwg.org/#ascii-tab-or-newline
        for char in "\t\n\r":
            with self.subTest(f"Redirect with control character {char.encode()}"):
                self.assertEqual(local_redirect(f'/{char}/hello?a=b'), '/?a=b')

    def test_misc03_is_static_file(self):
        uri = 'test_http/static/src/img/gizeh.png'
        path = file_path(uri)

        # Valid URLs
        self.assertEqual(root.get_static_file(f'/{uri}'), path, "Valid file")
        self.assertEqual(root.get_static_file(f'odoo.com/{uri}', host='odoo.com'), path, "Valid file with valid host")
        self.assertEqual(root.get_static_file(f'http://odoo.com/{uri}', host='odoo.com'), path, "Valid file with valid host")

        # Invalid URLs
        self.assertIsNone(root.get_static_file('/test_http/i-dont-exist'), "File doesn't exist")
        self.assertIsNone(root.get_static_file('/test_http/__manifest__.py'), "File is not static")
        self.assertIsNone(root.get_static_file(f'odoo.com/{uri}'), "No host allowed")
        self.assertIsNone(root.get_static_file(f'http://odoo.com/{uri}'), "No host allowed")

    def test_misc04_rpc_qweb(self):
        jack = new_test_user(self.env, 'jackoneill', context={'lang': 'en_US'})
        milky_way = self.env.ref('test_http.milky_way')

        payload = json.dumps({'jsonrpc': '2.0', 'method': 'call', 'id': None, 'params': {
            'service': 'object', 'method': 'execute', 'args': [
                get_db_name(), jack.id, 'jackoneill', 'test_http.galaxy', 'render', milky_way.id,
            ],
        }})

        for method in (self.db_url_open, self.nodb_url_open):
            with self.subTest(method=method.__name__):
                with mute_logger('odoo.addons.rpc.controllers.jsonrpc'):
                    res = method('/jsonrpc', data=payload, headers=CT_JSON)
                res.raise_for_status()

                res_rpc = res.json()
                self.assertNotIn('error', res_rpc.keys(), res_rpc.get('error', {}).get('data', {}).get('message'))
                self.assertIn(milky_way.name, res_rpc['result'], "QWeb template was correctly rendered")

    def test_misc05_geoip(self):
        res = self.nodb_url_open('/test_http/geoip')
        res.raise_for_status()
        self.assertEqual(res.json(), {
            'city': None,
            'country_code': None,
            'country_name': None,
            'latitude': None,
            'longitude': None,
            'region': None,
            'time_zone': None,
        })

        # Fake client IP using proxy_mode and a forged X-Forwarded-For http header
        headers = {
            'Host': '',
            'X-Forwarded-For': TEST_IP,
            'X-Forwarded-Host': 'odoo.com',
            'X-Forwarded-Proto': 'https',
        }
        with patch.dict(config.options, {'proxy_mode': True}):
            res = self.nodb_url_open('/test_http/geoip', headers=headers)
            res.raise_for_status()
            self.assertEqual(res.json(), {
                'city': None,
                'country_code': 'FR',
                'country_name': 'France',
                'latitude': 48.8582,
                'longitude': 2.3387,
                'region': None,
                'time_zone': 'Europe/Paris',
            })

    def test_misc06_upload_file_retry(self):
        file = StringIO("Hello world!")
        with patch.object(test_http.controllers, 'should_fail', True):
            res = self.url_open('/test_http/upload_file', files={'ufile': file})
            res.raise_for_status()
            self.assertEqual(res.text, file.getvalue())

    def test_misc07_robotstxt(self):
        self.nodb_url_open('/robots.txt').raise_for_status()

    def test_misc08_concurrency_error(self):
        with (
            self.assertLogs('odoo.http') as log_catcher,
            patch.object(test_http.controllers, 'should_fail', True),
        ):
            self.url_open('/test_http/concurrency_error').raise_for_status()
        self.assertIn("A dummy concurrency error occurred", log_catcher.output[0])

    def test_misc09_webversion(self):
        res = self.nodb_url_open('/web/version')
        res.raise_for_status()
        self.assertEqual(res.headers.get('Content-Type'), 'application/json; charset=utf-8')
        self.assertEqual(set(res.json()), {'version', 'version_info'})

    def test_misc10_request_uri_too_long(self):
        response = self.url_open('/' + 'a' * 95536)
        self.assertIn(HTTPStatus(response.status_code), (
            HTTPStatus.REQUEST_URI_TOO_LONG,
            HTTPStatus.REQUEST_HEADER_FIELDS_TOO_LARGE,
        ))

    def test_misc11_primary_database_unreachable(self):
        cursor = self.registry.cursor

        def primary_down_cursor(readonly=False):
            if not readonly:
                # Simulate a primary database that refuses new connections.
                raise psycopg2.OperationalError("FATAL:  the database system is shutting down\n")
            return cursor(readonly=readonly)

        self.authenticate("demo", "demo")
        write_partner = {
            "jsonrpc": "2.0",
            "id": 1,
            "params": {
                "model": "res.partner",
                "method": "write",
                "args": [self.partner_demo.ids, {"name": "Marc Demo"}],
                "kwargs": {},
            },
        }
        for url, payload in (
            ("/test_http/greeting-public?readonly=0", None),
            ("/web/dataset/call_kw/res.partner/write", write_partner),
        ):
            with (
                self.subTest(url=url),
                patch.object(self.registry, "cursor", primary_down_cursor),
                self.assertLogs("odoo.http", "WARNING") as capture,
            ):
                res = self.url_open(url, json=payload)
                self.assertEqual(res.status_code, HTTPStatus.SERVICE_UNAVAILABLE)
                self.assertNotIn("Traceback", res.text)
                self.assertNotIn("the database system is shutting down", res.text)
                self.assertEqual(capture.output, [
                    Like("WARNING:odoo.http:Cannot open a read/write cursor\nTraceback...the database system is shutting down"),
                ])

    def test_misc12_log_response_body_size(self):
        expected_body = b"Tek'ma'te"
        for url, transfer_encoding in (
            ('/test_http/greeting', None),
            ('/test_http/greeting-stream', 'chunked'),
        ):
            with (
                self.subTest(url=url),
                self.assertLogs('odoo.http.server', logging.INFO) as capture,
            ):
                res = self.nodb_url_open(url)
                res.raise_for_status()
                self._wait_remaining_requests()  # the access log is emitted after the body is sent
            self.assertEqual(res.content, expected_body)
            self.assertEqual(res.headers.get('Transfer-Encoding'), transfer_encoding)
            self.assertEqual(len(capture.records), 1)
            self.assertEqual(capture.records[0].http_response_body, len(expected_body))

    def test_misc13_close_response_iterable(self):
        # PEP-3333: If the iterable returned by the application has a close() method,
        # the server or gateway must call that method upon completion of the current request
        for url, message in (
            ('/test_http/greeting-call-on-close', 'call_on_close'),
            ('/test_http/greeting-iter-not-body', 'close'),
        ):
            with (
                self.subTest(url=url),
                self.assertLogs('odoo.addons.test_http.controllers', logging.INFO) as capture,
            ):
                res = self.nodb_url_open(url)
                res.raise_for_status()
                self._wait_remaining_requests()
            self.assertEqual(res.content, b"Tek'ma'te")
            self.assertEqual(capture.output, [
                f'INFO:odoo.addons.test_http.controllers:{message}',
            ])

    def test_misc14_server_timing(self):
        self.authenticate('demo', 'demo')
        url = f"/test_http/{self.env.ref('test_http.milky_way').id}"
        with patch.object(config, 'options', config.options.new_child({'dev_mode': []})):
            res = self.db_url_open(url)
            self.assertEqual(res.status_code, 200)
            self.assertNotIn('Server-Timing', res.headers)

        with patch.object(config, 'options', config.options.new_child({'dev_mode': ['server-timing']})):
            res = self.db_url_open(url)
            self.assertEqual(res.status_code, 200)
            timing = res.headers['Server-Timing']
            match = re.fullmatch(
                r'sql;dur=(\d+\.\d+);desc="SQL queries \([1-9]\d*\)", '
                r'non-sql;dur=(\d+\.\d+), total;dur=(\d+\.\d+)', timing,
            )
            self.assertIsNotNone(match, timing)
            sql, non_sql, total = map(float, match.groups())
            self.assertAlmostEqual(sql + non_sql, total, delta=0.002)

            res = self.db_url_open('/test_http/missing')
            self.assertEqual(res.status_code, 404)
            self.assertIn('Server-Timing', res.headers)


@tagged('post_install', '-at_install')
class TestHttpCors(TestHttpBase):
    def test_cors0_http_default(self):
        res_opt = self.url_open(f'{self.base_url()}/test_http/cors_http_default', timeout=10, method='OPTIONS')
        self.assertIn(res_opt.status_code, (200, 204))
        self.assertEqual(res_opt.headers.get('Access-Control-Allow-Origin'), '*')
        self.assertEqual(res_opt.headers.get('Access-Control-Allow-Methods'), 'GET, POST')
        self.assertEqual(res_opt.headers.get('Access-Control-Max-Age'), '86400')  # one day
        self.assertEqual(res_opt.headers.get('Access-Control-Allow-Headers'), 'Origin, X-Requested-With, Content-Type, Accept, Authorization, Range')

        res_get = self.url_open('/test_http/cors_http_default')
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual(res_get.headers.get('Access-Control-Allow-Origin'), '*')
        self.assertEqual(res_get.headers.get('Access-Control-Allow-Methods'), 'GET, POST')

    def test_cors1_http_methods(self):
        res_opt = self.url_open(f'{self.base_url()}/test_http/cors_http_methods', timeout=10, method='OPTIONS')
        self.assertIn(res_opt.status_code, (200, 204))
        self.assertEqual(res_opt.headers.get('Access-Control-Allow-Origin'), '*')
        self.assertEqual(res_opt.headers.get('Access-Control-Allow-Methods'), 'GET, PUT')
        self.assertEqual(res_opt.headers.get('Access-Control-Max-Age'), '86400')  # one day
        self.assertEqual(res_opt.headers.get('Access-Control-Allow-Headers'), 'Origin, X-Requested-With, Content-Type, Accept, Authorization, Range')

        res_post = self.url_open('/test_http/cors_http_methods')
        self.assertEqual(res_post.status_code, 200)
        self.assertEqual(res_post.headers.get('Access-Control-Allow-Origin'), '*')
        self.assertEqual(res_post.headers.get('Access-Control-Allow-Methods'), 'GET, PUT')

    def test_cors2_json(self):
        res_opt = self.url_open(f'{self.base_url()}/test_http/cors_json', timeout=10, method='OPTIONS')
        self.assertIn(res_opt.status_code, (200, 204), res_opt.text)
        self.assertEqual(res_opt.headers.get('Access-Control-Allow-Origin'), '*')
        self.assertEqual(res_opt.headers.get('Access-Control-Allow-Methods'), 'POST')
        self.assertEqual(res_opt.headers.get('Access-Control-Max-Age'), '86400')  # one day
        self.assertEqual(res_opt.headers.get('Access-Control-Allow-Headers'), 'Origin, X-Requested-With, Content-Type, Accept, Authorization, Range')

        res_post = self.url_open('/test_http/cors_json', data=json.dumps({'params': {}}), headers=CT_JSON)
        self.assertEqual(res_post.status_code, 200)
        self.assertEqual(res_post.headers.get('Access-Control-Allow-Origin'), '*')
        self.assertEqual(res_post.headers.get('Access-Control-Allow-Methods'), 'POST')


@tagged('post_install', '-at_install')
class TestHttpEnsureDb(TestHttpBase):
    def setUp(self):
        super().setUp()
        self.db_list = ['db0', 'db1']

    def test_ensure_db0_db_selector(self):
        for url in ('/web', '/test_http/ensure_db'):
            with self.subTest(url=url):
                res = self.multidb_url_open(url)
                res.raise_for_status()
                self.assertEqual(res.status_code, 303)
                self.assertURLEqual(res.headers.get('Location'), '/web/database/selector')

    def test_ensure_db1_grant_db(self):
        res = self.multidb_url_open('/test_http/ensure_db?db=db0')
        res.raise_for_status()
        self.assertEqual(res.status_code, 302)
        self.assertURLEqual(res.headers.get('Location'), '/test_http/ensure_db?db=db0')
        self.assertEqual(res.session['db'], 'db0')

        # follow the redirection
        res = self.multidb_url_open('/test_http/ensure_db')
        res.raise_for_status()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.text, 'db0')

    def test_ensure_db2_use_session_db(self):
        self.authenticate(None, None, session_extra={'db': 'db0'})
        res = self.multidb_url_open('/test_http/ensure_db')
        res.raise_for_status()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.text, 'db0')

    def test_ensure_db3_change_db(self):
        self.authenticate(None, None, session_extra={'db': 'db0'})
        res = self.multidb_url_open('/test_http/ensure_db?db=db1')
        res.raise_for_status()
        self.assertEqual(res.status_code, 302)
        self.assertURLEqual(res.headers.get('Location'), '/test_http/ensure_db?db=db1')
        self.assertNotEqual(self.session.sid, res.session.sid)
        self.assertEqual(res.session['db'], 'db1')
        self.assertEqual(res.session['uid'], None)

        # follow redirection
        self.opener.cookies.set("session_id", res.session.sid, domain=HOST)
        res = self.multidb_url_open('/test_http/ensure_db')
        res.raise_for_status()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.text, 'db1')

    def test_ensure_db4_unicode(self):
        self.db_list = ["basededonnée1", "basededonnée2"]  # é matters

        res = self.multidb_url_open('/test_http/ensure_db?db=basededonnée1')
        res.raise_for_status()
        self.assertEqual(res.status_code, 302)
        self.assertURLEqual(
            res.headers.get('Location'),
            '/test_http/ensure_db?db=basededonnée1')
        self.assertEqual(res.session['db'], 'basededonnée1')

        # follow the redirection
        res = self.multidb_url_open('/test_http/ensure_db')
        res.raise_for_status()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.text, 'basededonnée1')


@tagged('at_install', '-post_install')
class TestContentDisposition(BaseCase):

    def test_content_disposition(self):
        """ Test that content_disposition filename conforms to RFC 6266, RFC 5987 """
        assertions = [
            ('foo bar.xls', 'foo%20bar.xls', 'Space character'),
            ('foo(bar).xls', 'foo%28bar%29.xls', 'Parenthesis'),
            ('foo<bar>.xls', 'foo%3Cbar%3E.xls', 'Angle brackets'),
            ('foo[bar].xls', 'foo%5Bbar%5D.xls', 'Brackets'),
            ('foo{bar}.xls', 'foo%7Bbar%7D.xls', 'Curly brackets'),
            ('foo@bar.xls', 'foo%40bar.xls', 'At sign'),
            ('foo,bar.xls', 'foo%2Cbar.xls', 'Comma sign'),
            ('foo;bar.xls', 'foo%3Bbar.xls', 'Semicolon sign'),
            ('foo:bar.xls', 'foo%3Abar.xls', 'Colon sign'),
            ('foo\\bar.xls', 'foo%5Cbar.xls', 'Backslash sign'),
            ('foo"bar.xls', 'foo%22bar.xls', 'Double quote sign'),
            ('foo/bar.xls', 'foo%2Fbar.xls', 'Slash sign'),
            ('foo?bar.xls', 'foo%3Fbar.xls', 'Question mark'),
            ('foo=bar.xls', 'foo%3Dbar.xls', 'Equal sign'),
            ('foo*bar.xls', 'foo%2Abar.xls', 'Star sign'),
            ("foo'bar.xls", 'foo%27bar.xls', 'Single-quote sign'),
            ('foo%bar.xls', 'foo%25bar.xls', 'Percent sign'),
        ]
        for filename, pct_encoded, hint in assertions:
            self.assertEqual(content_disposition(filename), f"attachment; filename*=UTF-8''{pct_encoded}", f'{hint} should be percent encoded')


@tagged('-at_install', 'post_install')
class TestFragmentToQueryString(TestHttpBase):
    def test_fragment_to_query_string(self):
        # This tests several behavior of `fragment_to_query_string`.
        # To avoid starting a chrome headless client for each test,
        # we plug the controllers into each other via
        # `request.redirect`.
        # The real tests happens in the controllers.
        fake_success = "console.log('test successful')"
        test_start = '/test_http/f2qs/step1/no-operation-to-perform?race=Asgard'
        with self.assertLogs(
            'odoo.addons.test_http.controllers.test_fragment_to_query_string',
            logging.INFO,
        ) as capture:
            self.browser_js(test_start, fake_success)

        # Ensure all controllers ran
        self.assertEqual(
            [
                Like('...step 1: passed...'),
                Like('...step 2: passed...'),
                Like('...step 3: passed...'),
                Like('...step 4: passed...'),
                Like('...step 5: passed...'),
                Like('...step 6: passed...'),
            ],
            capture.output,
            "It seems all the controller testing fragment_to_query_string weren't run.",
        )


@tagged('-at_install', 'post_install')
class TestConcealDebugTraceback(TestHttpBase):
    def test_conceal_debug_traceback(self):
        for exception, is_suppressed in [
            ('ValueError', True),  # listed in conceal_debug_traceback()
            ('AccessDenied', True),  # always concealed
            ('UserError', False),  # not listed
        ]:
            with self.assertLogs('odoo.http', 'ERROR') as log_capture:
                res = self.url_open(f'/test_http/suppress-traceback/{exception}')
                self.assertNotEqual(res.status_code, 200)

                # The traceback can be suppressed in the response debug
                if is_suppressed:
                    self.assertNotIn("Traceback", res.json()['debug'])
                else:
                    self.assertIn("Traceback", res.json()['debug'])

            # The traceback is always logged
            self.assertEqual(log_capture.output, [
                Like(f'...Traceback...\n{exception}: error message'),
            ])

        s = conceal_debug_traceback(ZeroDivisionError)
        try:
            with s:
                1 / 0
        except ZeroDivisionError as exc:
            self.assertEqual(
                serialize_exception(exc)['debug'],
                "ZeroDivisionError: division by zero\n",
                "The traceback must be concealed from the debug")

        try:
            with s:
                [][0]  # ruff: ignore[potential-index-error]
        except IndexError as exc:
            self.assertEqual(
                serialize_exception(exc)['debug'],
                Like("""\
Traceback (most recent call last):
  File ".../odoo/addons/test_http/tests/test_misc.py", line ..., in test_conceal_debug_traceback
    [][0]  # ruff: ignore[potential-index-error]
...IndexError: list index out of range
"""),
                "The traceback must be visible in the debug")
