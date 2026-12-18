# Part of Odoo. See LICENSE file for full copyright and licensing details.

from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command, SUPERUSER_ID
from odoo.http._facade import HTTPRequest
from odoo.http.requestlib import Request
from odoo.http.session import (
    DEVICE_ACTIVITY_UPDATE_FREQUENCY,
    SESSION_LIFETIME,
    finalize,
    session_store,
    update_device_fingerprint,
)
from odoo.tests import tagged
from odoo.tools import config, mute_logger

from .test_common import TestHttpBase
from odoo.addons.test_http.utils import (
    TEST_IP,
    USER_AGENT_android_chrome,
    USER_AGENT_linux_chrome,
    USER_AGENT_linux_firefox,
)


@tagged('at_install', '-post_install')
class TestDevice(TestHttpBase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.Session = cls.env['res.session']
        cls.Device = cls.env['res.device']
        cls.DeviceLog = cls.env['res.device.log']

        cls.user_admin = cls.env.ref('base.user_admin')
        cls.user_internal = cls.env['res.users'].create({
            'login': 'internal',
            'password': 'internal',
            'name': 'Internal',
            'email': 'internal@example.com',
            'group_ids': [Command.set([cls.env.ref('base.group_user').id])],
        })

        cls.DeviceLog.search([]).unlink()

    def authenticate(self, login, password, *, browser=None, session_extra=None):
        if session_extra is None:
            session_extra = {}
        session_extra.setdefault('_trace_disable', False)
        return super().authenticate(login, password, browser=browser, session_extra=session_extra)

    def hit(self, time, endpoint, headers=None, ip=None, allow_redirects=True):
        if ip:
            headers = headers or {}
            headers = {
                **headers,
                'Host': '',
                'X-Forwarded-For': ip,
                'X-Forwarded-Host': 'odoo.com',
                'X-Forwarded-Proto': 'https',
            }
        with freeze_time(time), \
            patch.dict(config.options, {'proxy_mode': bool(ip)}):
            return self.url_open(url=endpoint, headers=headers, allow_redirects=allow_redirects)

    def info_device(self, device):
        return {
            'ip_address': device['ip_address'],
            'user_agent': device['user_agent'],
            'elapsed_time': device['last_activity'] - device['first_activity'],
        }

    def get_devices(self, user=None):
        self.DeviceLog.flush_model()
        self.Device.invalidate_model()
        self.Session.invalidate_model()

        domain = [('user_id', '=', user.id)] if user else []
        session_ids = self.Session.search(domain)
        device_ids = session_ids.device_ids  # To have the order `last_activity desc`
        device_log_ids = self.DeviceLog.search(domain)
        return session_ids, device_ids, device_log_ids

    # --------------------
    # DETECTION
    # --------------------

    def test_detection_device_readonly(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(res.session['_devices']), 1)

    def test_detection_device_no_readonly(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(res.session['_devices']), 1)

    def test_detection_user_public(self):
        self.authenticate(None, None)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 0)
        self.assertEqual(len(devices), 0)
        self.assertEqual(len(logs), 0)
        self.assertEqual(len(res.session['_devices']), 0)

    def test_detection_device_readonly_then_no_readonly(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(res.session['_devices']), 1)

        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(res.session['_devices']), 1)

    def test_detection_device_according_to_time(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(res.session['_devices']), 1)

        device_1 = next(iter(res.session['_devices'].values()))
        self.assertEqual(self.info_device(device_1)['elapsed_time'], 0)

        res = self.hit('2024-01-01 08:30:00', '/test_http/greeting-public?readonly=0')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(res.session['_devices']), 1)

        device_1 = next(iter(res.session['_devices'].values()))
        self.assertEqual(self.info_device(device_1)['elapsed_time'], 0)  # No trace update (< 3600 sec)

        res = self.hit('2024-01-01 09:00:00', '/test_http/greeting-public?readonly=0')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 2)
        self.assertEqual(len(res.session['_devices']), 1)

        device_1 = next(iter(res.session['_devices'].values()))
        self.assertEqual(self.info_device(device_1)['elapsed_time'], 3600)

        res = self.hit('2024-01-01 10:00:00', '/test_http/greeting-public?readonly=0')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 3)
        self.assertEqual(len(res.session['_devices']), 1)

        device_1 = next(iter(res.session['_devices'].values()))
        self.assertEqual(self.info_device(device_1)['elapsed_time'], 7200)

    def test_detection_device_according_to_useragent(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)

        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome})

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(res.session['_devices']), 1)

        device_1 = next(iter(res.session['_devices'].values()))
        self.assertEqual(self.info_device(device_1)['user_agent'], USER_AGENT_linux_chrome)

        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_firefox})

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 2)
        self.assertEqual(len(logs), 2)
        self.assertEqual(len(res.session['_devices']), 2)

        _, device_2 = res.session['_devices'].values()
        self.assertEqual(self.info_device(device_2)['user_agent'], USER_AGENT_linux_firefox)

    def test_detection_device_according_to_ipaddress(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0')

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(res.session['_devices']), 1)

        res = self.hit('2024-01-01 08:00:01', '/test_http/greeting-public?readonly=0', ip=TEST_IP)

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 2)
        self.assertEqual(len(logs), 2)
        self.assertEqual(len(res.session['_devices']), 2)

        device_1, device_2 = res.session['_devices'].values()
        self.assertNotEqual(self.info_device(device_1)['ip_address'], TEST_IP)
        self.assertEqual(self.info_device(device_2)['ip_address'], TEST_IP)

        localized_device = devices.filtered(lambda device: device.ip_address == TEST_IP)
        self.assertEqual(localized_device.country, 'France')

    def test_detection_usurpation_sid(self):
        session = self.authenticate(self.user_internal.login, self.user_internal.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0')

        self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0', headers={'session_id': session.sid}, ip=TEST_IP)
        self.assertEqual(len(self.user_internal.session_ids), 1)
        self.assertEqual(len(self.user_internal.session_ids.device_ids), 2)

    def test_detection_devices_according_to_time_useragent(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome})
        self.assertEqual(len(self.user_admin.session_ids), 1)
        self.assertEqual(len(self.user_admin.session_ids.device_ids), 1)

        self.hit('2024-01-01 09:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome})
        self.assertEqual(len(self.user_admin.session_ids), 1)
        self.assertEqual(len(self.user_admin.session_ids.device_ids), 1)

        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_firefox})
        self.assertEqual(len(self.user_admin.session_ids), 1)
        self.assertEqual(len(self.user_admin.session_ids.device_ids), 2)

        self.hit('2024-01-01 09:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_firefox})
        self.assertEqual(len(self.user_admin.session_ids), 1)
        self.assertEqual(len(self.user_admin.session_ids.device_ids), 2)

    def test_detection_devices_according_to_user_or_admin(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0')
        self.hit('2024-01-01 09:00:00', '/test_http/greeting-public?readonly=0')
        self.authenticate(self.user_internal.login, self.user_internal.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0')
        self.hit('2024-01-01 09:00:00', '/test_http/greeting-public?readonly=0')

        self.assertEqual(len(self.user_admin.session_ids), 1)
        self.assertEqual(len(self.user_admin.session_ids.device_ids), 1)
        self.assertEqual(len(self.user_internal.session_ids), 1)
        self.assertEqual(len(self.user_internal.session_ids.device_ids), 1)

        sessions_seen_from_admin = self.Session.with_user(self.user_admin).search([])
        sessions_seen_from_internal = self.Session.with_user(self.user_internal).search([])
        self.assertEqual(len(sessions_seen_from_admin), 2)
        self.assertEqual(len(sessions_seen_from_admin.device_ids), 2)
        self.assertEqual(len(sessions_seen_from_internal), 1)
        self.assertEqual(len(sessions_seen_from_internal.device_ids), 1)

    def test_differentiate_computer_and_mobile(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome})
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_android_chrome})

        devices = self.user_admin.session_ids.device_ids
        laptop_device = devices.filtered(lambda device: device.device_type == 'computer')
        mobile_device = devices.filtered(lambda device: device.device_type == 'mobile')
        self.assertEqual(len(laptop_device), 1)
        self.assertEqual(len(mobile_device), 1)

    def test_retrieve_linked_ip_addresses(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', ip='193.0.3.43')
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', ip='192.0.2.42')
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', ip='191.0.1.41')

        self.assertCountEqual(
            self.user_admin.session_ids.device_ids.mapped('ip_address'),
            ['193.0.3.43', '192.0.2.42', '191.0.1.41'],
        )

    def test_retrieve_linked_ip_addresses_according_to_devices(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome}, ip='193.0.3.43')
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome}, ip='192.0.2.42')
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_firefox}, ip='191.0.1.41')

        devices = self.user_admin.session_ids.device_ids
        device_chrome = devices.filtered(lambda device: device.browser == 'chrome')
        device_firefox = devices.filtered(lambda device: device.browser == 'firefox')
        self.assertCountEqual(device_chrome.mapped('ip_address'), ['193.0.3.43', '192.0.2.42'])
        self.assertCountEqual(device_firefox.mapped('ip_address'), ['191.0.1.41'])

    def test_detection_no_trace_mechanism(self):
        self.authenticate(
            self.user_admin.login,
            self.user_admin.login,
            session_extra={'_trace_disable': True},
        )
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0')
        self.assertEqual(res.status_code, 200)

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 0)
        self.assertEqual(len(devices), 0)
        self.assertEqual(len(logs), 0)
        self.assertEqual(len(res.session['_devices']), 0)

    def test_detection_device_default_order(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome})
        self.hit('2024-01-01 10:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_linux_firefox})
        self.hit('2024-01-01 09:00:00', '/test_http/greeting-public?readonly=0', headers={'User-Agent': USER_AGENT_android_chrome})

        devices = self.user_admin.session_ids.device_ids
        self.assertEqual(
            list(zip(devices.mapped('platform'), devices.mapped('browser'))),
            [('linux', 'firefox'), ('android', 'chrome'), ('linux', 'chrome')],
            "By default, devices should be found from the most recent to the least recent (according to their last activity).",
        )

    def test_detection_device_collapse_ipv6(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', ip='2001:db8:1234:5678:1111:2222:3333:4444')
        self.assertEqual(len(res.session['_devices']), 1)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0', ip='2001:db8:1234:5678:aaaa:bbbb:cccc:dddd')
        self.assertEqual(len(res.session['_devices']), 1)
        collapsed_ip_address = next(iter(res.session['_devices'].values()))['ip_address']
        self.assertEqual(collapsed_ip_address, '2001:db8:1234:5678::/64')

    # --------------------
    # DELETION
    # --------------------

    def test_deletion_device(self):
        """
            A user is authenticated and the administrator
            wants to block his device (and therefore its session).
        """
        self.authenticate(self.user_internal.login, self.user_internal.login)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0')
        self.assertNotIn('/web/login', res.url)

        user_internal_session = self.user_internal.session_ids
        self.assertEqual(len(user_internal_session), 1)

        user_internal_session._revoke()

        res = self.hit('2024-01-01 08:00:01', '/test_http/greeting-user?readonly=0')
        self.assertIn('/web/login', res.url)

    def test_deletion_invalidate_sid(self):
        session = self.authenticate(self.user_internal.login, self.user_internal.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0')

        self.user_internal.session_ids._revoke()

        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0', headers={'session_id': session.sid})
        self.assertIn('/web/login', res.url)

    def test_deletion_specific_device(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome})
        self.hit('2024-01-01 09:00:00', '/test_http/greeting-user?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome})
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome})
        self.hit('2024-01-01 09:00:00', '/test_http/greeting-user?readonly=0', headers={'User-Agent': USER_AGENT_linux_chrome})
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0', headers={'User-Agent': USER_AGENT_linux_firefox})

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 2)
        self.assertEqual(len(devices), 3)
        self.assertEqual(len(logs), 5)

        self.user_admin.session_ids.filtered(
            lambda session: any(device.browser == 'firefox' for device in session.device_ids),
        )._revoke()

        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 5)

        res = self.hit('2024-01-01 08:00:30', '/test_http/greeting-user?readonly=0', headers={'User-Agent': USER_AGENT_linux_firefox})
        self.assertIn('/web/login', res.url)

    # --------------------
    # FILESYSTEM REFLEXION
    # --------------------

    def _create_device_log_for_user(self, session, count):
        for _ in range(count):
            self.DeviceLog.create({
                'session_identifier': session_store().generate_key(),
                'user_id': session.uid,
                'revoked': False,
                'ip_address': TEST_IP,
                'user_agent': USER_AGENT_linux_chrome,
                'first_activity': datetime.now(),
                'last_activity': datetime.now(),
            })

    def test_filesystem_reflexion(self):
        session = self.authenticate(self.user_admin.login, self.user_admin.login)
        with freeze_time('2025-01-01 08:00:00'):
            self._create_device_log_for_user(session, 10)

        session = self.authenticate(self.user_internal.login, self.user_internal.login)
        with freeze_time('2025-01-01 08:00:00'):
            self._create_device_log_for_user(session, 10)

        self.assertEqual(len(self.user_admin.session_ids), 10)
        self.assertEqual(len(self.user_internal.session_ids), 10)

        # Update all device logs
        with freeze_time('2025-02-01 08:00:00'), self.registry.cursor() as cr:
            self.DeviceLog.with_env(self.env(cr=cr))._ResDeviceLog__update_revoked()
        self.env.invalidate_all()
        # Invalidate because:
        # - write on ``res.device.log`` and so we have new values in cache
        # - it depends on the ``res.device.log`` model (updated in database)

        self.assertEqual(len(self.user_admin.session_ids), 0)
        self.assertEqual(len(self.user_internal.session_ids), 0)

    def test_filesystem_reflexion_gc(self):

        @contextmanager
        def freeze_relative_cursor(days=0):
            # before freezing, flush and invalidate the main environment
            self.env.invalidate_all()
            with (
                freeze_time(datetime.now() + timedelta(days=days)),
                self.registry.cursor() as cr,
            ):
                yield cr

        session = self.authenticate(self.user_admin.login, self.user_admin.login)

        with freeze_relative_cursor():
            for i in range(10):
                self.DeviceLog.create({
                    'session_identifier': session.sid,
                    'user_id': session.uid,
                    'revoked': False,
                    'ip_address': TEST_IP,
                    'user_agent': USER_AGENT_linux_chrome,
                    'first_activity': datetime.now(),
                    'last_activity': datetime.now() + timedelta(seconds=i),
                })

        *_, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(logs), 10)

        # Apply Soft GC
        with freeze_relative_cursor() as cr:
            self.DeviceLog.with_env(self.env(cr=cr))._gc_device_log()
        *_, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(logs), 1)

        # Apply Hard GC
        ICP = self.env['ir.config_parameter']
        ICP.set_int('base.res_device_log_retention_days', 10)

        with freeze_relative_cursor(days=11) as cr:
            self.DeviceLog.with_env(self.env(cr=cr))._gc_device_log()
        *_, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(logs), 1, 'Because the session still exists on the filesystem')

        # Revoke the session and mark it revoked in database
        with freeze_relative_cursor(days=(SESSION_LIFETIME / 86400) + 1) as cr:
            self.DeviceLog.with_env(self.env(cr=cr))._ResDeviceLog__update_revoked()

        with freeze_relative_cursor(days=11) as cr:
            self.DeviceLog.with_env(self.env(cr=cr))._gc_device_log()
        *_, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(logs), 0,
            'Because the session is not present on the filesystem '
            'and the last activity has been exceeded'
        )

    # --------------------
    # SPECIFIC USE CASE
    # --------------------

    def test_specific_public_user_write(self):
        """
            A public user who hits a non-readonly route
            does not have to create a session file if there
            are no changes in the session itself.
        """
        self.authenticate(None, None)
        res = self.hit('2024-01-01 08:00:00', '/test_http/greeting-public?readonly=0')

        # As we don't have a uid in the session, we shouldn't go through
        # the session check and therefore we won't go through the device update.
        # `authenticate` method in the test is not the real method.
        # To check that we are not creating a session (by making it dirty),
        # we can check that there is no `_devices`.
        # This means that the device logic will not create a session file
        # (because we are not passing in the `_update_device` logic).
        self.assertFalse(res.session['_devices'])

    def test_keep_user_reference_after_user_deletion(self):
        self.authenticate(self.user_internal.login, self.user_internal.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-public')

        sessions, devices, logs = self.get_devices(self.user_internal)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)
        # `user_id` field must be a recordset
        self.assertEqual(sessions.user_id, self.user_internal)
        self.assertEqual(devices.user_id, self.user_internal)
        self.assertEqual(logs.user_id, self.user_internal.id)

        self.user_internal.unlink()

        self.assertEqual(logs.user_id, self.user_internal.id)

    @mute_logger('odoo.http')
    def test_ensure_log_if_exception(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2026-01-01 08:00:00', '/test_http/raise-exception')
        # Ensure log is inserted even if an exception is raised
        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)

    @mute_logger('odoo.http')
    def test_ensure_single_log_if_retrying(self):
        with patch('time.sleep', return_value=None):
            self.authenticate(self.user_admin.login, self.user_admin.login)
            self.hit('2026-01-01 08:00:00', '/test_http/trigger-retrying')
            # Ensure log is inserted only once if retrying is triggered
            sessions, devices, logs = self.get_devices(self.user_admin)
            self.assertEqual(len(sessions), 1)
            self.assertEqual(len(devices), 1)
            self.assertEqual(len(logs), 1)

    def test_ensure_single_log_if_no_save_session(self):
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2026-01-01 08:00:00', '/test_http/no_save_session')
        self.hit('2026-01-01 08:00:00', '/test_http/no_save_session')
        # Ensure log is inserted only once if we hit a route with `save_session=False`
        sessions, devices, logs = self.get_devices(self.user_admin)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)

    def test_ensure_session_information(self):
        # Scenario:
        # ---------
        # - device A detected at time T0: info A in session + new log A
        # - device B detected at time T1: info B in session + new log B
        # - log B is unlink (or marked as revoked)
        # - device B detected at time T2: nothing ==> `web_read` on `res_users` (see explanation)
        # T2 < T1 + `DEVICE_ACTIVITY_UPDATE_FREQUENCY`
        # - device B detected at time T3: info B updated in session + new log B
        # T3 > T1 + `DEVICE_ACTIVITY_UPDATE_FREQUENCY`

        # Explanation:
        # ------------
        # At this moment, T2, because log A exists, a `res.session` record exists.
        # When we compute information for the `res.session` record, as this record
        # is the current session, we must get the current device.
        # To retrieve the current device, we use the `res.device` model.
        # Unfortunately, no current device is present (because log B has been deleted)
        # and `DEVICE_ACTIVITY_UPDATE_FREQUENCY` has not been exceeded.
        # In this case, we have a current session without current device.

        # Note:
        # -----
        # However, we are certain that there is at least one device for this session record
        # because session records are built with device records.

        self.authenticate(self.user_internal.login, self.user_internal.login)
        self.hit(datetime.now(), '/test_http/greeting-public', headers={'User-Agent': USER_AGENT_linux_chrome})
        self.hit(datetime.now(), '/test_http/greeting-public', headers={'User-Agent': USER_AGENT_linux_firefox})

        sessions, devices, logs = self.get_devices(self.user_internal)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 2)
        self.assertEqual(len(logs), 2)

        logs.filtered(lambda log: log.user_agent == USER_AGENT_linux_firefox).unlink()

        sessions, devices, logs = self.get_devices(self.user_internal)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(len(devices), 1)
        self.assertEqual(len(logs), 1)

        spec = {
            'session_ids': {
                'fields': {
                    # A field which must compute information from user_agent
                    'device_type': {},
                },
            },
        }

        with freeze_time(
            datetime.now() + timedelta(seconds=DEVICE_ACTIVITY_UPDATE_FREQUENCY - 1),
        ):
            res = self.url_open(url='/web/dataset/call_kw',
                json={
                    'params': {
                        'model': 'res.users',
                        'method': 'web_read',
                        'args': [self.user_internal.ids],
                        'kwargs': {'specification': spec},
                    },
                },
                cookies={'session_id': self.opener.cookies['session_id']},
                headers={'User-Agent': USER_AGENT_linux_firefox},
            )
            self.assertNotIn('error', res.json())

    # --------------------
    # LOGIN METHOD
    # --------------------

    def test_login_method(self):
        self.authenticate(None, None)
        self.url_open('/web/login', data={
            'login': self.user_internal.login,
            'password': self.user_internal.login,
            'csrf_token': self.csrf_token(),
        }, allow_redirects=False)
        self.hit(datetime.now(), '/test_http/greeting-user')

        sessions, devices, logs = self.get_devices(self.user_internal)
        self.assertEqual(logs.auth_method, 'password')
        self.assertEqual(devices.auth_method, 'password')
        self.assertFalse(devices.auth_detail)
        self.assertEqual(sessions.auth_method, 'password')
        self.assertFalse(sessions.auth_detail)
        # Check readable label through the res.session selection
        field = sessions._fields['auth_method']
        self.assertEqual(field.convert_to_export(sessions.auth_method, sessions), 'Password')

    def test_login_custom_method(self):
        ResUsers = self.registry['res.users']
        self.patch(ResUsers, '_check_credentials', lambda user, credential, env: {
            'uid': user.id,
            'auth_method': 'custom_auth',
            'auth_detail': 'Auth Detail',
            'mfa': 'default',
        })
        self.patch(ResUsers, '_mfa_type', lambda user: 'custom_mfa')
        self.patch(ResUsers, '_mfa_url', lambda user: '/test_http/mfa')

        # First factor
        self.authenticate(None, None)
        self.url_open('/web/login', data={
            'login': self.user_internal.login,
            'password': self.user_internal.login,
            'csrf_token': self.csrf_token(),
        }, allow_redirects=False)

        # Second factor, as done (e.g. /web/login/totp)
        session = session_store().get(self.opener.cookies['session_id'])
        finalize(session, self.env, mfa_method='custom_mfa', mfa_detail='MFA Detail')
        session_store().save(session)
        self.hit(datetime.now(), '/test_http/greeting-user')

        sessions, _devices, _logs = self.get_devices(self.user_internal)
        self.assertEqual(sessions.auth_method, 'custom_auth')
        self.assertEqual(sessions.auth_detail, 'Auth Detail')
        self.assertEqual(sessions.mfa_method, 'custom_mfa')
        self.assertEqual(sessions.mfa_detail, 'MFA Detail')
        # Check readable label through the res.session selection (no validation, raw value is used)
        field = sessions._fields['auth_method']
        self.assertEqual(field.convert_to_export(sessions.auth_method, sessions), 'custom_auth')

    def test_login_method_skip(self):
        ResUsers = self.registry['res.users']
        self.patch(ResUsers, '_check_credentials', lambda user, credential, env: {
            'uid': user.id, 'auth_method': 'custom_auth', 'mfa': 'skip',
        })
        self.patch(ResUsers, '_mfa_type', lambda user: 'custom_mfa')
        self.patch(ResUsers, '_mfa_url', lambda user: '/test_http/mfa')

        # First factor
        self.authenticate(None, None)
        self.url_open('/web/login', data={
            'login': self.user_internal.login,
            'password': self.user_internal.login,
            'csrf_token': self.csrf_token(),
        }, allow_redirects=False)
        self.hit(datetime.now(), '/test_http/greeting-user')

        sessions, _devices, _logs = self.get_devices(self.user_internal)
        self.assertEqual(sessions.auth_method, 'custom_auth')
        self.assertEqual(sessions.mfa_method, 'skip')

    def test_relogin_on_same_device_creates_new_log(self):
        # A new session must not reuse device state from the previous session on
        # the same browser/ip.
        self.authenticate(None, None)
        for expected_logs in (1, 2):
            response = self.url_open('/web/login', data={
                'login': self.user_internal.login,
                'password': self.user_internal.login,
                'csrf_token': self.csrf_token(),
            }, allow_redirects=False)
            self.assertEqual(response.status_code, 303)
            self.session = response.session
            self.url_open('/test_http/greeting-user')
            _, _, logs = self.get_devices(self.user_internal)
            self.assertEqual(len(logs), expected_logs)
        self.assertEqual(len(set(logs.mapped('session_identifier'))), 2)

    # --------------------
    # FINGERPRINT
    # --------------------

    def test_check_untrusted_device_with_fingerprint(self):
        ICP = self.env['ir.config_parameter']
        ICP.set_bool('base.session_check_device', True)

        TRUSTED_FINGERPRINT = '123456789'
        UA_DEVICE_1 = USER_AGENT_linux_chrome
        UA_DEVICE_2 = USER_AGENT_linux_firefox

        URL = '/test_http/greeting-user?readonly=0'

        class _Request(Request):
            """ Helper to call function with request required """

            def __init__(self, ip_address, user_agent):
                super().__init__(HTTPRequest(environ={
                    'REMOTE_ADDR': ip_address,
                    'HTTP_USER_AGENT': user_agent,
                }))

        self.authenticate(self.user_admin.login, self.user_admin.login)

        res_1 = self.hit('2026-01-01 08:00:00', URL,
            ip=TEST_IP, headers={'User-Agent': UA_DEVICE_1}, allow_redirects=False,
        )
        res_2 = self.hit('2026-01-01 08:00:00', URL,
            ip=TEST_IP, headers={'User-Agent': UA_DEVICE_2}, allow_redirects=False,
        )
        sess_2 = res_2.session

        self.assertEqual(len(sess_2['_devices']), 2, 'All devices are detected')

        self.assertEqual(res_1.status_code, 200, 'First device is always trusted')
        self.assertEqual(res_2.status_code, 303, 'Second device is not trusted, re-authentication requested')
        self.assertURLEqual(res_2.headers.get('Location'), f'/web/session/identity?redirect={URL}')

        device_2 = next(device for device in sess_2['_devices'].values() if device['user_agent'] == UA_DEVICE_2)
        device_2['trusted'] = True
        session_store().save(sess_2)

        res_2 = self.hit('2026-01-01 08:00:00', URL,
            ip=TEST_IP, headers={'User-Agent': UA_DEVICE_2}, allow_redirects=False,
        )
        sess_2 = res_2.session

        self.assertEqual(res_2.status_code, 200, 'Second device must be trusted')

        device_2 = next(device for device in sess_2['_devices'].values() if device['user_agent'] == UA_DEVICE_2)
        device_2['trusted'] = False  # Remove the fact that the second device is verified
        session_store().save(sess_2)

        # Try to validate the second device using fingerprint
        self.assertFalse(sess_2.get('_device_fingerprint'))
        # The first device add a fingerprint for the session
        request_1 = _Request(TEST_IP, UA_DEVICE_1)
        update_device_fingerprint(sess_2, request_1, TRUSTED_FINGERPRINT)
        self.assertTrue(sess_2['_device_fingerprint'])
        # The second device has the correct fingerprint (hypothetical for testing purposes)
        request_2 = _Request(TEST_IP, UA_DEVICE_2)
        update_device_fingerprint(sess_2, request_2, TRUSTED_FINGERPRINT)
        session_store().save(sess_2)

        res_2 = self.hit('2026-01-01 08:00:00', URL,
            ip=TEST_IP, headers={'User-Agent': UA_DEVICE_2}, allow_redirects=False,
        )
        self.assertEqual(res_2.status_code, 200, 'Second device must be trusted')

    def test_ensure_session_information_after_become_superuser(self):
        # Scenario:
        # ---------
        # - admin is detected on device D at time T0: new log (admin, sid S, D)
        # - admin uses "Become Superuser" (`/web/become`): `session.uid` is switched
        #   in place, the session is not rotated, the session identifier S is kept
        # - device D is detected at time T1 > T0 + `DEVICE_ACTIVITY_UPDATE_FREQUENCY`:
        #   new log (superuser, sid S, D)
        # - the user reads the sessions of admin from device D
        #
        # There is now one `res.device` per user for the same session identifier,
        # ip address and user agent, and both of them are current devices.
        # The information of a `res.session` must only come from its own user's devices.
        headers = {'User-Agent': USER_AGENT_linux_chrome}
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0', headers=headers)
        self.hit('2024-01-01 08:01:00', '/web/become', headers=headers, allow_redirects=False)
        self.hit('2024-01-01 09:01:00', '/test_http/greeting-user?readonly=0', headers=headers)

        sessions, _devices, logs = self.get_devices()
        self.assertEqual(len(set(logs.mapped('session_identifier'))), 1, "A single browser session")
        self.assertCountEqual(logs.mapped('user_id'), [self.user_admin.id, SUPERUSER_ID])
        self.assertEqual(len(sessions), 2, "One `res.session` per user for the same session identifier")

        with freeze_time('2024-01-01 09:02:00'):
            res = self.url_open(url='/web/dataset/call_kw',
                json={
                    'params': {
                        'model': 'res.users',
                        'method': 'web_read',
                        'args': [self.user_admin.ids],
                        'kwargs': {'specification': {'session_ids': {'fields': {'user_agent': {}}}}},
                    },
                },
                headers=headers,
            )
        result = res.json()
        self.assertNotIn('error', result, result.get('error', {}).get('data', {}).get('message'))
        [admin_session] = result['result'][0]['session_ids']
        self.assertEqual(admin_session['user_agent'], USER_AGENT_linux_chrome)

    def test_ensure_session_information_in_onchange(self):
        # The sessions of a user are read on a new record during an onchange
        # of the user form: `session.user_id` is then a new record.
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.hit('2024-01-01 08:00:00', '/test_http/greeting-user?readonly=0',
                 headers={'User-Agent': USER_AGENT_linux_chrome})

        result = self.user_admin.onchange(
            {'name': 'Mitchell Admin 2'}, ['name'],
            {'name': {}, 'session_ids': {'fields': {'user_agent': {}}}},
        )
        self.assertEqual(result['value'], {}, "The sessions are not changed by the onchange")
