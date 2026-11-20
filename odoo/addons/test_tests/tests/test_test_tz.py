# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import UTC, date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from odoo.tests.common import (
    HOSTILE_TZ_AHEAD,
    HOSTILE_TZ_BEHIND,
    TransactionCase,
    _test_tz_day,
    get_test_tz,
    tagged,
)
from odoo.tools import config


@tagged('post_install', '-at_install')
class TestTestTz(TransactionCase):

    def test_get_test_tz(self):
        for test_tz, expected in (('', None), ('Europe/Brussels', 'Europe/Brussels')):
            with self.subTest(test_tz=test_tz), patch.dict(config.options, {'test_tz': test_tz}):
                self.assertEqual(get_test_tz.__wrapped__(), expected)

    def test_get_test_tz_hostile(self):
        for utc_now, expected in (
            (datetime(2017, 1, 12, 0, 0, tzinfo=UTC), HOSTILE_TZ_BEHIND),
            (datetime(2017, 1, 12, 9, 59, tzinfo=UTC), HOSTILE_TZ_BEHIND),
            (datetime(2017, 1, 12, 10, 0, tzinfo=UTC), HOSTILE_TZ_AHEAD),
            (datetime(2017, 1, 12, 23, 59, tzinfo=UTC), HOSTILE_TZ_AHEAD),
        ):
            with (
                self.subTest(utc_now=utc_now),
                patch.dict(config.options, {'test_tz': 'hostile'}),
                patch('odoo.tests.common.real_time', return_value=utc_now.timestamp()),
            ):
                test_tz = get_test_tz.__wrapped__()
                self.assertEqual(test_tz, expected)
                self.assertNotEqual(utc_now.astimezone(ZoneInfo(test_tz)).date(), utc_now.date())

    def test_test_tz_day(self):
        for test_tz in ('Pacific/Kiritimati', 'Pacific/Pago_Pago', 'Europe/Brussels', 'Asia/Kathmandu', 'America/New_York'):
            for day in (date(2017, 1, 12), date(2017, 7, 12)):
                for value in (day, day.isoformat()):
                    with self.subTest(test_tz=test_tz, value=value), patch('odoo.tests.common.get_test_tz', return_value=test_tz):
                        frozen = _test_tz_day(value)
                        self.assertNotEqual(frozen.date(), day)
                        self.assertEqual(frozen.replace(tzinfo=UTC).astimezone(ZoneInfo(test_tz)).date(), day)

        with patch('odoo.tests.common.get_test_tz', return_value='Pacific/Kiritimati'):
            self.assertEqual(_test_tz_day('2017-01-12'), datetime(2017, 1, 11, 17, 0))
        with patch('odoo.tests.common.get_test_tz', return_value='Europe/London'):
            self.assertEqual(_test_tz_day('2017-01-12'), datetime(2017, 1, 12, 0, 0))

    def test_test_tz_day_kept(self):
        for test_tz in (None, 'Pacific/Kiritimati'):
            for value in (None, '2017-01-12 10:00', 'Jan 2th, 2021', datetime(2017, 1, 12, 10, 0)):
                with self.subTest(test_tz=test_tz, value=value), patch('odoo.tests.common.get_test_tz', return_value=test_tz):
                    self.assertEqual(_test_tz_day(value), value)
        with patch('odoo.tests.common.get_test_tz', return_value=None):
            self.assertEqual(_test_tz_day('2017-01-12'), '2017-01-12')
            self.assertEqual(_test_tz_day(date(2017, 1, 12)), date(2017, 1, 12))

    def test_mock_datetime_and_now(self):
        with (
            patch('odoo.tests.common.get_test_tz', return_value='Pacific/Kiritimati'),
            self.mock_datetime_and_now('2017-01-12'),
        ):
            self.assertEqual(datetime.now(), datetime(2017, 1, 11, 17, 0))
            self.assertEqual(self.env.cr.now(), datetime(2017, 1, 11, 17, 0))


@tagged('post_install', '-at_install')
class TestSetupTestTz(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_test_tz('Pacific/Kiritimati')

    def test_setup_test_tz(self):
        self.assertEqual(self.env.user.tz, 'Pacific/Kiritimati')
        self.assertEqual(self.env.ref('base.user_admin').tz, 'Pacific/Kiritimati')
        self.assertFalse(self.env.ref('base.public_user').tz)
        self.assertEqual(self.env['res.partner'].create({'name': 'Partner'}).tz, 'Pacific/Kiritimati')
        partner = self.env['res.partner'].with_context(tz='Asia/Tokyo').create({'name': 'Partner'})
        self.assertEqual(partner.tz, 'Asia/Tokyo')
