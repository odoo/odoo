# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import date, datetime, time, timedelta, UTC
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.addons.resource.models.utils import HOURS_PER_DAY
from odoo.addons.mail.tools.discuss import Store
from odoo.tools import OrderedSet, float_round
from odoo.tools.intervals import Intervals


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    leave_manager_id = fields.Many2one(readonly=False, related='version_id.leave_manager_id', inherited=True)
    current_work_entry_type_id = fields.Many2one('hr.work.entry.type', compute='_compute_current_work_entry_type_id', string="Current Time Type",
                                       groups="hr.group_hr_user")
    current_leave_state = fields.Selection(compute='_compute_leave_status', string="Current Time Off Status",
        selection=[
            ('confirm', 'Waiting Approval'),
            ('refuse', 'Refused'),
            ('validate1', 'Waiting Second Approval'),
            ('validate', 'Approved'),
            ('cancel', 'Cancelled'),
        ], groups="hr.group_hr_user")
    leave_date_from = fields.Date('From Date', compute='_compute_leave_status', groups="hr.group_hr_user")
    leave_date_to = fields.Date('To Date', compute='_compute_leave_status')
    leave_back_datetime = fields.Datetime('Back At', compute='_compute_leave_status',
        help="When the employee is back from the time off in progress: the start of their next work interval.")
    leave_back_in_afternoon = fields.Boolean('Back In The Afternoon', compute='_compute_leave_status',
        help="Back from a morning half day that the working schedule does not split from the afternoon.")
    leave_next_datetime = fields.Datetime('Off On Next Working Day', compute='_compute_leave_status',
        help="When the absence of an employee not off now starts on their next working day, within six days.")
    allocation_count = fields.Float('Total number of days allocated.', compute='_compute_allocation_count',
                                    groups="hr.group_hr_user")
    allocations_count = fields.Integer('Total number of allocations', compute="_compute_allocation_count",
                                       groups="hr.group_hr_user")
    show_leaves = fields.Boolean('Able to see Remaining Time Off', compute='_compute_show_leaves')
    is_absent = fields.Boolean('Absent Today', compute='_compute_leave_status', search='_search_absent_employee')
    allocation_display = fields.Char(compute='_compute_allocation_remaining_display')
    allocation_remaining_display = fields.Char(compute='_compute_allocation_remaining_display')
    hr_icon_display = fields.Selection(selection_add=[
        ('presence_holiday_absent', 'On leave'),
        ('presence_holiday_present', 'Present but on leave')])
    member_of_department = fields.Boolean('Member of Department', compute='_compute_member_of_department', search='_search_part_of_department')
    hr_responsible_id = fields.Many2one(ui_domain=lambda self: self.env['hr.version']._get_hr_responsible_domain())
    leave_ids = fields.One2many('hr.leave', 'employee_id', groups="hr.group_hr_user")

    def _compute_current_work_entry_type_id(self):
        self.current_work_entry_type_id = False

        holidays = self.env['hr.leave'].sudo().search([
            ('employee_id', 'in', self.ids),
            ('date_from', '<=', fields.Datetime.now()),
            ('date_to', '>=', fields.Datetime.now()),
            ('state', '=', 'validate'),
        ])
        for holiday in holidays:
            employee = self.filtered(lambda e: e.id == holiday.employee_id.id)
            employee.current_work_entry_type_id = holiday.work_entry_type_id.id

    def _compute_presence_state(self):
        super()._compute_presence_state()
        employees = self.filtered(lambda employee: employee.hr_presence_state != 'present' and employee.is_absent)
        employees.update({'hr_presence_state': 'absent'})

    def _compute_allocation_count(self):
        # Don't get allocations that are expired
        current_date = date.today()
        data = self.env['hr.leave.allocation']._read_group([
            ('employee_id', 'in', self.ids),
            ('work_entry_type_id.active', '=', True),
            ('work_entry_type_id.requires_allocation', '=', True),
            ('state', '=', 'validate'),
            ('date_from', '<=', current_date),
            '|',
            ('date_to', '=', False),
            ('date_to', '>=', current_date),
        ], ['employee_id'], ['__count', 'number_of_days:sum'])
        rg_results = {employee.id: (count, days) for employee, count, days in data}
        for employee in self:
            count, days = rg_results.get(employee.id, (0, 0))
            employee.allocation_count = float_round(days, precision_digits=2)
            employee.allocations_count = count

    def _compute_allocation_remaining_display(self):
        current_date = date.today()
        allocations = self.env['hr.leave.allocation'].search([('employee_id', 'in', self.ids)])
        leaves_taken, leaves_to_recheck = self._get_consumed_leaves(allocations.work_entry_type_id)
        for employee in self:
            employee_remaining_leaves = 0
            employee_max_leaves = 0
            for work_entry_type in leaves_taken[employee]:
                if not work_entry_type.requires_allocation or work_entry_type.hide_on_dashboard or not work_entry_type.active:
                    continue
                primary_unit = 'hours' if work_entry_type.unit_of_measure == 'hour' else 'days'
                has_current_allocation = False
                for allocation in leaves_taken[employee][work_entry_type]:
                    if allocation and allocation.date_from <= current_date\
                            and (not allocation.date_to or allocation.date_to >= current_date):
                        has_current_allocation = True
                        virtual_remaining_leaves = leaves_taken[employee][work_entry_type][allocation][f'{primary_unit}_virtual_remaining_leaves']
                        employee_remaining_leaves += virtual_remaining_leaves\
                            if work_entry_type.unit_of_measure == 'day'\
                            else virtual_remaining_leaves / (employee.resource_calendar_id.hours_per_day or HOURS_PER_DAY)
                        employee_max_leaves += allocation.number_of_days
                if has_current_allocation:
                    # subtract the future leaves linked to an accrual plan
                    to_recheck_leaves = leaves_to_recheck[employee][work_entry_type]['to_recheck_leaves']
                    hours_per_day = employee.resource_calendar_id.hours_per_day or HOURS_PER_DAY
                    if work_entry_type.unit_of_measure == 'day':
                        leaves_to_subtract = sum(to_recheck_leaves.mapped('number_of_days'))
                    else:
                        leaves_to_subtract = sum(to_recheck_leaves.mapped('number_of_hours')) / hours_per_day
                    employee_remaining_leaves -= leaves_to_subtract
            employee.allocation_remaining_display = "%g" % float_round(employee_remaining_leaves, precision_digits=2)
            employee.allocation_display = "%g" % float_round(employee_max_leaves, precision_digits=2)

    def _compute_presence_icon(self):
        super()._compute_presence_icon()
        for employee in self:
            if employee.is_absent:
                employee.hr_icon_display = f'presence_holiday_{"absent" if employee.hr_presence_state != "present" else "present"}'
            employee.show_hr_icon_display = True

    @api.model
    def _get_first_working_interval_batch(self, min_dts):
        """Return the start of the first work interval of each employee after a datetime.

        Looks up to two years ahead, in the calendars of the versions in contract, then in the
        current calendar.

        :param dict min_dts: ``{employee_id: naive UTC datetime}``
        :return: ``{employee_id: naive UTC datetime}``, without the employees who never work
        :rtype: dict
        """
        # find the first working interval after a given date
        if not min_dts:
            return min_dts
        min_dt = min(min_dts.values()).replace(tzinfo=UTC)
        result = {}

        def collect_employees(work_intervals):
            for employee_id, interval in work_intervals.items():
                if employee_id not in min_dts or not interval._items:
                    continue
                for start, stop, _meta in interval._items:
                    if min_dts[employee_id] < stop.astimezone(UTC).replace(tzinfo=None):
                        d1 = max(start.astimezone(UTC).replace(tzinfo=None), min_dts[employee_id])
                        d2 = result.get(employee_id)
                        if not d2 or d1 < d2:
                            result[employee_id] = d1
                        break

        remaining = self.browse(min_dts)
        # sudo: hr.version - prefetch only, the leave status is read by every
        # internal user (presence icon, avatar card) and not only by officers.
        remaining.sudo().version_ids.fetch()  # prefetch data FIXME let's use cache pollution, and maybe crash later
        remaining.resource_id.employee_id  # prefetch data
        lookahead_days = [7, 30, 90, 180, 365, 730]

        # get periods from calendar
        for lookahead_day in lookahead_days:
            periods = remaining._get_calendar_periods(min_dt.date(), min_dt.date() + timedelta(days=lookahead_day))
            calendar_employee = defaultdict(OrderedSet)
            max_end = None
            for employee, intervals in periods.items():
                for (_start, end, calendar) in intervals:
                    calendar_employee[calendar].add(employee.id)
                    if not max_end or end > max_end:
                        max_end = end
            for calendar, employee_ids in calendar_employee.items():
                employees = self.browse(employee_ids).with_prefetch(remaining._ids)
                resources_per_tz = employees._get_resources_per_tz(min_dt)
                work_intervals = calendar._work_intervals_batch(
                    min_dt, datetime.combine(max_end, time.max, UTC) + timedelta(1), resources_per_tz=resources_per_tz)
                # intersect work intervals with periods
                for resource_id, work_interval in work_intervals.items():
                    employee_id = self.env['resource.resource'].browse(resource_id).employee_id.id
                    if not employee_id or not work_interval or not (period := periods.get(self.browse(employee_id))):
                        continue
                    ctz = next(tz for tz, resources in resources_per_tz.items() if resource_id in resources._ids)
                    work_interval &= [(
                        datetime.combine(p[0], time.min, ctz),
                        datetime.combine(p[1], time.max, ctz),
                        p[2],
                    ) for p in period if p[2] == calendar]
                    if work_interval:
                        collect_employees({employee_id: work_interval})
            remaining = self.filtered(lambda e: e.id not in result)
            if not remaining:
                return result

        # get from the resource calendar
        for lookahead_day in lookahead_days:
            for calendar, employees in remaining.grouped(
                lambda e: e.version_id.resource_calendar_id
            ).items():
                resources_per_tz = employees._get_resources_per_tz(min_dt)
                work_intervals = calendar._work_intervals_batch(
                    min_dt, min_dt + timedelta(days=lookahead_day), resources_per_tz=resources_per_tz)
                collect_employees({
                    self.env['resource.resource'].browse(resource_id).employee_id.id: interval
                    for resource_id, interval in work_intervals.items()
                })
            remaining = self.filtered(lambda e: e.id not in result)
            if not remaining:
                return result
        return result

    def _is_back_in_afternoon(self, leave, back_on):
        """Return whether ``leave`` ends with a morning half day that the schedule does not split
        from the afternoon: a flexible schedule, or no afternoon attendance on that day while the
        employee is back on it. Its end is then an arbitrary noon, not a time to be back at.

        :param leave: the ``hr.leave`` in progress that ends last
        :param datetime back_on: start of the first work interval after ``leave``, naive UTC
        :rtype: bool
        """
        self.ensure_one()
        if leave.work_entry_type_request_unit != 'half_day' or leave.request_duration != 'am':
            return False
        # sudo: hr.version - the schedule of a colleague tells when they are back
        version = self.sudo()._get_version(leave.request_date_to)
        if version._is_flexible():
            return True
        attendances = version.resource_calendar_id.attendance_ids._filter_by_date(leave.request_date_to)
        if any(att.day_period == 'afternoon' and not att.duration_based for att in attendances):
            return False
        tz = ZoneInfo(self._get_tz(leave.request_date_to))
        return back_on.replace(tzinfo=UTC).astimezone(tz).date() == leave.request_date_to

    def _compute_leave_status(self):
        """Compute the time off status of the employees now.

        ``leave_date_from``, ``current_leave_state`` and ``is_absent`` come from the validated
        time off in progress; ``leave_back_datetime`` is when the employee is back: the start of
        the first work interval after the end of that time off or of the public holiday in
        progress, and ``leave_date_to`` its day. ``leave_back_in_afternoon`` marks a morning half
        day the schedule does not split from the afternoon, see :meth:`_is_back_in_afternoon`.
        ``leave_next_datetime`` is when an employee not off now is off on their next working day:
        the absence that takes that whole day, as their first work interval from tomorrow on, which
        skips the time off, falls on a later day. Only six days ahead, so that the weekday names
        that day.
        """
        # Used SUPERUSER_ID to forcefully get status of other user's leave, to bypass record rule
        now = fields.Datetime.now()
        holidays, next_holidays = self.env['hr.leave'].sudo().search([
            ('employee_id', 'in', self.ids),
            ('date_from', '<=', now + timedelta(days=6)),
            ('date_to', '>=', now),
            ('state', '=', 'validate'),
        ], order='date_to desc').partitioned(lambda leave: leave.date_from <= now)

        holidays_by_employee_id = holidays.grouped(lambda leave: leave.employee_id.id)
        leave_end_by_employee_id = {
            employee_id: emp_holidays[0].date_to
            for employee_id, emp_holidays in holidays_by_employee_id.items()
        }

        employees_not_on_leave = self - holidays.employee_id
        if employees_not_on_leave:
            # sudo: resource.calendar.leaves - accessing public holidays is allowed for all users
            leave_end_by_company_and_calendar = {
                (company.id, calendar.id): date_to
                for company, calendar, date_to in self.env['resource.calendar.leaves'].sudo()._read_group(
                    [
                        ('resource_id', '=', False),
                        ('count_as', '=', 'absence'),
                        ('company_id', 'in', employees_not_on_leave.company_id.ids),
                        ('date_from', '<=', now),
                        ('date_to', '>=', now),
                    ],
                    ['company_id', 'calendar_id'],
                    ['date_to:max'],
                )
            }
            if leave_end_by_company_and_calendar:
                for employee in employees_not_on_leave:
                    calendar = employee.resource_calendar_id or employee.company_id.resource_calendar_id
                    leave_ends = [
                        leave_end_by_company_and_calendar[key]
                        for key in {(employee.company_id.id, False), (employee.company_id.id, calendar.id)}
                        if key in leave_end_by_company_and_calendar
                    ]
                    if leave_ends:
                        leave_end_by_employee_id[employee.id] = max(leave_ends)

        employees_not_on_leave.update({
            'leave_date_from': False,
            'current_leave_state': False,
            'is_absent': False,
            'leave_back_in_afternoon': False,
        })

        employees_with_leave_end = self.browse(leave_end_by_employee_id)
        next_absences = next_holidays.filtered(lambda leave: (
            leave.employee_id not in employees_with_leave_end and leave.work_entry_type_id.count_as == 'absence'
        ))
        tomorrow_by_employee_id = {}
        for employee in next_absences.employee_id:
            tz = ZoneInfo(employee._get_tz())
            tomorrow = datetime.combine(now.replace(tzinfo=UTC).astimezone(tz).date() + timedelta(days=1), time.min, tz)
            tomorrow_by_employee_id[employee.id] = tomorrow.astimezone(UTC).replace(tzinfo=None)
        # sudo: resource.calendar.leaves - the return skips the time off of the employee, whoever reads it
        first_work_by_employee_id = self.sudo()._get_first_working_interval_batch(
            leave_end_by_employee_id | tomorrow_by_employee_id)

        next_leave_start_by_employee_id = {}
        for absence in next_absences.sorted('date_from'):
            employee_id = absence.employee_id.id
            tomorrow, works_again = tomorrow_by_employee_id[employee_id], first_work_by_employee_id.get(employee_id)
            if employee_id in next_leave_start_by_employee_id or not works_again:
                continue
            off_from = max(absence.date_from, tomorrow)
            tz = ZoneInfo(absence.employee_id._get_tz())
            off_on = off_from.replace(tzinfo=UTC).astimezone(tz).date()
            # a few hours off leave the employee at work on that day
            if absence.date_to > tomorrow and works_again.replace(tzinfo=UTC).astimezone(tz).date() > off_on:
                next_leave_start_by_employee_id[employee_id] = off_from
        employees_with_leave_end.leave_next_datetime = False
        for employee in employees_not_on_leave - employees_with_leave_end:
            employee.update({
                'leave_back_datetime': False,
                'leave_date_to': False,
                'leave_next_datetime': next_leave_start_by_employee_id.get(employee.id, False),
            })

        for employee in employees_with_leave_end:
            back_on = first_work_by_employee_id.get(employee.id, leave_end_by_employee_id[employee.id])
            emp_holidays = holidays_by_employee_id.get(employee.id)
            employee.leave_back_in_afternoon = (
                bool(emp_holidays) and employee._is_back_in_afternoon(emp_holidays[0], back_on)
            )
            if employee.leave_back_in_afternoon:
                # a flexible schedule takes the whole day off from its work intervals
                back_on = emp_holidays[0].date_to
            back_at = back_on.replace(tzinfo=UTC).astimezone(ZoneInfo(employee._get_tz(back_on)))
            if back_at.time() >= time(23, 59, 59):  # the end of a whole day off on a fully flexible schedule
                back_on = datetime.combine(back_at.date() + timedelta(days=1), time.min, back_at.tzinfo)
                back_on = back_on.astimezone(UTC).replace(tzinfo=None)
            employee.leave_back_datetime = back_on
            employee.leave_date_to = back_on.date()
            if not emp_holidays:  # the employee is off because of a public holiday
                continue
            employee.leave_date_from = min(emp_holidays.mapped('date_from')).date()
            employee.current_leave_state = emp_holidays[0].state
            employee.is_absent = any(e_h.work_entry_type_id.count_as == 'absence' for e_h in emp_holidays)

    def _compute_show_leaves(self):
        show_leaves = self.env.user.has_group('hr_holidays.group_hr_holidays_user')
        for employee in self:
            if show_leaves or employee.user_id == self.env.user or employee.leave_manager_id == self.env.user:
                employee.show_leaves = True
            else:
                employee.show_leaves = False

    @api.depends('version_id.member_of_department')
    def _compute_member_of_department(self):
        for employee in self.sudo():
            employee.member_of_department = employee.current_version_id.member_of_department

    def _search_absent_employee(self, operator, value):
        if operator != 'in':
            return NotImplemented
        # This search is only used for the 'Absent Today' filter however
        # this only returns employees that are absent right now.
        today_start = date.today()
        today_end = today_start + timedelta(1)
        holidays = self.env['hr.leave'].sudo().search([
            ('employee_id', '!=', False),
            ('state', '=', 'validate'),
            ('date_from', '<', today_end),
            ('date_to', '>=', today_start),
        ])
        return [('id', 'in', holidays.employee_id.ids)]

    def _search_part_of_department(self, operator, value):
        versions = self.env['hr.version'].sudo().search([
            ('member_of_department', operator, value),
        ]).filtered(lambda v: v.is_current)
        return [('id', 'in', versions.employee_id.ids)]

    @api.model_create_multi
    def create(self, vals_list):
        """Default the time off approver to the manager's user and give it the approver group."""
        if self.env.context.get('salary_simulation'):
            return super().create(vals_list)
        approver_group = self.env.ref('hr_holidays.group_hr_holidays_responsible', raise_if_not_found=False)
        group_updates = []
        for vals in vals_list:
            if 'parent_id' in vals:
                manager = self.env['hr.employee'].browse(vals['parent_id']).user_id
                vals['leave_manager_id'] = vals.get('leave_manager_id', manager.id)
            if approver_group and vals.get('leave_manager_id'):
                group_updates.append((4, vals['leave_manager_id']))
        if group_updates:
            approver_group.sudo().write({'user_ids': group_updates})
        return super().create(vals_list)

    def write(self, vals):
        """Keep the time off approver and the pending requests in sync with the employee.

        The time off approver follows the manager when it was the previous manager's user,
        the approver group is granted to new approvers and removed from former ones, and a new
        department is copied on the requests to approve or in the future. The approver group and
        the requests only follow the current version of the employees.
        """
        values = vals
        # Prevent the resource calendar of leaves to be updated by a write to
        # employee. When this module is enabled the resource calendar of
        # leaves are determined by those of the contracts.
        self = self.with_context(no_leave_resource_calendar_update=True)  # noqa: PLW0642
        if 'parent_id' in values:
            manager = self.env['hr.employee'].browse(values['parent_id']).user_id
            if manager:
                to_change = self.filtered(lambda e: e.leave_manager_id and e.leave_manager_id == e.parent_id.user_id)
                to_change.write({'leave_manager_id': values.get('leave_manager_id', manager.id)})

        # A manager or an approver set on another version than the current one (e.g. a future one) only takes effect
        # on the approvers and the pending requests when that version becomes the current one
        current_version_employees = self.filtered(lambda e: e.version_id == e.current_version_id)
        old_managers = self.env['res.users']
        if 'leave_manager_id' in values:
            old_managers = self.mapped('leave_manager_id')
            if values['leave_manager_id'] and current_version_employees:
                leave_manager = self.env['res.users'].browse(values['leave_manager_id'])
                old_managers -= leave_manager
                approver_group = self.env.ref('hr_holidays.group_hr_holidays_responsible', raise_if_not_found=False)
                if approver_group and not leave_manager.has_group('hr_holidays.group_hr_holidays_responsible'):
                    leave_manager.sudo().write({'group_ids': [(4, approver_group.id)]})

        res = super().write(values)
        # remove users from the Responsible group if they are no longer leave managers
        old_managers.sudo()._clean_leave_responsible_users()

        # Change the resource calendar of the employee's leaves in the future
        # Other modules can disable this behavior by setting the context key
        # 'no_leave_resource_calendar_update'
        if 'resource_calendar_id' in values and not self.env.context.get('no_leave_resource_calendar_update'):
            try:
                leaves = self.env['hr.leave'].search([
                    ('employee_id', 'in', self.ids),
                    ('resource_calendar_id', '!=', int(values['resource_calendar_id'])),
                    ('date_from', '>', fields.Datetime.now())])
                leaves.write({'resource_calendar_id': values['resource_calendar_id']})
                non_hourly_leaves = leaves.filtered(lambda l: l.leave_type_request_unit != 'hour')
                non_hourly_leaves.with_context(leave_skip_date_check=True, leave_skip_state_check=True)._compute_date_from_to()
                non_hourly_leaves.filtered(lambda l: l.state == 'validate')._validate_leave_request()
            except ValidationError:
                raise ValidationError(_("Changing this working schedule results in the affected employee(s) not having enough "
                                        "leaves allocated to accomodate for their leaves already taken in the future. Please "
                                        "review this employee's leaves and adjust their allocation accordingly."))

        if 'parent_id' in values or 'department_id' in values:
            today_date = fields.Datetime.now()
            hr_vals = {}
            if values.get('department_id') is not None:
                hr_vals['department_id'] = values['department_id']
            holidays = self.env['hr.leave'].sudo().search([
                '|',
                ('state', '=', 'confirm'),
                ('date_from', '>', today_date),
                ('employee_id', 'in', current_version_employees.ids),
            ])
            holidays.write(hr_vals)
            if values.get('parent_id') is not None:
                hr_vals['manager_id'] = values['parent_id']
            allocations = self.env['hr.leave.allocation'].sudo().search([
                ('state', '=', 'confirm'),
                ('employee_id', 'in', current_version_employees.ids),
            ])
            allocations.write(hr_vals)
        return res

    def _get_user_m2o_to_empty_on_archived_employees(self):
        return super()._get_user_m2o_to_empty_on_archived_employees() + ['leave_manager_id']

    def action_time_off_dashboard(self, scale=None):
        dashboard_view_by_scale = {
            'week': 'hr_holidays.hr_leave_employee_view_dashboard_week',
            'month': 'hr_holidays.hr_leave_employee_view_dashboard_month',
            'year': 'hr_holidays.hr_leave_employee_view_dashboard',
        }
        view_xmlid = dashboard_view_by_scale.get(scale, 'hr_holidays.hr_leave_employee_view_dashboard')
        return {
            'name': _('Time Off Dashboard'),
            'type': 'ir.actions.act_window',
            'res_model': 'hr.leave',
            'view_mode': 'calendar,list,form',
            'views': [
                [self.env.ref(view_xmlid).id, 'calendar'],
                [False, 'list'],
                [False, 'form'],
            ],
            'domain': [('employee_id', 'in', self.ids)],
            'context': {
                'employee_id': self.ids,
                'search_default_group_date_from': 1,
                'default_employee_id': self.id,
            },
        }

    def get_mandatory_days(self, start_date, end_date):
        """Return the colors of the mandatory days of the employee (or of the user's employee).

        :return: ``{'YYYY-MM-DD': color}``
        :rtype: dict
        """
        all_days = {}

        self = self or self.env.user.employee_id

        mandatory_days = self._get_mandatory_days(start_date, end_date)
        for mandatory_day in mandatory_days:
            num_days = (mandatory_day.end_date - mandatory_day.start_date).days
            for d in range(num_days + 1):
                all_days[str(mandatory_day.start_date + relativedelta(days=d))] = mandatory_day.color

        return all_days

    @api.model
    def get_special_days_data(self, date_start, date_end):
        """Return the mandatory days and public holidays of the contextual employee.

        Used by the calendar views.

        :return: ``{'mandatoryDays': [...], 'bankHolidays': [...]}``, see
            :meth:`get_mandatory_days_data` and :meth:`get_public_holidays_data`
        :rtype: dict
        """
        return {
            'mandatoryDays': self.get_mandatory_days_data(date_start, date_end),
            'bankHolidays': self.get_public_holidays_data(date_start, date_end),
        }

    @api.model
    def get_public_holidays_data(self, date_start, date_end):
        """Return the public holidays of the contextual employee as calendar events.

        :return: list of dicts (``id``, ``title``, ``start``, ``end``, ``isAllDay``, ...)
        :rtype: list
        """
        self = self._get_contextual_employee()
        employee_tz = ZoneInfo(self._get_tz() if self else self.env.user.tz or 'UTC')
        public_holidays = self._get_public_holidays(date_start, date_end).sorted('date_from')
        return list(map(lambda bh: {
            'id': -bh.id,
            'colorIndex': 0,
            'end': datetime.combine(bh.date_to.astimezone(employee_tz), datetime.max.time()).isoformat(),
            'endType': "datetime",
            'isAllDay': True,
            'start': datetime.combine(bh.date_from.astimezone(employee_tz), datetime.min.time()).isoformat(),
            'startType': "datetime",
            'title': bh.name,
        }, public_holidays))

    @api.model
    def get_time_off_dashboard_data(self, target_date=None):
        """Return the data of the time off dashboard of the contextual employee.

        :param target_date: date of the balances, today by default
        :return: ``{'allocation_data', 'allocations_number'}``, ``allocation_data`` being the
            result of
            ``hr.work.entry.type.get_allocation_data_request()``
        :rtype: dict
        """
        return {
            'allocation_data': self.env['hr.work.entry.type'].get_allocation_data_request(target_date, False),
            'allocations_number': self.get_allocations_number(),
        }

    @api.model
    def get_allocations_number(self):
        """Return the number of allocations of the contextual employee waiting for approval.

        :rtype: int
        """
        employee = self._get_contextual_employee()
        allocations = self.env['hr.leave.allocation'].search([
            ('employee_id', '=', employee.id),
            ('state', 'in', ['confirm', 'validate1']),
        ])
        return len(allocations)

    def _get_public_holidays(self, date_start, date_end):
        """Return the public holidays of the employee's company and calendar within a period.

        :param date_start: start of the period
        :param date_end: end of the period
        :rtype: resource.calendar.leaves
        """
        domain = [
            ('resource_id', '=', False),
            ('company_id', '=', self.company_id.id or self.env.company.id),
            ('date_from', '<=', date_end),
            ('date_to', '>=', date_start),
            '|',
            ('calendar_id', '=', False),
            ('calendar_id', '=', self.resource_calendar_id.id),
        ]

        return self.env['resource.calendar.leaves'].search(domain)

    @api.model
    def get_mandatory_days_data(self, date_start, date_end):
        """Return the mandatory days of the contextual employee as calendar events.

        :return: list of dicts (``id``, ``title``, ``start``, ``end``, ``colorIndex``, ...)
        :rtype: list
        """
        self_with_context = self._get_contextual_employee()
        if isinstance(date_start, str):
            date_start = datetime.fromisoformat(date_start).replace(tzinfo=None)
        elif isinstance(date_start, datetime):
            date_start = date_start.replace(tzinfo=None)

        if isinstance(date_end, str):
            date_end = datetime.fromisoformat(date_end).replace(tzinfo=None)
        elif isinstance(date_end, datetime):
            date_end = date_end.replace(tzinfo=None)

        mandatory_days = self_with_context._get_mandatory_days(date_start, date_end).sorted('start_date')
        return [{
            'id': -sd.id,
            'colorIndex': sd.color,
            'end': datetime.combine(sd.end_date, datetime.max.time()).isoformat(),
            'endType': "datetime",
            'isAllDay': True,
            'start': datetime.combine(sd.start_date, datetime.min.time()).isoformat(),
            'startType': "datetime",
            'title': sd.name,
        } for sd in mandatory_days]

    def _get_mandatory_days(self, start_date, end_date):
        """Return the mandatory days applying to the employee within a period.

        A mandatory day applies when it is in the employee's company and has no calendar or the
        employee's calendar, no job or the employee's job, and no department or the employee's
        department or one of its parents.

        :param datetime.date start_date: first day
        :param datetime.date end_date: last day
        :rtype: hr.leave.mandatory.day
        """
        domain = [
            ('start_date', '<=', end_date),
            ('end_date', '>=', start_date),
            ('company_id', '=', self.company_id.id or self.env.company.id),
            '|',
            ('resource_calendar_id', '=', False),
            ('resource_calendar_id', 'in', self.resource_calendar_id.ids),
        ]

        if self.job_id:
            domain += [
                ('job_ids', 'in', [False] + self.job_id.ids),
            ]
        if self.department_id:
            department_ids = self.department_id.ids
            domain += [
                '|',
                ('department_ids', '=', False),
                ('department_ids', 'parent_of', department_ids),
            ]
        else:
            domain += [('department_ids', '=', False)]

        return self.env['hr.leave.mandatory.day'].search(domain)

    @api.model
    def _get_contextual_employee(self):
        """Return the employee of the context, or the user's employee.

        The context keys ``employee_id`` and ``default_employee_id`` are read in this order.

        :rtype: hr.employee
        """
        ctx = self.env.context
        if self.env.context.get('employee_id') is not None:
            return self.browse(ctx.get('employee_id'))
        if self.env.context.get('default_employee_id') is not None:
            return self.browse(ctx.get('default_employee_id'))
        return self.env.user.employee_id

    def _get_consumed_leaves(self, work_entry_types, target_date=False, ignore_future=False, precomputed_allocations={}, same_year_only=False):
        """Compute, per allocation, the time off taken and the balance of the employees.

        The requests to approve or approved (``'confirm'``, ``'validate1'``, ``'validate'``) of
        the given types are deducted from the validated allocations covering them, in this
        order: allocations with an end date (the earliest first), accrual allocations, then the
        others. Requests starting after ``target_date`` while an accrual allocation runs are not
        deducted but rechecked against the future accrual. The amounts are in the
        ``unit_of_measure`` of each type. Requests listed in the context key
        ``ignored_leave_ids`` are ignored. Requests of other types can be deducted from the
        allocations of a type, see
        :meth:`~odoo.addons.hr_holidays.models.hr_work_entry_type.HrWorkEntryType._get_allocation_work_entry_type_per_leave_type`.

        :param work_entry_types: ``hr.work.entry.type`` records to consider
        :param datetime.date target_date: date of the balance, today by default; the accrual
            allocations include what they will have accrued by then
        :param bool ignore_future: only consider requests starting by ``target_date`` and no
            future accrual
        :param dict precomputed_allocations: ``{allocation: allocation_data}`` already computed
            for ``target_date`` (see ``hr.leave.allocation._process_accrual_plans()``), used as
            is
        :param bool same_year_only: only consider requests starting in the year of
            ``target_date``
        :return: ``(consumed, to_recheck)``:

            - ``consumed[employee][work_entry_type][allocation]`` is a dict with the keys
              ``<unit>_max_leaves``, ``<unit>_accrual_bonus`` (accrual granted by
              ``target_date``), ``<unit>_leaves_taken`` and ``<unit>_remaining_leaves`` (approved
              requests only), ``<unit>_virtual_leaves_taken`` and
              ``<unit>_virtual_remaining_leaves`` (all requests), where ``<unit>`` is ``days`` or
              ``hours`` after the type's unit, plus ``<other unit>_taken`` and
              ``<other unit>_remaining`` in the other unit. Types without allocation use the key
              ``False`` instead of an allocation.
            - ``to_recheck[employee][work_entry_type]`` is a dict with ``excess_days``
              (``{date: {'amount', 'is_virtual', 'leave_id'}}``, the time not covered by any
              allocation), ``to_recheck_leaves`` (the future requests not deducted) and
              ``exceeding_duration`` (negative or zero, what the future accrual will miss to cover
              them).
        :rtype: tuple
        """
        employees = self or self._get_contextual_employee()
        allocation_type_per_leave_type = work_entry_types._get_allocation_work_entry_type_per_leave_type()
        leaves_domain = [
            ('work_entry_type_id', 'in', [leave_type.id for leave_type in allocation_type_per_leave_type]),
            ('employee_id', 'in', employees.ids),
            ('state', 'in', ['confirm', 'validate1', 'validate']),
        ]
        if self.env.context.get('ignored_leave_ids'):
            leaves_domain.append(('id', 'not in', self.env.context.get('ignored_leave_ids')))

        if not target_date:
            target_date = fields.Date.today()
        if ignore_future:
            leaves_domain.append(('date_from', '<=', target_date))
        if same_year_only:
            leaves_domain.append(('date_from', '>=', datetime.combine(date(target_date.year, 1, 1), time.min)))
            leaves_domain.append(('date_from', '<=', datetime.combine(date(target_date.year, 12, 31), time.max)))
        leaves = self.env['hr.leave'].search(leaves_domain)
        leaves_per_employee_type = defaultdict(lambda: defaultdict(lambda: self.env['hr.leave']))
        for leave in leaves:
            leaves_per_employee_type[leave.employee_id][allocation_type_per_leave_type[leave.work_entry_type_id]] |= leave

        allocations = self.env['hr.leave.allocation'].with_context(active_test=False).search([
            ('employee_id', 'in', employees.ids),
            ('work_entry_type_id', 'in', work_entry_types.ids),
            ('state', '=', 'validate'),
        ])
        allocations_per_employee_type = defaultdict(lambda: defaultdict(lambda: self.env['hr.leave.allocation']))
        for allocation in allocations:
            allocations_per_employee_type[allocation.employee_id][allocation.work_entry_type_id] |= allocation

        # _get_consumed_leaves returns a tuple of two dictionnaries.
        # 1) The first is a dictionary to map the number of days/hours of leaves taken per allocation
        # The structure is the following:
        # - KEYS:
        # allocation_leaves_consumed
        #  |--employee_id
        #      |--work_entry_type_id
        #          |--allocation
        #              |--{days,hours}_virtual_leaves_taken
        #              |--{days,hours}_leaves_taken
        #              |--{days,hours}_virtual_remaining_leaves
        #              |--{days,hours}_remaining_leaves
        #              |--{days,hours}_max_leaves
        #              |--{days,hours}_accrual_bonus
        # - VALUES:
        # Integer representing the number of (virtual) remaining leaves, (virtual) leaves taken or max leaves
        # for each allocation.
        # leaves_taken and remaining_leaves only take into account validated leaves, while the "virtual" equivalent are
        # also based on leaves in "confirm" or "validate1" state.
        # Accrual bonus gives the amount of additional leaves that will have been granted at the given
        # target_date in comparison to today.
        # These 6 keys are always prefixed with the unit they're expressed in. The leave type's own
        # request unit (the "primary" one) gets the full set above; the complementary unit is always
        # also tracked in the same pass, but only exposed as its `_taken`/`_remaining` pair (e.g. a
        # day-based type's hours_taken/hours_remaining) - see l10n_be_hr_payroll's negative-hours warning.
        # 2) The second is a dictionary mapping the remaining days per employee and per leave type that are either
        # not taken into account by the allocations, mainly because accruals don't take future leaves into account.
        # This is used to warn the user if the leaves they takes bring them above their available limit.
        # - KEYS:
        # allocation_leaves_consumed
        #  |--employee_id
        #      |--work_entry_type_id
        #          |--to_recheck_leaves
        #          |--excess_days
        #          |--exceeding_duration
        # - VALUES:
        # "to_recheck_leaves" stores every leave that is not yet taken into account by the "allocation_leaves_consumed" dictionary.
        # "excess_days" represents the excess amount that somehow isn't taken into account by the first dictionary.
        # "exceeding_duration" sum up the to_recheck_leaves duration and compares it to the maximum allocated for that time period.
        allocations_leaves_consumed = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: 0))))

        to_recheck_leaves_per_work_entry_type = defaultdict(lambda:
            defaultdict(lambda: {
                'excess_days': defaultdict(lambda: {
                    'amount': 0,
                    'is_virtual': True,
                }),
                'exceeding_duration': 0,
                'to_recheck_leaves': self.env['hr.leave']
            })
        )
        for allocation in allocations:
            allocation_data = allocations_leaves_consumed[allocation.employee_id][allocation.work_entry_type_id][allocation]
            future_leaves = 0
            if precomputed_alloc := precomputed_allocations.get(allocation):
                max_leaves = allocation._convert_from_type_request_unit(
                    precomputed_alloc['allocated_duration'], allocation.work_entry_type_id.unit_of_measure, precomputed_alloc)
            else:
                if allocation.accrual_plan_id and not ignore_future:
                    future_leaves = allocation._get_additionnal_future_leaves_on(target_date, precomputed_allocations)
                max_leaves = (allocation.number_of_hours
                    if allocation.work_entry_type_id.unit_of_measure == 'hour'
                    else allocation.number_of_days) + future_leaves
            allocation_data.update({
                'max_leaves': max_leaves,
                'accrual_bonus': future_leaves,
                'virtual_remaining_leaves': max_leaves,
                'remaining_leaves': max_leaves,
                'leaves_taken': 0,
                'virtual_leaves_taken': 0,
            })

        for employee in employees:
            for work_entry_type in work_entry_types:
                if not work_entry_type.requires_allocation:
                    # Ensure that time types that do not require allocation are
                    # still stored in the consumed allocation leaves.
                    # False is the special key used for this type of leave
                    allocations_leaves_consumed[employee][
                        work_entry_type
                    ][False].update(
                        {
                            "max_leaves": 0,
                            "accrual_bonus": 0,
                            "virtual_remaining_leaves": 0,
                            "remaining_leaves": 0,
                            "leaves_taken": 0,
                            "virtual_leaves_taken": 0,
                        }
                    )

                if work_entry_type.unit_of_measure == 'day':
                    primary_amount_field, primary_unit = 'number_of_days', 'days'
                    secondary_amount_field, secondary_unit = 'number_of_hours', 'hours'
                else:
                    primary_amount_field, primary_unit = 'number_of_hours', 'hours'
                    secondary_amount_field, secondary_unit = 'number_of_days', 'days'

                # Always also track the complementary unit in the same pass (e.g. hours
                # alongside a day-based type's own days), so any caller can read it without
                # needing its own extra query - see l10n_be_hr_payroll's negative-hours warning.
                # It never blocks: unlike the primary counter, its leftover just goes negative
                # on the last allocation touched instead of raising an excess.
                secondary_data = defaultdict(lambda: {
                    'virtual_remaining_leaves': 0, 'remaining_leaves': 0, 'leaves_taken': 0, 'virtual_leaves_taken': 0,
                })
                for allocation in allocations_per_employee_type[employee][work_entry_type]:
                    secondary_max = allocation[secondary_amount_field]
                    secondary_data[allocation].update({'virtual_remaining_leaves': secondary_max, 'remaining_leaves': secondary_max})

                # primary is the blocking one: unfit leftover is real excess, recorded into its
                # own to_recheck['excess_days']. secondary never blocks: its leftover is applied
                # to the last allocation touched instead, let it go negative.
                primary = {
                    'amount_field': primary_amount_field, 'unit': primary_unit,
                    'data': allocations_leaves_consumed[employee][work_entry_type],
                    'to_recheck': to_recheck_leaves_per_work_entry_type[employee][work_entry_type],
                }
                secondary = {
                    'amount_field': secondary_amount_field, 'unit': secondary_unit,
                    'data': secondary_data,
                    'to_recheck': {
                        'to_recheck_leaves': self.env['hr.leave'],
                        'excess_days': defaultdict(lambda: {'amount': 0, 'is_virtual': True}),
                        'exceeding_duration': 0,
                    },
                }

                def _consume_from_allocation(counter, remaining, allocation, duration_info, partial, leave):
                    """Take as much of `remaining` as `allocation` can still give `counter`, and
                    return what's left of it."""
                    if not remaining:
                        return remaining
                    duration = duration_info[counter['unit']] if partial else leave[counter['amount_field']]
                    max_allowed_duration = min(duration, counter['data'][allocation]['virtual_remaining_leaves'])
                    if not max_allowed_duration:
                        return remaining
                    allocated_time = min(max_allowed_duration, remaining)
                    counter['data'][allocation]['virtual_leaves_taken'] += allocated_time
                    counter['data'][allocation]['virtual_remaining_leaves'] -= allocated_time
                    if leave.state == 'validate':
                        counter['data'][allocation]['leaves_taken'] += allocated_time
                        counter['data'][allocation]['remaining_leaves'] -= allocated_time
                    return remaining - allocated_time

                allocations_with_date_to, accrual_allocations, other_allocations = allocations_per_employee_type[employee][work_entry_type].partitioned(
                    'date_to', 'accrual_plan_id',
                )
                # Defines the order in which allocation will be used to take the leaves in priority
                sorted_leave_allocations = allocations_with_date_to.sorted(key='date_to') + accrual_allocations + other_allocations

                for leave in leaves_per_employee_type[employee][work_entry_type].sorted('date_from'):
                    if leave.date_from.date() > target_date and sorted_leave_allocations.filtered(lambda a:
                        a.accrual_plan_id and
                        (not a.date_to or a.date_to >= target_date) and
                        a.date_from <= leave.date_to.date()
                    ):
                        for counter in (primary, secondary):
                            counter['to_recheck']['to_recheck_leaves'] |= leave
                        continue

                    if work_entry_type.requires_allocation:
                        # primary and secondary each track their own remaining amount; the loop
                        # stops once both are done.
                        remaining_primary = leave[primary['amount_field']]
                        remaining_secondary = leave[secondary['amount_field']]
                        last_allocation = None
                        for allocation in sorted_leave_allocations:
                            if not remaining_primary and not remaining_secondary:
                                break
                            # We don't want to include future leaves linked to accruals into the total count of available leaves.
                            # However, we'll need to check if those leaves take more than what will be accrued in total of those days
                            # to give a warning if the total exceeds what will be accrued.
                            if allocation.date_from > leave.date_to.date() or (allocation.date_to and allocation.date_to < leave.date_from.date()):
                                continue
                            last_allocation = allocation
                            interval_start = max(
                                leave.date_from,
                                datetime.combine(allocation.date_from, time.min)
                            )
                            interval_end = min(
                                leave.date_to,
                                datetime.combine(allocation.date_to, time.max)
                                if allocation.date_to else leave.date_to
                            )
                            partial = leave.date_from != interval_start or leave.date_to != interval_end
                            duration_info = employee._get_calendar_attendances(
                                interval_start.replace(tzinfo=UTC), interval_end.replace(tzinfo=UTC)
                            ) if partial else None

                            remaining_primary = _consume_from_allocation(primary, remaining_primary, allocation, duration_info, partial, leave)
                            remaining_secondary = _consume_from_allocation(secondary, remaining_secondary, allocation, duration_info, partial, leave)

                        leave_duration = round(remaining_primary, 2)
                        if leave_duration > 0:
                            primary['to_recheck']['excess_days'][leave.date_to.date()] = {
                                'amount': leave_duration,
                                'is_virtual': leave.state != 'validate',
                                'leave_id': leave.id,
                            }
                        if last_allocation is not None:
                            deficit = round(remaining_secondary, 2)
                            if deficit > 0:
                                secondary['data'][last_allocation]['virtual_leaves_taken'] += deficit
                                secondary['data'][last_allocation]['virtual_remaining_leaves'] -= deficit
                                if leave.state == 'validate':
                                    secondary['data'][last_allocation]['leaves_taken'] += deficit
                                    secondary['data'][last_allocation]['remaining_leaves'] -= deficit
                    else:
                        for counter in (primary, secondary):
                            allocated_time = leave[counter['amount_field']]
                            counter['data'][False]['virtual_leaves_taken'] += allocated_time
                            counter['data'][False]['virtual_remaining_leaves'] -= allocated_time
                            if leave.state == 'validate':
                                counter['data'][False]['remaining_leaves'] -= allocated_time
                                counter['data'][False]['leaves_taken'] += allocated_time

                for data in allocations_leaves_consumed[employee][work_entry_type].values():
                    for generic_key in ('max_leaves', 'accrual_bonus', 'leaves_taken', 'virtual_leaves_taken', 'remaining_leaves', 'virtual_remaining_leaves'):
                        data[f'{primary_unit}_{generic_key}'] = data.pop(generic_key)

                for allocation, data in secondary_data.items():
                    allocations_leaves_consumed[employee][work_entry_type][allocation].update({
                        f'{secondary_unit}_taken': data['leaves_taken'],
                        f'{secondary_unit}_remaining': data['virtual_remaining_leaves'],
                    })
        for employee in to_recheck_leaves_per_work_entry_type:
            for work_entry_type in to_recheck_leaves_per_work_entry_type[employee]:
                content = to_recheck_leaves_per_work_entry_type[employee][work_entry_type]
                consumed_content = allocations_leaves_consumed[employee][work_entry_type]
                primary_unit = 'hours' if work_entry_type.unit_of_measure == 'hour' else 'days'
                if content['to_recheck_leaves']:
                    date_to_simulate = max(content['to_recheck_leaves'].mapped('date_from')).date()
                    latest_accrual_bonus = 0
                    date_accrual_bonus = 0
                    virtual_remaining = 0
                    additional_leaves_duration = 0
                    for allocation in consumed_content:
                        latest_accrual_bonus += allocation and allocation._get_additionnal_future_leaves_on(date_to_simulate, precomputed_allocations)
                        date_accrual_bonus += consumed_content[allocation][f'{primary_unit}_accrual_bonus']
                        virtual_remaining += consumed_content[allocation][f'{primary_unit}_virtual_remaining_leaves']
                    for leave in content['to_recheck_leaves']:
                        additional_leaves_duration += leave.number_of_hours if work_entry_type.unit_of_measure == 'hour' else leave.number_of_days
                    latest_remaining = virtual_remaining - date_accrual_bonus + latest_accrual_bonus
                    content['exceeding_duration'] = round(min(0, latest_remaining - additional_leaves_duration), 2)

        return (allocations_leaves_consumed, to_recheck_leaves_per_work_entry_type)

    def _get_hours_per_day(self, date_from):
        """Return the hours per day of the employee's calendar on ``date_from``.

        24 for a fully flexible calendar, 0 on an empty recordset. Single employee.

        :rtype: float
        """
        if not self:
            return 0
        calendars = self._get_calendars(date_from)
        calendar = calendars[self.id]
        return 24 if calendar._is_fully_flexible() else calendar.hours_per_day

    def _store_avatar_card_fields(self, res: Store.FieldList):
        super()._store_avatar_card_fields(res)
        res.attr("leave_back_datetime", version=False)
        res.attr("leave_back_in_afternoon", version=False)
        res.attr("leave_date_to", version=False)
        res.attr("leave_next_datetime", version=False)

    def _store_im_status_fields(self, res: Store.FieldList):
        super()._store_im_status_fields(res)
        res.attr("leave_back_datetime", version=False)
        res.attr("leave_back_in_afternoon", version=False)
        res.attr("leave_date_to", version=False)
        res.attr("leave_next_datetime", version=False)

    def _get_hours_for_date(self, target_date, day_period=None, count_non_working_days=False):
        """Return the local hours a working day of the employee starts and ends at.

        From the schedule of the version on ``target_date`` (the company's schedule on an empty
        recordset). A day off borrows the hours of the nearest working day, the day after
        first; a fully flexible schedule returns ``(0, 24)``. Duration-based attendances, flexible
        schedules and ``count_non_working_days`` give the hours per day centered on noon.

        :param datetime.date target_date: the day
        :param str day_period: ``'morning'`` or ``'afternoon'`` to get the hours of a half day
        :param bool count_non_working_days: treat days off as working days
        :return: ``(hour_from, hour_to)`` as float hours
        :rtype: tuple
        """
        if self:
            self.ensure_one()
        if not target_date:
            err = "Target Date cannot be empty"
            raise ValueError(err)

        def around_noon(hours_a_day):
            half = hours_a_day / 2.0
            if day_period:
                return (12.0 - half, 12.0) if day_period == 'morning' else (12.0, 12.0 + half)
            return (12.0 - half, 12.0 + half)

        calendar = self.env.company.resource_calendar_id
        if self:
            version = self._get_version(target_date)
            if version._is_fully_flexible():
                return (0, 24)
            if version._is_flexible():
                # no average day configured: treat as fully flexible
                return around_noon(version.resource_calendar_id.hours_per_day) if version.resource_calendar_id.hours_per_day else (0, 24)
            calendar = version.resource_calendar_id
        # a variable schedule declares no average day
        hours_a_day = calendar.hours_per_day or HOURS_PER_DAY
        if count_non_working_days:
            return around_noon(hours_a_day)

        attendance_ids = calendar.attendance_ids
        if not attendance_ids:
            return around_noon(hours_a_day)

        def hours_of(day):
            attendances = attendance_ids._filter_by_date(day)
            if duration_based := attendances.filtered('duration_based'):
                return around_noon(sum(duration_based.mapped('duration_hours')))
            if not day_period:
                bounds = [(att.hour_from, att.hour_to) for att in attendances]
            else:
                # a full day covers the half asked for, up to midday
                keep_half = min if day_period == 'morning' else max
                bounds = [
                    (att.hour_from, att.hour_to) if att.day_period == day_period
                    else (keep_half(att.hour_from, 12.0), keep_half(att.hour_to, 12.0))
                    for att in attendances
                    if att.day_period in (day_period, 'full_day')
                ]
            return (min(f for f, _t in bounds), max(t for _f, t in bounds)) if bounds else None

        # a day the schedule leaves out borrows the nearest day it does name, the day after first
        days_away = (0, *(sign * away for away in range(1, 8) for sign in (1, -1)))
        for away in days_away:
            if hours := hours_of(target_date + timedelta(days=away)):
                return hours
        return around_noon(hours_a_day)

    def _adjust_leaves(self, leave_intervals):
        """Extend the leave intervals of time off by day or half day to whole days or halves.

        A time off by day covers its days from midnight to midnight, a half day from midnight or
        noon to noon or midnight.

        :param Intervals leave_intervals: leave intervals of one employee
        :rtype: Intervals
        """
        adjusted_leaves = Intervals([])
        for (start, stop, leave) in leave_intervals:
            tz = start.tzinfo
            holiday = leave.holiday_id
            leave_start = start
            leave_stop = stop
            if holiday and holiday.work_entry_type_request_unit == 'half_day':
                leave_start = datetime.combine(start.date(), time(12) if holiday.request_duration == 'pm' else time.min, tz)
                if holiday.request_duration == 'am':
                    leave_stop = datetime.combine(stop.date(), time(12), tz)
                else:
                    leave_stop = datetime.combine(stop.date() + timedelta(days=1), time.min, tz)
            elif holiday and holiday.work_entry_type_request_unit == 'day':
                leave_start = datetime.combine(start.date(), time.min, tz)
                leave_stop = datetime.combine(stop.date() + timedelta(days=1), time.min, tz)
            adjusted_leaves |= Intervals([(leave_start, leave_stop, leave)])
        return adjusted_leaves
