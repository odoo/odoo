from datetime import date, timedelta

from freezegun import freeze_time
from lxml import etree

from odoo.exceptions import ValidationError
from odoo.fields import Date, Datetime
from odoo.tests import Form, tagged, users
from odoo.tools import format_date

from odoo.addons.hr_holidays.tests.common import _SETUP_NO_MAIL_CONTEXT, TestHrHolidaysCommon


@tagged('allocation')
class TestAllocations(TestHrHolidaysCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.work_entry_type, cls.work_entry_type_paid, cls.work_entry_type_diff_gran = cls.env['hr.work.entry.type'].create([
            {
                'name': 'Time Off with no validation for approval',
                'code': 'Time Off with no validation for approval',
                'count_as': 'absence',
                'requires_allocation': True,
                'allocation_validation_type': 'no_validation',
                'request_unit': 'day',
                'unit_of_measure': 'day',
            },
            {
                'name': 'Paid Time Off',
                'code': 'Paid Time Off',
                'requires_allocation': True,
                'allocation_validation_type': 'no_validation',
                'request_unit': 'day',
                'unit_of_measure': 'day',
            },
            {
                'name': 'TO with hours unit of measure and day request unit',
                'code': 'TO with hours unit of measure and day request unit',
                'unit_of_measure': 'hour',
                'request_unit': 'day',
            },
        ])
        cls.department = cls.env['hr.department'].create({
            'name': 'Test Department',
        })
        cls.category_tag = cls.env['hr.employee.category'].create({
            'name': 'Test category'
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'My Employee',
            'company_id': cls.company.id,
            'department_id': cls.department.id,
            'category_ids': [(4, cls.category_tag.id)],
        })

        cls.calendar_35h = cls.env['resource.calendar'].create({
            'name': 'Calendar - 35H',
            'company_id': cls.company.id,
            'attendance_ids': [(5, 0, 0),
                    (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 16})
                ]
        })


    @users('Titus')
    def test_create_group_allocation_without_hr_right(self):
        employee_1, employee_2 = self.env['hr.employee'].sudo().create([
            {
                'name': 'Emp1',
                'leave_manager_id': self.user_responsible_id,
            }, {
                'name': 'Emp2',
                'leave_manager_id': self.user_responsible_id,
            },
        ])
        allocation_wizard = self.env['hr.leave.allocation.generate.multi.wizard'].create({
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': date(2019, 5, 6),
            'date_to': date(2019, 5, 6),
            'employee_ids': (employee_1 + employee_2).ids,
            'duration': 2,
        })
        allocation_wizard.action_generate_allocations()


    def test_allocation_validated_notification(self):
        """ The employee is only notified of the approval of the allocations they requested themselves. """
        self.env = self.env(context={k: v for k, v in self.env.context.items() if k not in _SETUP_NO_MAIL_CONTEXT})
        self.work_entry_type.allocation_validation_type = 'hr'
        subtype = self.env.ref('hr_holidays.mt_leave_allocation')
        partner = self.employee_emp.work_contact_id

        def approval_notifications(allocation):
            self.env.cr.precommit.run()
            return allocation.message_ids.filtered(lambda m: m.subtype_id == subtype and partner in m.partner_ids)

        given_allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager).create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': 2,
        })
        self.assertEqual(given_allocation.state, 'validate')
        self.assertFalse(approval_notifications(given_allocation), "An allocation given by the HR is not notified")

        requested_allocation = self.env['hr.leave.allocation'].with_user(self.user_employee).create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': 2,
        })
        self.env.cr.precommit.run()
        requested_allocation.with_user(self.user_hrmanager).action_approve()
        self.assertEqual(requested_allocation.state, 'validate')
        self.assertTrue(approval_notifications(requested_allocation), "The approval of a requested allocation is notified")


    def test_allocation_request_default_work_entry_type(self):
        company = self.add_company('base.test_company_template2', {'name': 'Antarctic Company', 'country_id': self.env.ref('base.aq').id})
        employee = self.env['hr.employee'].create({'name': 'Penguin', 'company_id': company.id})
        legal, requestable = self.env['hr.work.entry.type'].create([{
            'name': name,
            'code': name,
            'count_as': 'absence',
            'country_id': company.country_id.id,
            'requires_allocation': True,
            'employee_requests': employee_requests,
            'allocation_validation_type': 'no_validation',
            'sequence': sequence,
        } for name, employee_requests, sequence in [('Legal Time Off', False, 1), ('Requestable Time Off', True, 2)]])
        self.env['hr.leave.allocation'].create({
            'employee_id': employee.id,
            'work_entry_type_id': legal.id,
            'number_of_days': 10,
            'date_from': date(date.today().year, 1, 1),
        }).action_approve()

        Allocation = self.env['hr.leave.allocation'].with_context(default_employee_id=employee.id)
        self.assertEqual(Allocation.default_get(['employee_id', 'work_entry_type_id'])['work_entry_type_id'], legal.id)
        # an allocation requested by the employee is of a time type they can request
        employee_request_defaults = Allocation.with_context(is_employee_allocation=True).default_get(['employee_id', 'work_entry_type_id'])
        self.assertEqual(employee_request_defaults['work_entry_type_id'], requestable.id)


    def test_allocation_hours_recompute_on_schedule_change(self):
        self.work_entry_type.request_unit = 'hour'
        self.work_entry_type.unit_of_measure = 'hour'
        self.employee.resource_calendar_id = self.employee_emp.resource_calendar_id  # 8 hours/day

        allocation = self.env['hr.leave.allocation'].create({
            'name': 'Hours Allocation',
            'work_entry_type_id': self.work_entry_type.id,
            'employee_id': self.employee.id,
            'number_of_days': 7,  # 7 days * 8 hours/day = 56 hours
        })
        self.assertEqual(allocation.number_of_hours, 56)

        # Moving the employee to a 7 hours/day schedule must recompute the
        # allocation duration so the accrued hours stay unchanged.
        self.employee.resource_calendar_id = self.calendar_35h
        self.assertEqual(allocation.number_of_days, 8)  # 56 hours / 7 hours/day
        self.assertEqual(allocation.number_of_hours, 56)

        # A later accrual adds time at the new schedule (number_of_days += days).
        # The hours accrued under the old schedule must not be revalued.
        allocation.number_of_days += 8  # +8 days * 7 hours/day = +56 hours
        self.assertEqual(allocation.number_of_hours, 112)  # 56 + 56


    @users('admin')
    @freeze_time('2024-03-25')
    def test_allocation_dropdown_after_period(self):
        """
        Test when having two allocations of the same type with different
        time range and submitting a request will the allocations be
        shown correctly in the dropdown menu or not
        :return:
        """
        self.employee.company_id.country_id = self.env.ref('base.us')
        self.env.user.write({
            'company_ids': [(4, self.employee.company_id.id)]
        })

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Compensatory Time Off',
            'code': 'LEAVE105',
            'count_as': 'absence',
            'requires_allocation': True,
            'country_id': self.employee.company_id.country_id.id,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        self.env['hr.leave.allocation'].create({
            'name': 'Alloc',
            'employee_id': self.employee.id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 3,
            'date_from': date(2024, 1, 1),
            'date_to': date(2024, 4, 30)
        })

        self.env['hr.leave.allocation'].create({
            'name': 'Alloc2',
            'employee_id': self.employee.id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 9,
            'date_from': date(2024, 5, 1),
            'date_to': date(2024, 12, 31)
        })

        # _compute_leaves depends on the context that is getting cleared
        self.env['hr.work.entry.type'].invalidate_model(['max_leaves', 'leaves_taken', 'virtual_remaining_leaves'])
        work_entry_type = work_entry_type.with_company(self.employee.company_id).with_context(
            employee_id=self.employee.id,
            leave_date_from='2024-08-18 06:00:00',  # for _compute_leaves
            default_date_from='2024-08-18 06:00:00',
            default_date_to='2024-08-18 15:00:00'
        )
        result = work_entry_type.name_search(domain=[['id', '=', work_entry_type.id]])
        display_country_name = not bool(self.env.companies and len(self.env.companies.mapped('country_id')) == 1)
        if display_country_name:
            self.assertEqual(result[0][1], 'Compensatory Time Off (Generic)')
        else:
            self.assertEqual(result[0][1], 'Compensatory Time Off')
        self.assertEqual(work_entry_type.remaining_leaves_label, '9 days left')


    def test_allocation_request_with_date_from(self):
        allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager)
        allocation_view = 'hr_holidays.hr_leave_allocation_view_form'
        with self.assertRaises(AssertionError):
            with Form(allocation, allocation_view) as allocation_form:
                allocation_form.work_entry_type_id = self.work_entry_type
                allocation_form.date_from = False

        with Form(allocation, allocation_view) as allocation_form:
            date_from = Date.today()
            allocation_form.work_entry_type_id = self.work_entry_type
            allocation_form.date_from = date_from

            self.assertEqual(allocation_form.date_from, date_from)
            self.assertEqual(
                allocation_form.name_validity,
                "%(allocation_name)s (from %(date_from)s to No Limit)" % {
                    'allocation_name': allocation_form.name,
                    'date_from': format_date(allocation.env, Date.context_today(allocation, Datetime.to_datetime(allocation_form.date_from))),
                },
                "The name_validity field was not set correctly."
            )


    def test_different_granularity_warning_unit(self):
        """Test that the allocation warning displayed below the requested dates is
        expressed in unit_of_measure and not the leave type's request_unit
        """
        self.env['hr.leave.allocation'].create({
            'name': 'allocation in hours',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_diff_gran.id,
            'date_from': date(2026, 10, 1),
            # number_of_days will be multiplied by hours_per_day (8.0) to compute allocation duration
            # so this allocation is for 8.5 hours
            'number_of_days': 8.5 / 8.0,
        })

        leave = self.env['hr.leave'].with_context(skip_allocation_check=True).create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_diff_gran.id,
            'request_date_from': date(2026, 10, 29),
            'request_date_to': date(2026, 10, 30),
        })
        self.assertEqual(leave.work_entry_type_request_unit, 'day')  # leave request is for 2 days -> 16 hours > 8.5 hours
        self.assertEqual(leave.number_of_hours, 16)
        self.assertEqual(leave.allocation_display_warning, "Only 8.5 hour(s) available")

    def test_leave_allocation_by_removing_employee(self):
        """
        Test that creating a leave allocation and then removing the employee will
        not raise an error
        """
        self.work_entry_type.request_unit = "hour"
        self.work_entry_type.unit_of_measure = "hour"
        with self.assertRaises(AssertionError):  # AssertionError raised by Form as employee is required
            with Form(self.env['hr.leave.allocation']) as allocation_form:
                allocation_form.work_entry_type_id = self.work_entry_type
                allocation_form.number_of_hours = 10
                allocation_form.employee_id = self.env["hr.employee"]
            allocation_form.save()

    def test_employee_holidays_archived_display(self):
        admin_user = self.env.ref('base.user_admin')

        employee = self.env['hr.employee'].create({
            'name': 'test_employee',
        })

        work_entry_type = self.env['hr.work.entry.type'].with_user(admin_user)

        holidays_type_1 = work_entry_type.create({
            'name': 'archived_holidays',
            'code': 'archived_holidays',
            'allocation_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'count_as': 'absence',
        })

        self.env['hr.leave.allocation'].create({
            'name': 'archived_holidays_allocation',
            'employee_id': employee.id,
            'work_entry_type_id': holidays_type_1.id,
            'number_of_days': 10,
            'state': 'confirm',
            'date_from': '2022-01-01',
        })

        self.assertEqual(employee.allocation_display, '10')

        holidays_type_1.active = False
        employee._compute_allocation_remaining_display()

        self.assertEqual(employee.allocation_display, '0')

    def test_refuse_validated_allocation_with_leaves(self):
        """
        Test that an allocation can be refused after being validated only if the existing leave's taken days can be
        handled by the other allocations
        """

        today = date.today()
        start_of_week = today - timedelta(days=today.weekday())

        leave_employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'user_id': self.env.uid,
        })

        def _create_allocation(days):
            return self.env['hr.leave.allocation'].with_context(allocation_skip_auto_approve=True).create({
                'name': f'{days} days Allocation',
                'work_entry_type_id': self.work_entry_type_paid.id,
                'number_of_days': days,
                'employee_id': leave_employee.id,
                'date_from': start_of_week,
            })

        allocation_5_days = _create_allocation(days=5)
        allocation_5_days.action_approve()
        self.assertEqual(allocation_5_days.state, 'validate')

        # 4 Days leave - Can be only on the 5 days allocation
        leave_request = self.env['hr.leave'].create({
            'name': 'Leave Request',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'request_date_from': start_of_week,
            'request_date_to': start_of_week + timedelta(days=3),
            'employee_id': leave_employee.id,
        })
        leave_request.action_approve()

        allocation_3_days = _create_allocation(days=3)
        allocation_3_days.date_to = start_of_week + timedelta(days=5)
        allocation_3_days.action_approve()
        self.assertEqual(allocation_3_days.state, 'validate')

        # Can't Refuse 5 days allocation
        with self.assertRaises(ValidationError):
            allocation_5_days.action_refuse()
        self.assertEqual(allocation_5_days.state, 'validate')

        # But can Refuse 3 days one
        allocation_3_days.action_refuse()
        self.assertEqual(allocation_3_days.state, 'refuse')
        allocation_3_days.state = 'confirm'
        allocation_3_days.action_approve()
        self.assertEqual(allocation_3_days.state, 'validate')

        # 2 Days leave - Both allocations can be refused / but not at the same time
        leave_request.state = 'confirm'
        leave_request.request_date_to = start_of_week + timedelta(days=1)
        leave_request.action_approve()

        allocation_5_days.action_refuse()
        self.assertEqual(allocation_5_days.state, 'refuse')

        with self.assertRaises(ValidationError):
            allocation_3_days.action_refuse()
        self.assertEqual(allocation_3_days.state, 'validate')

        allocation_5_days.state = 'confirm'
        allocation_5_days.action_approve()
        self.assertEqual(allocation_5_days.state, 'validate')
        allocation_3_days.action_refuse()
        self.assertEqual(allocation_3_days.state, 'refuse')

    @freeze_time('2024-03-25')
    def test_allocation_count_date_previous_year(self):
        """Checks that the allocation count is calculated correctly when an employee has an allocation starting during
        the prevous year, but which hasn't expired yet."""

        self.env['hr.leave.allocation'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': '2023-12-25'
        })
        self.assertEqual(1, self.work_entry_type.allocation_count)

    def test_negative_allocation_open_end_overlap_limit(self):
        """Ensure ValidationError is raised when overlapping negative allocations exceed max limit
        """
        self.work_entry_type.write({
            'allows_negative': True,
            'max_allowed_negative': 5,
        })
        self.env['hr.leave.allocation'].create({
            'name': 'Negative Allocation 1',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': -3,
            'date_from': date(2024, 1, 1),
        })
        with self.assertRaises(ValidationError):
            self.env['hr.leave.allocation'].create({
                'name': 'Negative Allocation 2',
                'employee_id': self.employee.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': -3,
                'date_from': date(2024, 6, 1),
                'date_to': date(2024, 6, 30),
            })

    @users('admin')
    def test_action_generate_group_allocations(self):
        self.env.user.write({
            'company_ids': [(4, self.company.id)]
        })
        self.work_entry_type.write({
            'allocation_validation_type': 'hr'
        })

        wizard_env = self.env['hr.leave.allocation.generate.multi.wizard'].with_company(self.company)
        wizard_group = wizard_env.create({
            'name': 'Company Wide Allocation',
            'work_entry_type_id': self.work_entry_type.id,
            'duration': 10,
        })
        wizard_group.action_generate_allocations()
        allocations = self.env['hr.leave.allocation'].search([
            ('work_entry_type_id', '=', self.work_entry_type.id),
            ('name', '=', 'Company Wide Allocation')
        ])

        expected_employee_count = self.env['hr.employee'].search_count([
            ('company_id', '=', self.company.id)
        ])
        self.assertTrue(
            len(allocations) == expected_employee_count,
            "Group allocation should generate records for all employees in the company."
        )
        self.assertIn(self.employee, allocations.mapped('employee_id'))
        self.assertIn(self.employee_emp, allocations.mapped('employee_id'))
        self.assertTrue(
            all(state == 'validate' for state in allocations.mapped('state')),
            "All group allocations should be automatically validated for an HR admin."
        )

    def _create_validated_allocation(
        self, work_entry_type, employee, date_from, date_to=False, days=20, accrual_plan=False,
    ):
        allocation = self.env['hr.leave.allocation'].create({
            'name': 'Allocation',
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': days,
            'employee_id': employee.id,
            'date_from': date_from,
            'date_to': date_to,
            'accrual_plan_id': accrual_plan and accrual_plan.id,
        })
        return allocation


    def test_change_accrual_allocation_date_to(self):
        with freeze_time('2024-01-05'):
            work_entry_type = self.env['hr.work.entry.type'].create({
                'name': 'Accrual Leave Type',
                'code': 'Accrual Leave Type',
                'count_as': 'absence',
                'requires_allocation': True,
                'allocation_validation_type': 'no_validation',
                'leave_validation_type': 'hr',
                'request_unit': 'day',
                'unit_of_measure': 'day',
            })
            accrual_plan = self.env['hr.leave.accrual.plan'].with_context(tracking_disable=True).create({
                'name': 'Daily Accrual Plan',
                'work_entry_type_id': work_entry_type.id,
                'accrued_gain_time': 'end',
                'level_ids': [(0, 0, {
                    'added_value': 1,
                    'added_value_type': 'day',
                    'frequency': 'daily',
                })],
            })
            allocation = self._create_validated_allocation(
                work_entry_type, self.employee_emp, date(2024, 1, 1), accrual_plan=accrual_plan, days=0,
            )
            allocation.write({'date_to': date(2024, 1, 20)})
            self.assertEqual(allocation.date_to, date(2024, 1, 20))

            self._create_leave(self.employee_emp, work_entry_type, date(2024, 1, 10), date(2024, 1, 10))
            allocation.write({'date_to': date(2024, 1, 11)})
            self.assertEqual(allocation.date_to, date(2024, 1, 11))

            with self.assertRaises(ValidationError):
                allocation.write({'date_to': date(2024, 1, 8)})

            allocation.write({'date_to': date(2024, 1, 20)})
            pending_leave = self._create_leave(
                self.employee_emp, work_entry_type, date(2024, 1, 12), date(2024, 1, 12),
                validate=False, user=self.user_employee,
            )
            self.assertEqual(pending_leave.state, 'confirm')
            with self.assertRaises(ValidationError):
                allocation.write({'date_to': date(2024, 1, 11)})

    @freeze_time('2024-01-05')
    def test_employee_form_time_off_not_defined(self):
        """ The employee form shows a red "Not defined" Time Off button when the employee has no
            currently valid allocation; an accrual allocation that has not accrued anything yet
            is an allocation (no red button). """
        arch = etree.fromstring(self.env['hr.employee'].get_views([(False, 'form')])['views']['form']['arch'])
        not_defined_button = arch.xpath("//button[@name='action_time_off_dashboard'][.//span[text()='Not defined']]")
        self.assertEqual(len(not_defined_button), 1)
        # based on the number of valid allocations, not on the number of allocated days
        self.assertIn('allocations_count', not_defined_button[0].get('invisible'))

        self.assertEqual(self.employee.allocations_count, 0)
        self.assertEqual(self.employee.allocation_display, '0')

        accrual_plan = self.env['hr.leave.accrual.plan'].with_context(tracking_disable=True).create({
            'name': 'Monthly Accrual Plan',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'accrued_gain_time': 'end',
            'level_ids': [(0, 0, {
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'monthly',
            })],
        })
        self._create_validated_allocation(
            self.work_entry_type_paid, self.employee, date(2024, 1, 1), accrual_plan=accrual_plan, days=0,
        )
        self.employee.invalidate_recordset(['allocations_count', 'allocation_display'])
        self.assertEqual(self.employee.allocation_display, '0', "nothing accrued yet")
        self.assertEqual(self.employee.allocations_count, 1, "but the employee has an allocation")

    @freeze_time('2026-03-02')
    def test_leave_form_keeps_time_type_on_employee_change(self):
        """ Changing the employee of a request keeps its time type, even without allocation:
            the warning shows the balance and the save check refuses the request. """
        self._create_validated_allocation(self.work_entry_type, self.employee, date(2026, 1, 1), days=5)
        other_employee = self.env['hr.employee'].create({
            'name': 'Employee Without Allocation',
            'company_id': self.company.id,
        })
        leave_form = Form(self.env['hr.leave'])
        leave_form.employee_id = self.employee
        leave_form.work_entry_type_id = self.work_entry_type
        leave_form.request_date_from = date(2026, 3, 2)
        leave_form.request_date_to = date(2026, 3, 3)
        self.assertFalse(leave_form.allocation_display_warning)
        leave_form.employee_id = other_employee
        self.assertEqual(leave_form.work_entry_type_id, self.work_entry_type)
        self.assertEqual(leave_form.allocation_display_warning, "Only 0.0 day(s) available")
        with self.assertRaises(ValidationError):
            leave_form.save()

