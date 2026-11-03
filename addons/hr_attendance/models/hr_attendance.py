# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
from calendar import monthrange
from collections import defaultdict
from datetime import UTC, datetime, time, timedelta
from random import randint
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import _, api, exceptions, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import convert, float_compare, float_is_zero, format_datetime
from odoo.tools.date_utils import float_to_time, sum_intervals, time_to_float
from odoo.tools.intervals import Intervals

_logger = logging.getLogger(__name__)


def get_google_maps_url(latitude, longitude):
    return "https://maps.google.com?q=%s,%s" % (latitude, longitude)


class HrAttendance(models.Model):
    _name = 'hr.attendance'
    _description = "Attendance"
    _order = "check_in desc"
    _inherit = ["mail.thread", "hr.time.rule.source.mixin"]

    _time_rule_source_field = 'source_attendance_id'
    _time_rule_output_field = 'overtime_attendance_ids'
    _time_rule_span_start_field = 'check_in'
    _time_rule_span_end_field = 'check_out'

    def _default_employee(self):
        return self.env.user.employee_id

    employee_id = fields.Many2one('hr.employee', string="Employee", default=_default_employee, required=True,
        ondelete='cascade', index=True)
    department_id = fields.Many2one('hr.department', string="Department", related="employee_id.department_id",
        readonly=True)
    manager_id = fields.Many2one(comodel_name='hr.employee', related="employee_id.parent_id", readonly=True,
        export_string_translation=False)
    attendance_manager_id = fields.Many2one('res.users', related="employee_id.attendance_manager_id",
        export_string_translation=False)
    is_manager = fields.Boolean(compute="_compute_is_manager")
    is_own = fields.Boolean(compute="_compute_is_manager")
    can_edit = fields.Boolean(compute="_compute_can_edit")
    check_in = fields.Datetime(string="Check In", default=fields.Datetime.now, required=True, tracking=True, index=True)
    check_out = fields.Datetime(string="Check Out", tracking=True)
    date = fields.Date(string="Date", compute='_compute_date', store=True, index=True, precompute=True, required=True)
    worked_hours = fields.Float(string='Worked Hours', compute='_compute_worked_hours', store=True, readonly=True)
    color = fields.Integer(compute='_compute_color', export_string_translation=False)
    in_latitude = fields.Float(string="Latitude", digits=(10, 7), readonly=True, aggregator=None)
    in_longitude = fields.Float(string="Longitude", digits=(10, 7), readonly=True, aggregator=None)
    in_location = fields.Char(help="Based on GPS-Coordinates if available or on IP Address")
    in_ip_address = fields.Char(string="IP Address", readonly=True)
    in_browser = fields.Char(string="Browser", readonly=True)
    in_mode = fields.Selection(string="Mode",
                               selection=[('kiosk', "Kiosk"),
                                          ('systray', "Systray"),
                                          ('manual', "Manual"),
                                          ('technical', 'Technical')],
                               readonly=True,
                               default='manual')
    in_image = fields.Binary(string="Check-In Image")
    out_latitude = fields.Float(digits=(10, 7), readonly=True, aggregator=None)
    out_longitude = fields.Float(digits=(10, 7), readonly=True, aggregator=None)
    out_location = fields.Char(help="Based on GPS-Coordinates if available or on IP Address")
    out_ip_address = fields.Char(string="Out IP Address", readonly=True)
    out_browser = fields.Char(readonly=True)
    out_mode = fields.Selection(selection=[('kiosk', "Kiosk"),
                                           ('systray', "Systray"),
                                           ('manual', "Manual"),
                                           ('technical', 'Technical'),
                                           ('auto_check_out', 'Automatic Check-Out')],
                                readonly=True,
                                default='manual')
    device_tracking_enabled = fields.Boolean(related="employee_id.company_id.attendance_device_tracking")
    day_of_date = fields.Selection(
        compute='_compute_day_of_date',
        store=True,
        string="Day",
        index=True,
        selection=[('0', "Monday"), ('1', "Tuesday"), ('2', "Wednesday"), ('3', "Thursday"), ('4', "Friday"), ('5', "Saturday"), ('6', "Sunday")],
    )
    resource_calendar_id = fields.Many2one(related='employee_id.resource_calendar_id', string="Working Schedule")
    break_duration = fields.Float(string="Break Duration", tracking=True, help="Extra unpaid break duration (hours)")
    # compute_sudo: the domain is computed for every user displaying the time
    # type (e.g. My Attendances), even without read access on the time types;
    # the dropdown itself still applies the user's access rights.
    allowed_work_entry_type_ids = fields.Many2many(
        'hr.work.entry.type', compute='_compute_allowed_work_entry_type_ids', compute_sudo=True)
    work_entry_type_id = fields.Many2one(
        'hr.work.entry.type', string="Time Type", index=True, required=True,
        default=lambda self: self.env.company.sudo().attendance_work_entry_type_id,
        domain="[('id', 'in', allowed_work_entry_type_ids)]",
    )
    wet_display_code = fields.Char(related='work_entry_type_id.display_code', export_string_translation=False)
    # color index of the linked work entry type, used by calendar/gantt views
    wet_color = fields.Integer(string="Work Entry Color", related='work_entry_type_id.color', export_string_translation=False)

    state = fields.Selection([
        ('draft', 'Draft'),
        ('validated', 'Validated'),
        ('refused', 'Refused'),
    ], string='Status', required=True, default='draft', index=True, tracking=True, readonly=True, copy=False)

    # time rule engine output fields
    time_rule_id = fields.Many2one('hr.time.rule', index=True)
    source_attendance_id = fields.Many2one('hr.attendance', index=True)
    overtime_attendance_ids = fields.One2many('hr.attendance', 'source_attendance_id')
    # set to True on surviving output records when their source is modified or deleted
    source_stale = fields.Boolean(default=False, copy=False, export_string_translation=False)

    @api.depends('date')
    def _compute_day_of_date(self):
        for record in self:
            if record.date:
                record.day_of_date = str(record.date.weekday())
            else:
                record.day_of_date = False

    @api.depends("check_in", "employee_id")
    def _compute_date(self):
        for attendance in self:
            if not attendance.employee_id or not attendance.check_in:  # weird precompute edge cases. Never after creation
                attendance.date = datetime.today()
                continue
            tz = ZoneInfo(attendance.employee_id._get_tz())
            attendance.date = attendance.check_in.replace(tzinfo=UTC).astimezone(tz).date()

    def _compute_color(self):
        for attendance in self:
            if attendance.check_out:
                attendance.color = 1 if attendance.worked_hours > 16 or attendance.out_mode == 'technical' else 0
            else:
                attendance.color = 1 if attendance.check_in < (datetime.today() - timedelta(days=1)) else 10

    @api.depends('employee_id', 'check_in', 'check_out', 'work_entry_type_id', 'source_stale')
    def _compute_display_name(self):
        for attendance in self:
            wet = attendance.work_entry_type_id
            wet_name = wet.display_code or wet.name or ''
            if not attendance.check_out:
                name = wet_name or _("In Progress")
            else:
                total_mins = round(attendance.worked_hours * 60)
                h, m = divmod(total_mins, 60)
                dur = f"{h}h {m}m" if m else f"{h}h"
                name = f"{wet_name} - {dur}" if wet_name else dur
            attendance.display_name = f"⚠ {name}" if attendance.source_stale else name

    @api.depends_context('uid')
    @api.depends('employee_id')
    def _compute_is_manager(self):
        have_manager_right = self.env.user.has_group('hr_attendance.group_hr_attendance_user')
        have_officer_right = self.env.user.has_group('hr_attendance.group_hr_attendance_officer')
        have_own_right = self.env.user.has_group('hr_attendance.group_hr_attendance_own')
        for attendance in self:
            attendance.is_manager = have_manager_right or \
                (have_officer_right and attendance.attendance_manager_id.id == self.env.user.id)
            attendance.is_own = have_own_right and attendance.employee_id.user_id == self.env.user

    @api.depends('is_manager', 'is_own')
    def _compute_can_edit(self):
        for attendance in self:
            attendance.can_edit = attendance.is_manager or attendance.is_own

    @api.depends('employee_id.company_id.country_id')
    def _compute_allowed_work_entry_type_ids(self):
        countries = self.employee_id.company_id.country_id
        domain = self._get_work_entry_type_domain(
            country_ids=countries.ids + [False])
        # key on the country id: _read_group returns the "no country" group as
        # an empty res.country recordset, whose id is False
        types_by_country = {
            country.id: work_entry_types
            for country, work_entry_types in self.env['hr.work.entry.type']._read_group(
                domain, ['country_id'], ['id:recordset'])
        }
        generic_types = types_by_country.get(False, self.env['hr.work.entry.type'])
        for attendance in self:
            country = attendance.employee_id.company_id.country_id
            attendance.allowed_work_entry_type_ids = \
                types_by_country.get(country.id, generic_types)

    def _get_work_entry_type_domain(self, country_ids=None):
        if country_ids is None:
            country_ids = [self.employee_id.company_id.country_id.id]
        domain = [('count_as', '=', 'working_time')]
        if country_ids:
            domain.append(('country_id', 'in', country_ids))
        else:
            domain.append(('country_id', '=', False))
        return domain

    @api.depends('check_in', 'check_out', 'break_duration')
    def _compute_worked_hours(self):
        """Compute ``worked_hours``: ``check_out - check_in`` in hours, minus ``break_duration``.

        The schedule (lunch break included) is not used. Open attendances get ``0``.
        """
        for attendance in self:
            if attendance.check_out and attendance.check_in and attendance.employee_id:
                attendance.worked_hours = (
                    time_to_float(attendance.check_out - attendance.check_in)
                ) - attendance.break_duration
            else:
                attendance.worked_hours = False

    @api.constrains('break_duration', 'check_in', 'check_out')
    def _check_break_duration(self):
        """Check that ``break_duration`` is positive, only set on closed attendances and not
        longer than the attendance.

        :raise ValidationError: if one of these conditions is not met
        """
        for attendance in self:
            if float_compare(attendance.break_duration, 0.0, precision_digits=4) < 0:
                raise ValidationError(self.env._("Break duration cannot be negative."))
            if not attendance.check_out and not float_is_zero(attendance.break_duration, precision_digits=4):
                raise ValidationError(self.env._(
                    "You can only set a break duration once the employee has checked out."
                ))
            if attendance.check_in and attendance.check_out and attendance.break_duration:
                total_hours = time_to_float(attendance.check_out - attendance.check_in)
                if float_compare(attendance.break_duration, total_hours, precision_digits=4) > 0:
                    raise ValidationError(self.env._("Breaks cannot be longer than the attendance time"))

    @api.constrains('check_in', 'check_out')
    def _check_validity_check_in_check_out(self):
        """Check that ``check_out`` is not earlier than ``check_in``.

        :raise ValidationError: if it is
        """
        for attendance in self:
            if attendance.check_in and attendance.check_out:
                if attendance.check_out < attendance.check_in:
                    raise exceptions.ValidationError(_('"Check Out" time cannot be earlier than "Check In" time.'))

    @api.constrains('check_in', 'check_out', 'employee_id')
    def _check_validity(self):
        """Check the attendance against the other attendances of the employee.

        An employee has at most one open attendance (without ``check_out``) and no overlapping
        attendances. Skipped when the context has ``skip_time_rules``, i.e. for the writes of
        the time rule pipeline, the refusal and the automatic check-out.

        :raise ValidationError: if the attendance overlaps another one or if another attendance
            of the employee is still open
        """
        if self.env.context.get('skip_time_rules'):
            return
        for attendance in self:
            # we take the latest attendance before our check_in time and check it doesn't overlap with ours
            last_attendance_before_check_in = self.env['hr.attendance'].search([
                ('employee_id', '=', attendance.employee_id.id),
                ('check_in', '<=', attendance.check_in),
                ('id', '!=', attendance.id),
            ], order='check_in desc', limit=1)
            if last_attendance_before_check_in and last_attendance_before_check_in.check_out and last_attendance_before_check_in.check_out > attendance.check_in:
                raise exceptions.ValidationError(_("Cannot create new attendance record for %(empl_name)s, the employee was already checked in on %(datetime)s",
                                                   empl_name=attendance.employee_id.name,
                                                   datetime=format_datetime(self.env, last_attendance_before_check_in.check_in, dt_format=False)))

            if not attendance.check_out:
                # if our attendance is "open" (no check_out), we verify there is no other "open" attendance
                no_check_out_attendances = self.env['hr.attendance'].search([
                    ('employee_id', '=', attendance.employee_id.id),
                    ('check_out', '=', False),
                    ('id', '!=', attendance.id),
                ], order='check_in desc', limit=1)
                if no_check_out_attendances:
                    raise exceptions.ValidationError(_("Cannot create new attendance record for %(empl_name)s, the employee hasn't checked out since %(datetime)s",
                                                       empl_name=attendance.employee_id.name,
                                                       datetime=format_datetime(self.env, no_check_out_attendances.check_in, dt_format=False)))
            else:
                # we verify that the latest attendance with check_in time before our check_out time
                # is the same as the one before our check_in time computed before, otherwise it overlaps
                last_attendance_before_check_out = self.env['hr.attendance'].search([
                    ('employee_id', '=', attendance.employee_id.id),
                    ('check_in', '<', attendance.check_out),
                    ('id', '!=', attendance.id),
                ], order='check_in desc', limit=1)
                if last_attendance_before_check_out and last_attendance_before_check_in != last_attendance_before_check_out:
                    raise exceptions.ValidationError(_("Cannot create new attendance record for %(empl_name)s, the employee was already checked in on %(datetime)s",
                                                       empl_name=attendance.employee_id.name,
                                                       datetime=format_datetime(self.env, last_attendance_before_check_out.check_in, dt_format=False)))

<<<<<<< 95906182bf2a18bb830db4d1159dec295d94d0e1
    # fields whose change on a source attendance should warn surviving outputs
    _STALE_TRIGGER_FIELDS = frozenset({'check_in', 'check_out', 'break_duration', 'employee_id', 'work_entry_type_id'})
||||||| 755ec1869cca3d54806e37f96425dece227d09f5
    @api.model
    def _get_day_start_and_day(self, employee, dt):  # TODO probably no longer need by the end
        # Returns a tuple containing the datetime in naive UTC of the employee's start of the day
        # and the date it was for that employee
        if not dt.tzinfo:
            employee_tz = employee._get_tz(dt)[employee.id]
            date_employee_tz = dt.replace(tzinfo=UTC).astimezone(ZoneInfo(employee_tz))
        else:
            date_employee_tz = dt
        start_day_employee_tz = date_employee_tz.replace(hour=0, minute=0, second=0)
        return (start_day_employee_tz.astimezone(UTC).replace(tzinfo=None), start_day_employee_tz.date())

    def _get_week_date_range(self):
        assert self
        dates = self.mapped('date')
        date_start, date_end = min(dates), max(dates)
        date_start = date_start - relativedelta(days=date_start.weekday())
        date_end = date_end + relativedelta(days=6 - date_end.weekday())
        return date_start, date_end

    def _get_overtimes_to_update_domain(self):
        if not self:
            return Domain.FALSE
        domain_list = []
        for employee, attendances in self.filtered(lambda att: att.check_out).grouped('employee_id').items():
            tz = ZoneInfo(employee.sudo()._get_tz())
            local_check_in = min(attendances.mapped('check_in')).replace(tzinfo=UTC).astimezone(tz)
            local_check_out = max(attendances.mapped('check_out')).replace(tzinfo=UTC).astimezone(tz)
            versions = attendances.mapped(lambda att: att.employee_id.sudo()._get_version(att.date))
            rulesets = versions.ruleset_id
            # append this domain for weekly rules or flexible daily rules whose expected hours are capped weekly
            if (
                any(rule.quantity_period == 'week' for rule in rulesets.sudo().rule_ids)
                or any(
                    version.is_flexible
                    and version.hours_per_week
                    and any(
                        rule.base_off == 'quantity'
                        and rule.quantity_period == 'day'
                        and rule.expected_hours_from_contract
                        for rule in version.ruleset_id.sudo().rule_ids
                    )
                    for version in versions
                )
            ):
                date_from = local_check_in.date() + relativedelta(weekday=MO(-1))
                date_to = local_check_out.date() + relativedelta(weekday=SU)
            else:
                date_from = local_check_in.date()
                date_to = local_check_out.date()

            domain_list.append(Domain.AND([
                Domain('employee_id', '=', employee.id),
                Domain('check_in', '<=', datetime.combine(date_to, datetime.max.time()).replace(tzinfo=tz).astimezone(UTC).replace(tzinfo=None)),
                Domain('check_out', '>', datetime.combine(date_from, datetime.min.time()).replace(tzinfo=tz).astimezone(UTC).replace(tzinfo=None)),
            ]))
        if not domain_list:
            return Domain.FALSE
        return Domain.OR(domain_list) if len(domain_list) > 1 else domain_list[0]

    def _update_overtime(self, attendance_domain=None):
        if not attendance_domain:
            attendance_domain = self._get_overtimes_to_update_domain()
        all_attendances = (self | self.env['hr.attendance'].search(attendance_domain)).filtered_domain([('check_out', '!=', False)])
        if not all_attendances:
            return
        all_overtime_lines = all_attendances.linked_overtime_ids
        manual_overtimes = set(all_overtime_lines.filtered(
            lambda l: l.manual_duration != l.duration or l.status == 'to_approve'
        ).mapped(lambda l: (l.attendance_id.id, l.date)))
        all_overtime_lines.unlink()

        # An attendance crossing midnight shares a day with attendances outside
        # the domain, they are needed to compute that day but keep their overtimes
        recomputed_attendance_ids = set(all_attendances.ids)
        all_attendances |= self.env['hr.attendance'].search(all_attendances._get_overtimes_to_update_domain())

        start_check_in = min(all_attendances.mapped('check_in')).date() - relativedelta(days=1)  # for timezone
        min_check_in = datetime.combine(start_check_in, time.min).replace(tzinfo=UTC)

        end_check_out = max(all_attendances.mapped('check_out')).date() + relativedelta(days=1)
        max_check_out = datetime.combine(end_check_out, time.max).replace(tzinfo=UTC)  # for timezone

        version_periods_by_employee = all_attendances.employee_id.sudo()._get_version_periods(start_check_in, end_check_out)
        version_periods_by_employee = {
            emp: [
                (
                    datetime.combine(p_start, time.min).replace(tzinfo=UTC),
                    datetime.combine(p_stop, time.max).replace(tzinfo=UTC),
                    v)
                for p_start, p_stop, v in periods
            ]
            for emp, periods in version_periods_by_employee.items()
        }
        attendances_by_employee = all_attendances.grouped('employee_id')
        attendances_by_ruleset = defaultdict(lambda: self.env['hr.attendance'])
        for employee, emp_attendance in attendances_by_employee.items():
            if employee not in version_periods_by_employee:
                continue
            for attendance in emp_attendance:
                attendance_intervals = Intervals([(
                    attendance.check_in.replace(tzinfo=UTC),
                    attendance.check_out.replace(tzinfo=UTC),
                    self.env['hr.version'])])
                inter = Intervals(version_periods_by_employee[employee]) & attendance_intervals
                if not inter:
                    continue
                version = inter._items[0][2]
                ruleset = version.ruleset_id
                if ruleset:
                    attendances_by_ruleset[ruleset] += attendance
        employees = all_attendances.employee_id
        schedules_intervals_by_employee = employees._get_schedules_by_employee_by_work_type(min_check_in, max_check_out, version_periods_by_employee)
        overtime_vals_list = []
        for ruleset, ruleset_attendances in attendances_by_ruleset.items():
            attendances_dates = list(chain(*ruleset_attendances._get_dates().values()))
            overtime_vals_list.extend([
                {
                    **val,
                    'status': 'to_approve'
                } if (val['attendance_id'], val['date']) in manual_overtimes else val
                for val in ruleset.rule_ids._generate_overtime_vals(min(attendances_dates), max(attendances_dates), ruleset_attendances, schedules_intervals_by_employee)
                if val['attendance_id'] in recomputed_attendance_ids
            ])
        self.env['hr.attendance.overtime.line'].create(overtime_vals_list)

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        res._update_overtime()
        return res
=======
    @api.model
    def _get_day_start_and_day(self, employee, dt):  # TODO probably no longer need by the end
        # Returns a tuple containing the datetime in naive UTC of the employee's start of the day
        # and the date it was for that employee
        if not dt.tzinfo:
            employee_tz = employee._get_tz(dt)[employee.id]
            date_employee_tz = dt.replace(tzinfo=UTC).astimezone(ZoneInfo(employee_tz))
        else:
            date_employee_tz = dt
        start_day_employee_tz = date_employee_tz.replace(hour=0, minute=0, second=0)
        return (start_day_employee_tz.astimezone(UTC).replace(tzinfo=None), start_day_employee_tz.date())

    def _get_week_date_range(self):
        assert self
        dates = self.mapped('date')
        date_start, date_end = min(dates), max(dates)
        date_start = date_start - relativedelta(days=date_start.weekday())
        date_end = date_end + relativedelta(days=6 - date_end.weekday())
        return date_start, date_end

    def _get_overtimes_to_update_domain(self):
        if not self:
            return Domain.FALSE
        domain_list = []
        for employee, attendances in self.filtered(lambda att: att.check_out).grouped('employee_id').items():
            tz = ZoneInfo(employee.sudo()._get_tz())
            local_check_in = min(attendances.mapped('check_in')).replace(tzinfo=UTC).astimezone(tz)
            local_check_out = max(attendances.mapped('check_out')).replace(tzinfo=UTC).astimezone(tz)
            versions = attendances.mapped(lambda att: att.employee_id.sudo()._get_version(att.date))
            rulesets = versions.ruleset_id
            # append this domain for weekly rules or flexible daily rules whose expected hours are capped weekly
            if (
                any(rule.quantity_period == 'week' for rule in rulesets.sudo().rule_ids)
                or any(
                    version.is_flexible
                    and version.hours_per_week
                    and any(
                        rule.base_off == 'quantity'
                        and rule.quantity_period == 'day'
                        and rule.expected_hours_from_contract
                        for rule in version.ruleset_id.sudo().rule_ids
                    )
                    for version in versions
                )
            ):
                date_from = local_check_in.date() + relativedelta(weekday=MO(-1))
                date_to = local_check_out.date() + relativedelta(weekday=SU)
            else:
                date_from = local_check_in.date()
                date_to = local_check_out.date()

            domain_list.append(Domain.AND([
                Domain('employee_id', '=', employee.id),
                Domain('check_in', '<=', datetime.combine(date_to, datetime.max.time()).replace(tzinfo=tz).astimezone(UTC).replace(tzinfo=None)),
                Domain('check_out', '>', datetime.combine(date_from, datetime.min.time()).replace(tzinfo=tz).astimezone(UTC).replace(tzinfo=None)),
            ]))
        if not domain_list:
            return Domain.FALSE
        return Domain.OR(domain_list) if len(domain_list) > 1 else domain_list[0]

    def _update_overtime(self, attendance_domain=None):
        if not attendance_domain:
            attendance_domain = self._get_overtimes_to_update_domain()
        all_attendances = (self | self.env['hr.attendance'].search(attendance_domain)).filtered_domain([('check_out', '!=', False)])
        if not all_attendances:
            return
        all_attendances.linked_overtime_ids.unlink()

        # An attendance crossing midnight shares a day with attendances outside
        # the domain, they are needed to compute that day but keep their overtimes
        recomputed_attendance_ids = set(all_attendances.ids)
        all_attendances |= self.env['hr.attendance'].search(all_attendances._get_overtimes_to_update_domain())

        start_check_in = min(all_attendances.mapped('check_in')).date() - relativedelta(days=1)  # for timezone
        min_check_in = datetime.combine(start_check_in, time.min).replace(tzinfo=UTC)

        end_check_out = max(all_attendances.mapped('check_out')).date() + relativedelta(days=1)
        max_check_out = datetime.combine(end_check_out, time.max).replace(tzinfo=UTC)  # for timezone

        version_periods_by_employee = all_attendances.employee_id.sudo()._get_version_periods(start_check_in, end_check_out)
        version_periods_by_employee = {
            emp: [
                (
                    datetime.combine(p_start, time.min).replace(tzinfo=UTC),
                    datetime.combine(p_stop, time.max).replace(tzinfo=UTC),
                    v)
                for p_start, p_stop, v in periods
            ]
            for emp, periods in version_periods_by_employee.items()
        }
        attendances_by_employee = all_attendances.grouped('employee_id')
        attendances_by_ruleset = defaultdict(lambda: self.env['hr.attendance'])
        for employee, emp_attendance in attendances_by_employee.items():
            if employee not in version_periods_by_employee:
                continue
            for attendance in emp_attendance:
                attendance_intervals = Intervals([(
                    attendance.check_in.replace(tzinfo=UTC),
                    attendance.check_out.replace(tzinfo=UTC),
                    self.env['hr.version'])])
                inter = Intervals(version_periods_by_employee[employee]) & attendance_intervals
                if not inter:
                    continue
                version = inter._items[0][2]
                ruleset = version.ruleset_id
                if ruleset:
                    attendances_by_ruleset[ruleset] += attendance
        employees = all_attendances.employee_id
        schedules_intervals_by_employee = employees._get_schedules_by_employee_by_work_type(min_check_in, max_check_out, version_periods_by_employee)
        overtime_vals_list = []
        for ruleset, ruleset_attendances in attendances_by_ruleset.items():
            attendances_dates = list(chain(*ruleset_attendances._get_dates().values()))
            overtime_vals_list.extend([
                val
                for val in ruleset.rule_ids._generate_overtime_vals(min(attendances_dates), max(attendances_dates), ruleset_attendances, schedules_intervals_by_employee)
                if val['attendance_id'] in recomputed_attendance_ids
            ])
        self.env['hr.attendance.overtime.line'].create(overtime_vals_list)

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        res._update_overtime()
        return res
>>>>>>> 048383a3981948e47444d47925c349b37035b8a6

    def write(self, vals):
        """Write ``vals``, then flag the time rule outputs and validate within tolerance.

        Moving an attendance to another employee requires being that employee, an attendance
        administrator or the employee's attendance approver. When a field of
        ``_STALE_TRIGGER_FIELDS`` changes, the outputs that existed before the write (and that
        survive it) get ``source_stale = True``. A new ``check_out`` (without ``state``)
        re-applies the tolerance policy (:meth:`_update_tolerance_state`).

        :raise AccessError: if the user cannot assign the attendance to ``employee_id``
        """
        if vals.get('employee_id') and \
            vals['employee_id'] not in self.env.user.employee_ids.ids and \
            not self.env.user.has_group('hr_attendance.group_hr_attendance_manager') and \
            self.env['hr.employee'].sudo().browse(vals['employee_id']).attendance_manager_id.id != self.env.user.id:
            raise AccessError(_("Do not have access, user cannot edit the attendances that are not their own or if they are not the attendance manager of the employee."))
        # snapshot existing output ids before the pipeline runs so that newly
        # created outputs (fresh, accurate) are not incorrectly marked stale
        stale_targets = self.env['hr.attendance']
        if self._STALE_TRIGGER_FIELDS & vals.keys():
            stale_targets = self.sudo().mapped('overtime_attendance_ids').filtered('id')
        result = super().write(vals)
        if vals.get('check_out'):
            self.filtered(lambda x: x.out_mode == 'technical').out_mode = 'manual'
        if vals.get('check_in'):
            self.filtered(lambda x: x.in_mode == 'technical').in_mode = 'manual'
        if stale_targets:
            stale_targets.exists().with_context(skip_time_rules=True).write({'source_stale': True})
        if 'check_out' in vals and not self.env.context.get('skip_time_rules') and 'state' not in vals:
            self._update_tolerance_state()
        return result

    @api.ondelete(at_uninstall=False)
    def _mark_outputs_stale_on_delete(self):
        """Flag the time rule outputs of the deleted attendances with ``source_stale``."""
        outputs = self.sudo().mapped('overtime_attendance_ids').filtered('id')
        if outputs:
            outputs.with_context(skip_time_rules=True).write({'source_stale': True})

    def action_mark_reviewed(self):
        """Clear the ``source_stale`` flag, without re-running the time rules."""
        self.with_context(skip_time_rules=True).write({'source_stale': False})

    def copy(self, default=None):
        raise exceptions.UserError(_('You cannot duplicate an attendance.'))

    def action_in_attendance_maps(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': get_google_maps_url(self.in_latitude, self.in_longitude),
            'target': 'new'
        }

    def action_out_attendance_maps(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': get_google_maps_url(self.out_latitude, self.out_longitude),
            'target': 'new'
        }

    def get_kiosk_url(self):
        """Return the public kiosk URL of the current company (base URL + kiosk key).

        :rtype: str
        """
        return self.get_base_url() + "/hr_attendance/" + self.env.company.attendance_kiosk_key

    @api.model
    def has_demo_data(self):
        if not self.env.user.has_group("hr_attendance.group_hr_attendance_user"):
            return True
        # This record only exists if the scenario has been already launched
        demo_tag = self.env.ref('hr_attendance.resource_calendar_std_38h', raise_if_not_found=False)
        return bool(demo_tag) or bool(self.env['ir.module.module'].search_count([('demo', '=', True)]))

    def _load_demo_data(self):
        if self.has_demo_data():
            return
        env_sudo = self.sudo().with_context({}).env
        env_sudo['hr.employee']._load_scenario()
        # Load employees, schedules, departments and partners
        convert.convert_file(env_sudo, 'hr_attendance', 'data/scenarios/hr_attendance_scenario.xml', None, mode='init')

        employee_sj = self.env.ref('hr.employee_sj')
        employee_mw = self.env.ref('hr.employee_mw')
        employee_eg = self.env.ref('hr.employee_eg')

        # Retrieve employee from xml file
        # Calculate attendances records for the previous month and the current until today
        now = datetime.now()
        previous_month_datetime = (now - relativedelta(months=1))
        # Ensure employees have a valid contract start date (so attendances render in the Gantt view)
        employees = employee_sj | employee_mw | employee_eg
        employees.write({
            'contract_date_start': (now - relativedelta(months=2)).date(),
        })
        date_range = now.day + monthrange(previous_month_datetime.year, previous_month_datetime.month)[1]
        city_coordinates = (50.27, 5.31)
        city_coordinates_exception = (51.01, 2.82)
        city_dict = {
                    'latitude': city_coordinates_exception[0],
                    'longitude': city_coordinates_exception[1],
                    'city': 'Rellemstraat'
                }
        city_exception_dict = {
            'latitude': city_coordinates[0],
            'longitude': city_coordinates[1],
            'city': 'Waillet'
        }
        attendance_values = []
        for i in range(1, date_range):
            check_in_date = now.replace(hour=6, minute=0, second=randint(0, 59)) + timedelta(days=-i, minutes=randint(-2, 3))
            if check_in_date.weekday() not in range(0, 5):
                continue
            check_out_date = now.replace(hour=10, minute=0, second=randint(0, 59)) + timedelta(days=-i, minutes=randint(-2, -1))
            check_in_date_after_lunch = now.replace(hour=11, minute=0, second=randint(0, 59)) + timedelta(days=-i, minutes=randint(-2, -1))
            check_out_date_after_lunch = now.replace(hour=15, minute=0, second=randint(0, 59)) + timedelta(days=-i, minutes=randint(1, 3))

            # employee_eg doesn't work on friday
            eg_data = []
            if check_in_date.weekday() != 4:
                # employee_eg will compensate her work's hours between weeks.
                if check_in_date.isocalendar().week % 2:
                    employee_eg_hours = {
                        'check_in_date': check_in_date + timedelta(hours=1),
                        'check_out_date': check_out_date,
                        'check_in_date_after_lunch': check_in_date_after_lunch,
                        'check_out_date_after_lunch': check_out_date_after_lunch + timedelta(hours=-1),
                    }
                else:
                    employee_eg_hours = {
                        'check_in_date': check_in_date,
                        'check_out_date': check_out_date,
                        'check_in_date_after_lunch': check_in_date_after_lunch,
                        'check_out_date_after_lunch': check_out_date_after_lunch + timedelta(hours=1, minutes=30),
                    }
                eg_data = [{
                    'employee_id': employee_eg.id,
                    'check_in': employee_eg_hours['check_in_date'],
                    'check_out': employee_eg_hours['check_out_date'],
                    'in_mode': "kiosk",
                    'out_mode': "kiosk"
                }, {
                    'employee_id': employee_eg.id,
                    'check_in': employee_eg_hours['check_in_date_after_lunch'],
                    'check_out': employee_eg_hours['check_out_date_after_lunch'],
                    'in_mode': "kiosk",
                    'out_mode': "kiosk",
                }]

            # calculate GPS coordination for employee_mw (systray attendance)
            if randint(1, 10) == 1:
                city_data = city_exception_dict
            else:
                city_data = city_dict
            mw_data = [{
                'employee_id': employee_mw.id,
                'check_in': check_in_date,
                'check_out': check_out_date,
                'in_mode': "systray",
                'out_mode': "systray",
                'in_longitude': city_data['longitude'],
                'out_longitude': city_data['longitude'],
                'in_latitude': city_data['latitude'],
                'out_latitude': city_data['latitude'],
                'in_location': city_data['city'],
                'out_location': city_data['city'],
                'in_ip_address': "127.0.0.1",
                'out_ip_address': "127.0.0.1",
                'in_browser': 'chrome',
                'out_browser': 'chrome'
            }, {
                'employee_id': employee_mw.id,
                'check_in': check_in_date_after_lunch,
                'check_out': check_out_date_after_lunch,
                'in_mode': "systray",
                'out_mode': "systray",
                'in_longitude': city_data['longitude'],
                'out_longitude': city_data['longitude'],
                'in_latitude': city_data['latitude'],
                'out_latitude': city_data['latitude'],
                'in_location': city_data['city'],
                'out_location': city_data['city'],
                'in_ip_address': "127.0.0.1",
                'out_ip_address': "127.0.0.1",
                'in_browser': 'chrome',
                'out_browser': 'chrome'
            }]
            sj_data = [{
                'employee_id': employee_sj.id,
                'check_in': check_in_date + timedelta(minutes=randint(-10, -5)),
                'check_out': check_out_date,
                'in_mode': "manual",
                'out_mode': "manual"
            }, {
                'employee_id': employee_sj.id,
                'check_in': check_in_date_after_lunch,
                'check_out': check_out_date_after_lunch + timedelta(hours=1, minutes=randint(-20, 10)),
                'in_mode': "manual",
                'out_mode': "manual"
            }]
            attendance_values.extend(eg_data + mw_data + sj_data)
        self.env['hr.attendance'].create(attendance_values)
        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
        }

    def action_try_kiosk(self):
        if not self.env.user.has_group("hr_attendance.group_hr_attendance_user"):
            return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'message': _("You don't have the rights to execute that action."),
                        'type': 'info',
                    }
            }
        return {
            'type': 'ir.actions.act_url',
            'target': 'self',
            'url': self.env.company.attendance_kiosk_url + '?from_trial_mode=True'
        }

    def _cron_auto_check_out(self):
        """Cron: check out the forgotten open attendances, for the companies with
        ``auto_check_out``, in ``tolerance`` and in ``specific_time`` mode."""
        self._cron_auto_check_out_tolerance()
        self._cron_auto_check_out_specific_time()

    def _cron_auto_check_out_tolerance(self):
        """Check out the open attendances exceeding the expected hours of their day plus the
        company's ``auto_check_out_tolerance``.

        Applies to the companies in ``tolerance`` mode, to employees with a non flexible schedule.
        The expected hours are those of the schedule on the local day of the check-in
        (``hr.employee._get_expected_attendances``); the hours already worked that day are
        deducted. The check-out is set to the moment the limit was reached (at least one second
        after the check-in), with ``out_mode = 'auto_check_out'``, and a message is posted.
        """
        def check_in_tz(attendance):
            """Returns check-in time in calendar's timezone."""
            return attendance.check_in.astimezone(ZoneInfo(attendance.employee_id._get_tz(attendance.date)))

        to_verify = self.env['hr.attendance'].search(
            [('check_out', '=', False),
             ('employee_id.company_id.auto_check_out', '=', True),
             ('employee_id.company_id.auto_check_out_mode', '=', 'tolerance'),
             ('employee_id.resource_calendar_id.calendar_type', '!=', 'undefined')]
        )

        if not to_verify:
            return

        to_verify_min_date = min(to_verify.mapped('check_in')).replace(hour=0, minute=0, second=0)
        previous_attendances = self.env['hr.attendance'].search([
                    ('employee_id', 'in', to_verify.mapped('employee_id').ids),
                    ('check_in', '>', to_verify_min_date),
                    ('check_out', '!=', False)
        ])

        mapped_previous_duration = defaultdict(lambda: defaultdict(float))
        mapped_check_ins = defaultdict(list)
        for previous in previous_attendances:
            mapped_previous_duration[previous.employee_id][check_in_tz(previous).date()] += previous.worked_hours
            mapped_check_ins[previous.employee_id].append(previous.check_in)

        all_companies = to_verify.employee_id.company_id

        for company in all_companies:
            max_tol = company.auto_check_out_tolerance
            to_verify_company = to_verify.filtered(lambda a: a.employee_id.company_id.id == company.id)

            for att in to_verify_company:
                try:
                    with self.env.cr.savepoint():
                        employee_timezone = ZoneInfo(att.employee_id._get_tz(att.date))
                        check_in_datetime = check_in_tz(att)
                        now_datetime = fields.Datetime.now().astimezone(employee_timezone)
                        current_attendance_duration = (now_datetime - check_in_datetime).total_seconds() / 3600
                        previous_attendances_duration = mapped_previous_duration[att.employee_id][check_in_datetime.date()]

                        check_in_day_start = check_in_datetime.replace(hour=0, minute=0, second=0, microsecond=0)
                        expected_worked_hours = sum_intervals(
                            att.employee_id._get_expected_attendances(
                                check_in_day_start,
                                check_in_day_start + timedelta(days=1),
                            )
                        )

                        # Attendances where Last open attendance time + previously worked time on that day + tolerance greater than the attendances hours (including lunch) in his calendar
                        if (current_attendance_duration + previous_attendances_duration - max_tol) > expected_worked_hours:
                            day_end = check_in_datetime.replace(hour=23, minute=59, second=59).astimezone(UTC).replace(tzinfo=None)
                            # The employee may have a later attendance (e.g. encoded manually): never check out
                            # after it starts, otherwise both attendances would overlap.
                            next_check_in = min(
                                (check_in for check_in in mapped_check_ins[att.employee_id] if check_in > att.check_in),
                                default=None,
                            )
                            att.with_context(skip_time_rules=True).check_out = min(day_end, next_check_in) if next_check_in else day_end
                            excess_hours = att.worked_hours - (expected_worked_hours + max_tol - previous_attendances_duration)
                            check_out = max(att.check_out - relativedelta(hours=excess_hours), att.check_in + relativedelta(seconds=1))
                            if next_check_in:
                                check_out = min(check_out, next_check_in)
                            att.write({
                                "check_out": check_out,
                                "out_mode": "auto_check_out"
                            })
                            att.message_post(
                                body=self.env._('This attendance was automatically checked out because the employee exceeded the allowed time for their scheduled work hours.')
                            )
                except exceptions.UserError as e:
                    _logger.warning(
                        "Automatic check-out skipped for attendance %s of employee %s: %s",
                        att.id, att.employee_id.name, e,
                    )

    def _cron_absence_detection(self):
        """Cron: create a validated 1-second technical attendance for each employee without
        attendance yesterday.

        Only for the companies with ``absence_management``, and the employees with a schedule
        whose current version is in contract yesterday. The attendance starts at local midnight
        and has the company's attendance type, so that the daily undertime rules see the day and
        create output attendances for the missed hours. Technical attendances without any output
        are deleted afterwards.
        """
        yesterday = datetime.today().replace(hour=0, minute=0, second=0) - relativedelta(days=1)
        companies = self.env['res.company'].search([('absence_management', '=', True)])
        if not companies:
            return

        # An attendance is on the employee's yesterday when it starts on that day, or starts
        # before and ends after the start of that day, in the employee's timezone.
        attendances = self.env['hr.attendance'].search([
            ('employee_id.company_id', 'in', companies.ids),
            ('date', '<=', yesterday),
            '|', ('date', '=', yesterday), ('check_out', '>=', yesterday - relativedelta(days=1)),
        ])
        tz_by_employee = attendances.employee_id._get_tz_batch()
        day_start_by_tz = {
            tz: yesterday.replace(tzinfo=ZoneInfo(tz)).astimezone(UTC).replace(tzinfo=None)
            for tz in set(tz_by_employee.values())
        }
        checked_in_employees = attendances.filtered(
            lambda a: a.date == yesterday.date() or a.check_out > day_start_by_tz[tz_by_employee[a.employee_id.id]]
        ).employee_id

        technical_attendances_vals = []
        absent_employees = self.env['hr.employee'].search([
            ('id', 'not in', checked_in_employees.ids),
            ('company_id', 'in', companies.ids),
            ('resource_calendar_id', '!=', False),
            ('current_version_id.contract_date_start', '<=', yesterday.date()),
            '|',
                ('current_version_id.contract_date_end', '=', False),
                ('current_version_id.contract_date_end', '>=', yesterday.date()),
        ])

        for emp in absent_employees:
            local_day_start = yesterday.replace(tzinfo=ZoneInfo(emp._get_tz()))
            check_in_utc = local_day_start.astimezone(UTC)
            technical_attendances_vals.append({
                'check_in': check_in_utc.strftime('%Y-%m-%d %H:%M:%S'),
                'check_out': (check_in_utc + relativedelta(seconds=1)).strftime('%Y-%m-%d %H:%M:%S'),
                'work_entry_type_id': emp.company_id.attendance_work_entry_type_id.id,
                'in_mode': 'technical',
                'out_mode': 'technical',
                'employee_id': emp.id,
                'state': 'validated',
            })

        technical_attendances = self.env['hr.attendance'].create(technical_attendances_vals)
        to_unlink = technical_attendances.filtered(lambda a: not a.overtime_attendance_ids)
        body = _('This attendance was automatically created to cover an unjustified absence on that day.')
        for technical_attendance in technical_attendances:
            technical_attendance.message_post(body=body)

        to_unlink.unlink()

    def _cron_auto_check_out_specific_time(self):
        """Check out the open attendances once the company's ``auto_check_out_specific_time``
        is reached.

        Applies to the companies in ``specific_time`` mode. The check-out is the first
        occurrence of that hour (employee's timezone) after the check-in, as soon as it is past,
        with ``out_mode = 'auto_check_out'``; a message is posted.
        """
        current_utc_dt = fields.Datetime.now()
        utc_tz = ZoneInfo('UTC')
        all_open_attendances = self.search([
            ('check_out', '=', False),
            ('employee_id.company_id', 'any', [
                ('auto_check_out', '=', True),
                ('auto_check_out_mode', '=', 'specific_time'),
            ]),
        ])

        for company, company_attendances in all_open_attendances.grouped(lambda att: att.employee_id.company_id).items():
            cutoff_time = float_to_time(company.auto_check_out_specific_time)
            cutoff_hour, cutoff_minute = cutoff_time.hour, cutoff_time.minute
            for att in company_attendances:
                employee_tz = ZoneInfo(att.employee_id._get_tz())
                current_employee_dt = current_utc_dt.astimezone(employee_tz)
                check_in_employee_dt = att.check_in.astimezone(employee_tz)
                same_day_cutoff_dt = check_in_employee_dt.replace(
                    hour=cutoff_hour, minute=cutoff_minute, second=0, microsecond=0,
                )

                if check_in_employee_dt.time() < same_day_cutoff_dt.time():
                    next_cutoff = same_day_cutoff_dt
                else:
                    next_cutoff = same_day_cutoff_dt + relativedelta(days=1)

                if current_employee_dt < next_cutoff:
                    continue

                employee_checkout = next_cutoff.astimezone(utc_tz).replace(tzinfo=None)
                employee_checkout = max(employee_checkout, att.check_in + relativedelta(seconds=1))

                att.write({
                    'check_out': employee_checkout,
                    'out_mode': 'auto_check_out',
                })

                att.message_post(body=self.env._(
                    'This attendance was automatically checked out based on company specific time configuration.',
                ))

    def _get_localized_times(self):
        """Return ``check_in`` and ``check_out`` in the timezone of the employee's version.

        The attendance must be closed.

        :return: ``(check_in, check_out)``, naive local datetimes
        :rtype: tuple
        """
        self.ensure_one()
        tz = ZoneInfo(self.employee_id.sudo()._get_version(self.check_in.date()).tz)
        localized_start = self.check_in.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        localized_end = self.check_out.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        return localized_start, localized_end

    def _get_break_duration_within_period(self, start, stop):
        """Return the part of the break durations of ``self`` falling within a period.

        The break of each closed attendance is prorated to the share of the attendance that lies
        within ``[start, stop]``.

        :param datetime start: naive local datetime (employee's timezone)
        :param datetime stop: naive local datetime
        :return: hours
        :rtype: float
        """
        attendances = self.filtered(lambda attendance: attendance.check_out and attendance.break_duration)
        if not attendances:
            return 0.0

        attendance_intervals = Intervals([
            (*attendance._get_localized_times(), attendance)
            for attendance in attendances
        ], keep_distinct=True)
        period_interval = Intervals([(start, stop, self.env['resource.calendar'])])
        break_duration = 0.0
        for start, stop, attendance in attendance_intervals & period_interval:
            attendance_duration = time_to_float(attendance.check_out - attendance.check_in)
            break_duration += (
                time_to_float(stop - start) / attendance_duration
            ) * attendance.break_duration
        return break_duration

    def init(self):
        super().init()
        self.env.cr.execute("""
            CREATE INDEX IF NOT EXISTS hr_attendance_check_in_check_out_employee_id
            ON hr_attendance (check_in, check_out, employee_id);
        """)

    def _apply_record_output(self, rules, excess, deficit, active_iv=None):
        """Apply the time rule results through ``hr.time.rule._apply_attendance_output``."""
        rules._apply_attendance_output(excess, deficit, active_iv=active_iv)

    def _get_time_rule_deficit_occupied(self, employee_id, start_utc, period_end_utc):
        """Return the spans of the attendances of the employee overlapping the period, refused
        ones excepted, so that undertime outputs are placed outside of them.

        :rtype: Intervals
        """
        dummy = self.env['resource.calendar']
        existing = self.env['hr.attendance'].sudo().search([
            ('employee_id', '=', employee_id),
            ('check_in', '<', period_end_utc),
            ('check_out', '>', start_utc),
            ('state', '!=', 'refused'),
        ])
        return Intervals([(a.check_in, a.check_out, dummy) for a in existing], keep_distinct=True)

    def _get_time_rule_output_vals(self, rule, df, dt, pp):
        """Return the values of an output attendance, see
        ``hr.time.rule._get_output_attendance_vals``.

        :rtype: dict
        """
        return rule._get_output_attendance_vals(self.employee_id, df, dt, self, accumulated_pp=pp)

    def _get_time_rule_remainder_vals(self, df, dt):
        """Return the values of a remainder attendance: ``employee_id``, ``check_in``,
        ``check_out`` and ``source_attendance_id``.

        :rtype: dict
        """
        return {
            'employee_id': self.employee_id.id,
            'check_in': df,
            'check_out': dt,
            'source_attendance_id': self.id,
        }

    def _get_source_extra_fields_domain(self):
        """Only validated attendances are time rule sources.

        :rtype: list
        """
        return [('state', '=', 'validated')]

    def _get_time_rule_break_hours(self):
        """Return ``break_duration``, which the time rules do not count as worked time.

        :rtype: float
        """
        return self.break_duration or 0.0

    def _get_write_source_extra_source_fields(self):
        """Writing ``work_entry_type_id``, ``state`` or ``break_duration`` also runs the rules.

        :rtype: set[str]
        """
        return {'work_entry_type_id', 'state', 'break_duration'}

    def _update_tolerance_state(self):
        """Validate the closed draft attendances within the tolerance of their company.

        Only for the companies with ``attendance_validation = 'tolerance_validation'``, on the
        attendances not produced by a time rule: an attendance is validated when its duration
        (break included) differs from the expected hours of its local day by at most
        ``attendance_validation_tolerance``, or when no hours are expected that day. As for
        :meth:`action_validate`, writing the state runs the time rules on them.
        """
        to_validate = self.browse()
        candidates = self.filtered(lambda a: a.state == 'draft' and a.check_out and not a.time_rule_id)
        for att in candidates:
            company = att.employee_id.company_id or self.env.company
            if company.attendance_validation != 'tolerance_validation':
                continue
            tz = ZoneInfo(att.employee_id._get_tz())
            day = att.check_in.replace(tzinfo=UTC).astimezone(tz).date()
            expected = sum_intervals(att.employee_id._get_expected_attendances(
                datetime.combine(day, time.min, tz),
                datetime.combine(day, time.max, tz),
            ))
            worked = (att.check_out - att.check_in).total_seconds() / 3600
            if not expected or abs(worked - expected) <= company.attendance_validation_tolerance:
                to_validate |= att
        if to_validate:
            to_validate.with_context(tracking_disable=True).write({'state': 'validated'})

    @api.model_create_multi
    def create(self, vals_list):
        """Create attendances, with an initial ``state`` derived from the validation policy.

        Without ``state`` in the values, time rule outputs (``time_rule_id`` or
        ``source_attendance_id`` set) are ``validated``; other attendances are ``validated``
        if the employee's company has ``attendance_validation = 'no_validation'``, else
        ``draft``. :meth:`_update_tolerance_state` then applies the tolerance policy.
        """
        for vals in vals_list:
            if 'state' not in vals:
                if vals.get('time_rule_id') or vals.get('source_attendance_id'):
                    # system-generated outputs always auto-validate
                    vals['state'] = 'validated'
                else:
                    company = self.env.company
                    if vals.get('employee_id'):
                        company = self.env['hr.employee'].browse(vals['employee_id']).company_id or company
                    vals['state'] = 'validated' if company.attendance_validation == 'no_validation' else 'draft'
        res = super().create(vals_list)
        res._update_tolerance_state()
        return res

    def action_validate(self):
        """Validate the attendances, which runs the time rules on them."""
        self.write({'state': 'validated'})

    def action_refuse(self):
        """Refuse the attendances and the records the time rules created from them
        (``overtime_attendance_ids``), without running the time rules (``skip_time_rules``)."""
        (self | self.overtime_attendance_ids).with_context(skip_time_rules=True).write({'state': 'refused'})

    def action_reset_to_draft(self):
        """Set the attendances back to draft."""
        self.write({'state': 'draft'})

    def get_record_default_action(self, access_uid=None):
        """This method redirects to the suitable employee view in action menuitem according to the user access rights"""
        res = {}
        if self.env.user.has_group('hr.group_hr_user'):
            res.update({
                'name': self.env._('Employees'),
                'type': 'ir.actions.act_window',
                'res_model': 'hr.employee',
                'view_mode': 'kanban, form',
                'views': [[False, 'kanban'], [False, 'form']],
            })

        else:
            res.update({
                'name': self.env._('Employees'),
                'type': 'ir.actions.act_window',
                'res_model': 'hr.employee.public',
                'view_mode': 'kanban,form',
                'views': [[False, 'kanban'], [False, 'form']],
            })
        return res

    @api.model
    def get_unusual_days(self, date_from, date_to=None):
        """Return the unusual days of the employee of the context key ``employee_id``, or else
        of the current user's employee, see ``hr.employee._get_unusual_days``.

        :return: ``{'YYYY-MM-DD': bool}``
        :rtype: dict
        """
        employee_id = self.env.context.get('employee_id', False)
        employee = self.env['hr.employee'].browse(employee_id) if employee_id else self.env.user.employee_id
        return employee.sudo(False)._get_unusual_days(date_from, date_to)
