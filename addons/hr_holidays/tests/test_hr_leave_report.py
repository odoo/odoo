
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
        cls.negative_leave_type = cls.env['hr.leave.type'].create({
            'name': 'Test negative leave type',
            'requires_allocation': 'yes',
            'leave_validation_type': 'no_validation',
            'request_unit': 'day',
            'allows_negative': True,
            'max_allowed_negative': 10,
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
        ]).action_approve()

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
        taken_allocation = leave_balance.filtered(lambda l: l.holiday_status == 'taken')

        self.assertEqual(sum(left_allocation.mapped('number_of_hours')), 104.5)
        self.assertEqual(sum(taken_allocation.mapped('number_of_hours')), 24.0)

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
            should have 1 day deducted (9 days), totaling 19 remaining days.
        """
        self.alloc_a.action_approve()
        self.alloc_b.action_approve()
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
        taken_records = leave_balance.filtered(lambda l: l.holiday_status == 'taken')

        # 20 total allocated - 1 taken = 19 remaining
        self.assertEqual(sum(left_records.mapped('number_of_days')), 19)
        self.assertEqual(sum(taken_records.mapped('number_of_days')), 1)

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
        self.alloc_a.action_approve()
        self.alloc_b.action_approve()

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
        taken_records = leave_balance.filtered(lambda l: l.holiday_status == 'taken')

        # 20 total allocated - 13 taken = 7 remaining
        self.assertEqual(sum(left_records.mapped('number_of_days')), 7)
        self.assertEqual(sum(taken_records.mapped('number_of_days')), 13)

    def test_open_ended_allocation_not_affected_by_earlier_leave(self):
        """
        Scenario:
            - Allocation A: 2025-01-01 to 2025-12-31 (20 days)
            - Allocation B: 2026-01-01, no end date (20 days)
            - Leave: 2025 (1 day)
        """
        self.env['hr.leave.allocation'].create([
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.leave_type.id,
                'date_from': '2025-01-01',
                'date_to': '2025-12-31',
                'number_of_days': 20,
            },
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.leave_type.id,
                'date_from': '2026-01-01',
                'number_of_days': 20,
            },
        ]).action_approve()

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
        left_2025 = left_records.filtered(lambda l: l.date_from.year == 2025)
        left_2026 = left_records.filtered(lambda l: l.date_from.year == 2026)

        # Allocation A (2025): 20 - 1 = 19
        self.assertEqual(sum(left_2025.mapped('number_of_days')), 19)
        # Allocation B (2026, no end date): untouched at 20
        self.assertEqual(sum(left_2026.mapped('number_of_days')), 20)
<<<<<<< 9143fe733f79543e21121a39250f7b5dbc7cee3d
||||||| 06ea1083ee292a3c0783882b628944aa01328f5f

    def test_leave_on_allocation_last_day(self):
        """ A leave taken on the last day of an allocation must be deducted
        from it: the allocation date_to is a date, the leave date_from is a
        datetime, they must be compared as dates. """
        leave_type = self.env['hr.leave.type'].create({
            'name': 'Last Day Leave Type',
            'requires_allocation': 'yes',
            'leave_validation_type': 'no_validation',
            'request_unit': 'day',
        })
        self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_emp.id,
            'holiday_status_id': leave_type.id,
            'date_from': '2026-07-01',
            'date_to': '2026-07-31',
            'number_of_days': 1,
        }).action_approve()
        self.env['hr.leave'].create({
            'employee_id': self.employee_emp.id,
            'holiday_status_id': leave_type.id,
            'request_date_from': '2026-07-31',
            'request_date_to': '2026-07-31',
        }).action_approve()

        leave_balance = self.env['hr.leave.employee.type.report'].search([
            ('employee_id', '=', self.employee_emp.id),
            ('leave_type', '=', leave_type.id),
        ])
        left_records = leave_balance.filtered(lambda l: l.holiday_status == 'left')
        taken_records = leave_balance.filtered(lambda l: l.holiday_status == 'taken')
        self.assertEqual(sum(left_records.mapped('number_of_days')), 0)
        self.assertEqual(sum(taken_records.mapped('number_of_days')), 1)
=======

    def test_leave_on_allocation_last_day(self):
        """ A leave taken on the last day of an allocation must be deducted
        from it: the allocation date_to is a date, the leave date_from is a
        datetime, they must be compared as dates. """
        leave_type = self.env['hr.leave.type'].create({
            'name': 'Last Day Leave Type',
            'requires_allocation': 'yes',
            'leave_validation_type': 'no_validation',
            'request_unit': 'day',
        })
        self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_emp.id,
            'holiday_status_id': leave_type.id,
            'date_from': '2026-07-01',
            'date_to': '2026-07-31',
            'number_of_days': 1,
        }).action_approve()
        self.env['hr.leave'].create({
            'employee_id': self.employee_emp.id,
            'holiday_status_id': leave_type.id,
            'request_date_from': '2026-07-31',
            'request_date_to': '2026-07-31',
        }).action_approve()

        leave_balance = self.env['hr.leave.employee.type.report'].search([
            ('employee_id', '=', self.employee_emp.id),
            ('leave_type', '=', leave_type.id),
        ])
        left_records = leave_balance.filtered(lambda l: l.holiday_status == 'left')
        taken_records = leave_balance.filtered(lambda l: l.holiday_status == 'taken')
        self.assertEqual(sum(left_records.mapped('number_of_days')), 0)
        self.assertEqual(sum(taken_records.mapped('number_of_days')), 1)

    def test_negative_balance_leave_report(self):
        """
        Ensure the leave report shows a negative balance for leave types
        that allow negative balances.
        """
        self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_emp.id,
            'holiday_status_id': self.negative_leave_type.id,
            'date_from': '2026-11-01',
            'number_of_days': 2,
        }).action_approve()

        self.env['hr.leave'].create({
            'employee_id': self.employee_emp.id,
            'holiday_status_id': self.negative_leave_type.id,
            'request_date_from': '2026-11-02',
            'request_date_to': '2026-11-04',
        })

        domain = [
            ('employee_id', '=', self.employee_emp.id),
            ('leave_type', '=', self.negative_leave_type.id),
        ]
        leave_balance = self.env['hr.leave.employee.type.report'].search(domain)
        left_records = leave_balance.filtered(lambda l: l.holiday_status == 'left')
        taken_records = leave_balance.filtered(lambda l: l.holiday_status == 'taken')

        self.assertEqual(sum(left_records.mapped('number_of_days')), -1)
        self.assertEqual(sum(taken_records.mapped('number_of_days')), 3)

    def test_negative_balance_leave_report_multiple_overlap_allocations(self):
        """
        With overlapping allocations, earlier ones drain to 0 (FIFO) and
        only the last one carries the negative balance.
        """
        self.env['hr.leave.allocation'].create([
            {
                'employee_id': self.employee_emp.id,
                'holiday_status_id': self.negative_leave_type.id,
                'date_from': '2026-11-01',
                'number_of_days': 2,
            },
            {
                'employee_id': self.employee_emp.id,
                'holiday_status_id': self.negative_leave_type.id,
                'date_from': '2026-11-02',
                'number_of_days': 2,
            },
        ]).action_approve()

        self.env['hr.leave'].create({
            'employee_id': self.employee_emp.id,
            'holiday_status_id': self.negative_leave_type.id,
            'request_date_from': '2026-11-02',
            'request_date_to': '2026-11-06',
        })

        domain = [
            ('employee_id', '=', self.employee_emp.id),
            ('leave_type', '=', self.negative_leave_type.id),
        ]
        leave_balance = self.env['hr.leave.employee.type.report'].search(domain)
        left_records = leave_balance.filtered(lambda l: l.holiday_status == 'left')
        taken_records = leave_balance.filtered(lambda l: l.holiday_status == 'taken')

        self.assertEqual(sorted(left_records.mapped('number_of_days')), [-1, 0])
        self.assertEqual(sum(taken_records.mapped('number_of_days')), 5)

    def test_negative_balance_leave_report_middle_allocation_overdraft(self):
        """
        An overdraft on an allocation that is not the last of its overlap
        group must still be reported, instead of being clamped to 0.
        """
        self.env['hr.leave.allocation'].create([
            {
                'employee_id': self.employee_emp.id,
                'holiday_status_id': self.negative_leave_type.id,
                'date_from': '2026-01-01',
                'date_to': '2026-03-31',
                'number_of_days': 5,
            },
            {
                'employee_id': self.employee_emp.id,
                'holiday_status_id': self.negative_leave_type.id,
                'date_from': '2026-03-01',
                'date_to': '2026-12-31',
                'number_of_days': 1,
            },
            {
                'employee_id': self.employee_emp.id,
                'holiday_status_id': self.negative_leave_type.id,
                'date_from': '2026-06-01',
                'number_of_days': 5,
            },
        ]).action_approve()

        # Only the second allocation is valid in April: its balance goes to -2 days
        self.env['hr.leave'].create({
            'employee_id': self.employee_emp.id,
            'holiday_status_id': self.negative_leave_type.id,
            'request_date_from': '2026-04-13',
            'request_date_to': '2026-04-15',
        })

        leave_balance = self.env['hr.leave.employee.type.report'].search([
            ('employee_id', '=', self.employee_emp.id),
            ('leave_type', '=', self.negative_leave_type.id),
        ])
        left_records = leave_balance.filtered(lambda l: l.holiday_status == 'left')

        self.assertEqual(sorted(left_records.mapped('number_of_days')), [-2, 5, 5])
        self.assertEqual(sum(left_records.mapped('number_of_days')), 8)
>>>>>>> fbb24196299f4dee25aac83961ca8e9333599e87
