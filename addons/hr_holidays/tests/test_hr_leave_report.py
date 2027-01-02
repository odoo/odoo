from freezegun import freeze_time

from datetime import datetime

from odoo import Command
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


class TestHrLeaveReport(TestHrHolidaysCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.overtime_work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Overtime Type',
            'code': 'overtime_test',
            'requires_allocation': True,
            'leave_validation_type': 'no_validation',
            'request_unit': 'hour',
            'count_as': 'absence',
        })
        cls.leave_type = cls.env['hr.work.entry.type'].create({
            'name': 'Test Leave Type 2025 Scenarios',
            'code': 'overlapping_allocations_test',
            'requires_allocation': True,
            'leave_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'count_as': 'absence'
        })

        cls.alloc_a, cls.alloc_b = cls.env['hr.leave.allocation'].create([
            {
                'employee_id': cls.employee_emp.id,
                'work_entry_type_id': cls.leave_type.id,
                'date_from': '2024-01-01',
                'date_to': '2025-12-31',
                'number_of_days': 10,
            },
            {
                'employee_id': cls.employee_emp.id,
                'work_entry_type_id': cls.leave_type.id,
                'date_from': '2025-01-01',
                'date_to': '2026-12-31',
                'number_of_days': 10,
            },
        ])

    @freeze_time("2026-03-20")
    def test_hr_leave_employee_report(self):
        self.env['hr.leave.allocation'].create([
            {
                'name': 'Overtime',
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'date_from': '2025-12-01',
                'number_of_days': '1.875',
            },
            {
                'name': 'Overtime',
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'date_from': '2026-01-01',
                'number_of_days': '12.6875',
            },
            {
                'name': 'Overtime',
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'date_from': '2026-02-01',
                'number_of_days': '1.5',
            },
        ])

        self.env['hr.leave'].create([
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'request_date_from': '2025-12-02',
                'request_date_to': '2025-12-02',
                'request_hour_from': 8,
                'request_hour_to': 17,
            },
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'request_date_from': '2026-01-02',
                'request_date_to': '2026-01-02',
                'request_hour_from': 8,
                'request_hour_to': 17,
            },
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'request_date_from': '2026-02-02',
                'request_date_to': '2026-02-02',
                'request_hour_from': 8,
                'request_hour_to': 17,
            },
        ]).action_approve()

        self.env.flush_all()

        domain = [
            ('employee_id', '=', self.employee_emp.id),
            ('work_entry_type_id', '=', self.overtime_work_entry_type.id),
        ]
        leave_balance = self.env['hr.leave.employee.type.report'].search(domain)

        left_allocation = leave_balance.filtered(lambda l: l.holiday_status == 'left')
        allocated_allocation = leave_balance.filtered(lambda l: l.holiday_status == 'allocated')

        self.assertEqual(sum(left_allocation.mapped('number_of_hours')), 104.5)
        self.assertEqual(sum(allocated_allocation.mapped('number_of_hours')), 128.5)

<<<<<<< 09e482c7a38027dcf11d2b065427952075871221
    @freeze_time("2026-06-01")
||||||| 98e979869aeda0269bb6837f868ce9965bdc3d19
=======
    def test_hourly_remaining_days_follow_remaining_hours(self):
        calendar = self.env['resource.calendar'].create({
            'name': '35 hours with unequal half days',
            'attendance_ids': [(5, 0, 0)] + [
                (0, 0, {
                    'dayofweek': str(day),
                    'hour_from': start,
                    'hour_to': end,
                })
                for day in range(5)
                for start, end in [(8.75, 12.5), (13.5, 16.75)]
            ],
        })
        self.employee_emp.resource_calendar_id = calendar
        self.assertEqual(calendar.hours_per_day, 7)
        allocation = self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.overtime_work_entry_type.id,
            'date_from': '2026-01-01',
            'number_of_days': 7.5 / 7,
        })
        allocation.action_approve()
        self.assertAlmostEqual(allocation.number_of_hours, 7.5)

        leaves = self.env['hr.leave']
        for date, remaining_hours in [
            ('2026-05-15', 5), ('2026-05-18', 2.5), ('2026-05-19', 0),
        ]:
            leave = self.env['hr.leave'].create({
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'request_date_from': date,
                'request_date_to': date,
                'request_hour_from': 9,
                'request_hour_to': 11.5,
            })
            leave.action_approve()
            leaves |= leave
            self.assertEqual(leave.number_of_hours, 2.5)
            self.assertEqual(leave.number_of_days, 0.357)
            self.env.flush_all()
            balances = {
                status: (hours, days)
                for status, hours, days in self.env['hr.leave.employee.type.report']._read_group(
                    [('employee_id', '=', self.employee_emp.id),
                     ('work_entry_type_id', '=', self.overtime_work_entry_type.id),
                     ('date_from', '>=', '2026-01-01'),
                     ('date_from', '<', '2027-01-01')],
                    ['holiday_status'], ['number_of_hours:sum', 'number_of_days:sum'],
                )
            }
            allocation_data = self.overtime_work_entry_type.get_allocation_data(self.employee_emp, '2026-05-20')
            self.assertEqual(allocation_data[self.employee_emp][0][1]['virtual_remaining_leaves'], remaining_hours)
            self.assertAlmostEqual(balances['left'][0], remaining_hours)
            self.assertAlmostEqual(balances['taken'][0], 7.5 - remaining_hours)
            self.assertAlmostEqual(balances['taken'][1], sum(leaves.mapped('number_of_days')))
            with self.subTest(date=date):
                self.assertAlmostEqual(balances['left'][1], remaining_hours / 7)

>>>>>>> 5af724cad35ebe8d4a04ea0de590ef1ea407941f
    def test_overlapping_allocations_leaves_balance(self):
        """
        Test that leaves only deduct from allocations they actually overlap.

        Scenario:
            - Allocation A: 2024-2025 (10 days)
            - Allocation B: 2025-2026 (10 days)
            - Leave: 2026 (1 day)

        Verification:
            The leave occurs in 2026, so it should only overlap Allocation B.
            Allocation A should remain untouched (10 days), and Allocation B
            should have 1 day deducted (9 days), totaling 9 remaining days.
        """
        self.env['hr.leave'].create([
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.leave_type.id,
                'request_date_from': '2026-01-01',
                'request_date_to': '2026-01-01',
            },
        ]).action_approve()

        domain = [
            ('employee_id', '=', self.employee_emp.id),
            ('work_entry_type_id', '=', self.leave_type.id),
        ]
        leave_balance = self.env['hr.leave.employee.type.report'].search(domain)

        left_records = leave_balance.filtered(lambda l: l.holiday_status == 'left')
        taken_records = leave_balance.filtered(lambda l: l.holiday_status == 'allocated')

        # 10 total allocated - 1 taken = 9 remaining
        self.assertEqual(sum(left_records.mapped('number_of_days')), 9)
        self.assertEqual(sum(taken_records.mapped('number_of_days')), 10)

    @freeze_time("2026-06-01")
    def test_overlapping_allocations_leaves_deduction(self):
        """
        Scenario:
            - Allocation A: 2024-2025 (10 days)
            - Allocation B: 2025-2026 (10 days)
            - Leave L1: 2024 (1 day)
            - Leave L2: 2025 (1 day)
            - Leave L3: 2025 (11 days)

        Verification:
            L1 should deduct from Allocation A, leaving 9 days in Allocation A.
            L2 should deduct from Allocation A, leaving 8 days in Allocation A.
            L3 should deduct 8 days from Allocation A (emptying it) and 3 days from Allocation B.
        """
        # Leave L1: 2024 (1 day)
        self.env['hr.leave'].create([
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.leave_type.id,
                'request_date_from': '2024-01-01',
                'request_date_to': '2024-01-01',
            },
        ]).action_approve()
        self.assertEqual(self.alloc_a.leaves_taken, 1)
        self.assertEqual(self.alloc_b.leaves_taken, 0)

        # Leave L2: 2025 (1 day)
        self.env['hr.leave'].create([
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.leave_type.id,
                'request_date_from': '2025-01-01',
                'request_date_to': '2025-01-01',
            },
        ]).action_approve()
        self.assertEqual(self.alloc_a.leaves_taken, 2)
        self.assertEqual(self.alloc_b.leaves_taken, 0)

        # Leave L3: 2025 (11 days)
        self.env['hr.leave'].create([
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.leave_type.id,
                'request_date_from': '2025-01-02',
                'request_date_to': '2025-01-16',
            },
        ]).action_approve()
        self.assertEqual(self.alloc_a.leaves_taken, 10)
        self.assertEqual(self.alloc_b.leaves_taken, 3)

        domain = [
            ('employee_id', '=', self.employee_emp.id),
            ('work_entry_type_id', '=', self.leave_type.id),
        ]
        leave_balance = self.env['hr.leave.employee.type.report'].search(domain)

        left_records = leave_balance.filtered(lambda l: l.holiday_status == 'left')
        taken_records = leave_balance.filtered(lambda l: l.holiday_status == 'allocated')

        self.assertEqual(sum(left_records.mapped('number_of_days')), 7)
        self.assertEqual(sum(taken_records.mapped('number_of_days')), 10)

    @freeze_time("2027-06-01")
    def test_open_ended_allocation_not_affected_by_earlier_leave(self):
        """
        Scenario:
            - Allocation A: 2024-2025 (10 days)
            - Allocation B: 2025-2026 (10 days)
            - Allocation C: 2027-01-01, no end date (20 days)
            - Leave: 2025 (1 day), taken while A/B were active

        By 2027-06-01, allocations A and B have both expired and no longer
        count towards the balance; only the open-ended allocation C is
        active. The 2025 leave happened entirely before C started, so it
        must not reduce C's balance.
        """
        self.alloc_a.action_approve()
        self.alloc_b.action_approve()
        self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.leave_type.id,
            'date_from': '2027-01-01',
            'number_of_days': 20,
        }).action_approve()

        self.env['hr.leave'].create([
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.leave_type.id,
                'request_date_from': '2025-06-02',
                'request_date_to': '2025-06-02',
            },
        ]).action_approve()

        domain = [
            ('employee_id', '=', self.employee_emp.id),
            ('work_entry_type_id', '=', self.leave_type.id),
        ]
        leave_balance = self.env['hr.leave.employee.type.report'].search(domain)
        left_records = leave_balance.filtered(lambda l: l.holiday_status == 'left')

        # Allocation C (no end date): untouched at 20, unaffected by the
        # earlier leave against the now-expired allocations A and B.
        self.assertEqual(sum(left_records.mapped('number_of_days')), 20)

    def test_employee_report_leave_spanning_months(self):
        self.employee_emp.write({
            'tz': 'Europe/Brussels',
            'resource_calendar_id': self.env['resource.calendar'].create({
                'name': 'Duration based',
                'attendance_ids': [
                    Command.clear(),
                    *[Command.create({'dayofweek': str(day), 'duration_hours': 8}) for day in range(5)],
                ],
            }).id,
        })
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Day Leave Type',
            'code': 'day_leave_report_test',
            'requires_allocation': False,
            'leave_validation_type': 'no_validation',
            'request_unit': 'day',
            'count_as': 'absence',
        })
        # Friday 28/11 -> Wednesday 03/12: 1 day in November, 3 days in December
        leave = self.env['hr.leave'].create({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': '2025-11-28',
            'request_date_to': '2025-12-03',
        })
        self.env.flush_all()

        # the days do not depend on the timezone of the user who reads the report
        for tz in ('Europe/Brussels', 'Asia/Tokyo', 'UTC', 'America/New_York'):
            report = self.env['hr.leave.employee.report'].with_context(tz=tz)
            self.assertEqual(dict(report._read_group(
                [('leave_id', '=', leave.id)], ['working_schedule_aligned_date_from:month'], ['number_of_days:sum'],
            )), {datetime(2025, 11, 1): 1, datetime(2025, 12, 1): 3}, tz)
            self.assertEqual(dict(report._read_group(
                [('leave_id', '=', leave.id)], ['working_schedule_aligned_date_from:day'], ['number_of_days:sum'],
            )), {
                datetime(2025, 11, 28): 1,
                datetime(2025, 12, 1): 1,
                datetime(2025, 12, 2): 1,
                datetime(2025, 12, 3): 1,
            }, tz)
