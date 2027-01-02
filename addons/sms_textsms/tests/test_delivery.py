from datetime import datetime, timedelta
from unittest.mock import patch

import requests
from freezegun import freeze_time

from odoo.addons.sms_textsms.tests.common import TEXTSMS_LOGGER, TextSMSCommon
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class TestTextSMSDelivery(TextSMSCommon):

    SENT_DATE = datetime(2026, 12, 26, 12, 0, 0)

    def setUp(self):
        super().setUp()
        self.env['sms.tracker'].search([('sms_textsms_next_check', '!=', False)]).sms_textsms_next_check = False

    def _run_job(self, handler=None, **delay):
        """ Run the job some time after sending.

        :return: requested message IDs """
        with freeze_time(self.SENT_DATE + timedelta(**delay)), self.mock_textsms(handler) as calls:
            self.env['sms.tracker']._cron_fetch_textsms_reports()
        self.assertTrue(all(service == 'getdlr' for service, _params, _request in calls))
        return [params['messageID'] for _service, params, _request in calls]

    def _send(self):
        with freeze_time(self.SENT_DATE), self.mock_textsms():
            return self._send_to_partner()

    def _create_trackers(self, company, count):
        trackers = self.env['sms.tracker'].create([
            {'sms_uuid': f'{company.id}-{index}'} for index in range(count)
        ])
        with freeze_time(self.SENT_DATE):
            for index, tracker in enumerate(trackers):
                tracker._set_textsms_message(f'{company.id}-{index}', company)
        return trackers

    def _waiting(self, service, params):
        return self._get_textsms_report(params['messageID'], 'SentToNetwork')

    def test_cron_active(self):
        cron = self.env.ref('sms_textsms.ir_cron_textsms_delivery_reports')
        self.assertTrue(cron.active)
        self.assertEqual((cron.interval_number, cron.interval_type), (15, 'minutes'))

    def test_message_id_saved(self):
        notification = self._send()
        self.assertRecordValues(notification.sms_tracker_ids, [{
            'sms_textsms_company_id': self.company.id,
            'sms_textsms_message_id': 'id_254700000000',
            'sms_textsms_next_check': self.SENT_DATE + timedelta(minutes=15),
            'sms_textsms_sent_date': self.SENT_DATE,
        }])

    def test_no_tracker_created(self):
        count = self.env['sms.tracker'].search_count([])
        with self.mock_textsms():
            self._create_sms(3).send()
        self._run_job(hours=1)
        self.assertEqual(self.env['sms.tracker'].search_count([]), count)

    def test_delivered(self):
        notification = self._send()
        self.assertEqual(notification.notification_status, 'pending')
        self.assertEqual(self._run_job(minutes=15), ['id_254700000000'])
        self.assertEqual(notification.notification_status, 'sent')
        self.assertFalse(notification.sms_tracker_ids.sms_textsms_next_check)
        self.assertFalse(self._run_job(hours=1))

    def test_not_final(self):
        """ Only 'delivery-description' matters, unknown values are waiting ones. """
        for reply, is_logged in [
            (self._get_textsms_report('1', 'SentToNetwork'), False),
            (self._get_textsms_report('1', 'SentToNetwork', **{'delivery-time': '2026-12-26 22:54:24'}), False),
            ({'response-code': 1008, 'response-description': 'No Delivery Report'}, False),
            (self._get_textsms_report('1', 'Strange 254700000000'), True),
            (self._get_textsms_report('1', None), True),
            ({'response-code': 1005}, True),
        ]:
            with self.subTest(reply=reply):
                notification = self._send()
                with self.assertLogs(TEXTSMS_LOGGER) if is_logged else self.assertNoLogs(TEXTSMS_LOGGER) as capture:
                    self._run_job(lambda service, params: reply, minutes=15)
                self.assertEqual(notification.notification_status, 'pending')
                self.assertEqual(
                    notification.sms_tracker_ids.sms_textsms_next_check, self.SENT_DATE + timedelta(hours=1))
                if is_logged:
                    self.assertNotIn('254700000000', '\n'.join(capture.output))
                notification.sms_tracker_ids.sms_textsms_next_check = False

    def test_failed(self):
        """ Failed values are not known yet: use a fake one. """
        notification = self._send()
        with patch('odoo.addons.sms_textsms.tools.sms_api.TEXTSMS_FAILED_DESCRIPTIONS', frozenset({'FakeFailure'})):
            self._run_job(lambda service, params: self._get_textsms_report('1', 'FakeFailure'), minutes=15)
        self.assertRecordValues(notification, [{
            'failure_reason': 'FakeFailure',
            'failure_type': 'sms_not_delivered',
            'notification_status': 'exception',
        }])
        self.assertFalse(notification.sms_tracker_ids.sms_textsms_next_check)

    def test_schedule(self):
        """ SMS are only requested at the planned times. """
        self._create_trackers(self.company, 1)
        checks = [
            minutes for minutes in (0, 14, 15, 30, 45, 60, 75, 345, 360, 375, 1425, 1440, 1455, 2865, 2880, 2895, 2970, 4320)
            if self._run_job(self._waiting, minutes=minutes)
        ]
        self.assertEqual(checks, [15, 60, 6 * 60, 24 * 60, 48 * 60])

    def test_schedule_late_job(self):
        tracker = self._create_trackers(self.company, 1)
        self.assertEqual(len(self._run_job(self._waiting, hours=7)), 1)
        self.assertEqual(tracker.sms_textsms_next_check, self.SENT_DATE + timedelta(hours=24), 'Missed checks are skipped')
        self.assertFalse(self._run_job(self._waiting, hours=50), 'Too old')
        self.assertFalse(tracker.sms_textsms_next_check)

    def test_unavailable_company(self):
        """ Stop checking a company on its first failure, without using the checks of its
        SMS, and go on with other companies. """
        for reply in (
            requests.exceptions.ReadTimeout(),
            requests.exceptions.ConnectionError(),
            (502, b'<html>Bad gateway</html>'),
            (401, {'response-code': 1006, 'response-description': 'Invalid credentials'}),
        ):
            with self.subTest(reply=reply):
                self.env['sms.tracker'].search([('sms_textsms_company_id', '!=', False)]).unlink()
                trackers = self._create_trackers(self.company, 10)
                trackers_2 = self._create_trackers(self.company_textsms_2, 3)
                self.commit_calls.clear()

                def handler(service, params):
                    return reply if params['apikey'] == 'fake-api-key-1' else self._waiting(service, params)

                with self.assertLogs(TEXTSMS_LOGGER, level='WARNING') as capture:
                    message_ids = self._run_job(handler, minutes=15)
                self.assertEqual(len(capture.output), 1)
                self.assertEqual(len([m for m in message_ids if m.startswith(f'{self.company.id}-')]), 1)
                self.assertEqual(len([m for m in message_ids if m.startswith(f'{self.company_textsms_2.id}-')]), 3)
                self.assertEqual(
                    set(trackers.mapped('sms_textsms_next_check')), {self.SENT_DATE + timedelta(minutes=15)})
                self.assertEqual(
                    set(trackers_2.mapped('sms_textsms_next_check')), {self.SENT_DATE + timedelta(hours=1)})
                self.assertEqual(self.commit_calls[-1][1], 0, 'The job must not be run again immediately')
                # all SMS are checked once TextSMS is available again
                self.assertEqual(len(self._run_job(self._waiting, minutes=30)), 10)

    def test_out_of_time(self):
        self._create_trackers(self.company, 3)
        times = [100, 100, 0]
        self.patch(self.registry['ir.cron'], '_commit_progress', lambda *args, **kwargs: times.pop(0))
        self.assertEqual(len(self._run_job(self._waiting, minutes=15)), 2)
