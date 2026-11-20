from datetime import date

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestLeaveSplitHalfDays(TransactionCase):
    """Test half days in ``_create_leaves_from_split`` and in the duration of a request.

    A half day of a split becomes a request of its own. Full days stay together in one request.

    The employee works Monday to Friday, 8:00 to 12:00 and 13:00 to 17:00, in UTC. 2026-03-02 is a
    Monday and 2026-03-08 is a Sunday.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.calendar = cls.env['resource.calendar'].create({
            'name': 'Standard 40 hours',
            'attendance_ids': [(5, 0, 0)] + [
                (0, 0, {'dayofweek': str(day), 'hour_from': hour_from, 'hour_to': hour_to})
                for day in range(5)
                for hour_from, hour_to in [(8.0, 12.0), (13.0, 17.0)]
            ],
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Half Day Employee',
            'resource_calendar_id': cls.calendar.id,
            'tz': 'UTC',
        })
        cls.first_type, cls.second_type = cls.env['hr.work.entry.type'].create([{
            'name': name,
            'code': code,
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'half_day',
            'leave_validation_type': 'hr',
        } for name, code in [('First Split Type', 'SPLITTEST1'), ('Second Split Type', 'SPLITTEST2')]])

    def _create_leave(self, date_from, date_to, duration='full', work_entry_type=None):
        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'employee_id': self.employee.id,
            'work_entry_type_id': (work_entry_type or self.first_type).id,
            'request_date_from': date_from,
            'request_date_to': date_to,
            'request_duration': duration,
        })
        self.assertEqual(leave.state, 'confirm')
        return leave.with_context(leave_fast_create=False)

    def _get_pieces(self, leaves):
        return [
            (
                leave.work_entry_type_id,
                leave.number_of_days,
                leave.request_date_from,
                leave.request_date_to,
                leave.request_duration,
            )
            for leave in leaves.sorted('date_from')
        ]

    def test_last_piece_keeps_the_days_off_that_end_the_request(self):
        leave = self._create_leave(date(2026, 3, 2), date(2026, 3, 8))
        self.assertEqual(leave.number_of_days, 5)

        leaves = leave._create_leaves_from_split([(self.first_type, 3), (self.second_type, 2)], use_worked_days=True)

        self.assertEqual(self._get_pieces(leaves), [
            (self.first_type, 3, date(2026, 3, 2), date(2026, 3, 4), 'full'),
            (self.second_type, 2, date(2026, 3, 5), date(2026, 3, 8), 'full'),
        ])

    def test_last_piece_starting_in_the_afternoon_keeps_the_days_off_that_end_the_request(self):
        leave = self._create_leave(date(2026, 3, 2), date(2026, 3, 8))

        leaves = leave._create_leaves_from_split([(self.first_type, 3.5), (self.second_type, 1.5)], use_worked_days=True)

        self.assertEqual(self._get_pieces(leaves), [
            (self.first_type, 3, date(2026, 3, 2), date(2026, 3, 4), 'full'),
            (self.first_type, 0.5, date(2026, 3, 5), date(2026, 3, 5), 'am'),
            (self.second_type, 0.5, date(2026, 3, 5), date(2026, 3, 5), 'pm'),
            (self.second_type, 1, date(2026, 3, 6), date(2026, 3, 8), 'full'),
        ])

    def test_last_piece_after_a_morning_first_piece_keeps_the_end_of_the_request(self):
        leave = self._create_leave(date(2026, 3, 2), date(2026, 3, 3))

        leaves = leave._create_leaves_from_split([(self.first_type, 0.5), (self.second_type, 1.5)], use_worked_days=True)

        self.assertEqual(self._get_pieces(leaves), [
            (self.first_type, 0.5, date(2026, 3, 2), date(2026, 3, 2), 'am'),
            (self.second_type, 0.5, date(2026, 3, 2), date(2026, 3, 2), 'pm'),
            (self.second_type, 1, date(2026, 3, 3), date(2026, 3, 3), 'full'),
        ])

    def test_half_day_request_on_a_day_off_counts_calendar_days(self):
        calendar_type = self.env['hr.work.entry.type'].create({
            'name': 'Calendar Half Day Type',
            'code': 'SPLITTEST3',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'half_day',
            'count_days_as': 'calendar',
            'leave_validation_type': 'hr',
        })
        for duration, expected_days in [('full', 1), ('am', 0.5), ('pm', 0.5)]:
            with self.subTest(duration=duration):
                leave = self._create_leave(
                    date(2026, 3, 8), date(2026, 3, 8), duration=duration, work_entry_type=calendar_type,
                )
                self.assertEqual(leave.number_of_days, expected_days)
                leave.unlink()
