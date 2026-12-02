# Part of Odoo. See LICENSE file for full copyright and licensing details.
import datetime
import logging
from collections import defaultdict
from datetime import time
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from odoo.tools.intervals import Intervals
from odoo import SUPERUSER_ID, models, fields, api, exceptions
from odoo.tools import BinaryBytes
from odoo.tools.date_utils import sum_intervals

_logger = logging.getLogger(__name__)

# How long after a check-in/out made offline (systray or kiosk) it may still be recorded,
# see `_attendance_action_change_offline`
OFFLINE_CHECK_IN_OUT_MAX_DELAY = datetime.timedelta(hours=3)


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    attendance_manager_id = fields.Many2one(
        readonly=False,
        related='version_id.attendance_manager_id',
        inherited=True,
        ui_domain="[('share', '=', False), ('company_ids', 'in', company_id)]",
        groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer",
    )
    attendance_ids = fields.One2many(
        'hr.attendance', 'employee_id', groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer,hr.group_hr_user")
    last_attendance_id = fields.Many2one(
        'hr.attendance', compute='_compute_last_attendance_id', store=True, index='btree_not_null',
        groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer,hr.group_hr_user")
    last_check_in = fields.Datetime(
        related='last_attendance_id.check_in', store=True,
        groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer,hr.group_hr_user", tracking=False)
    last_check_out = fields.Datetime(
        related='last_attendance_id.check_out', store=True,
        groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer,hr.group_hr_user", tracking=False)
    attendance_state = fields.Selection(
        string="Attendance Status", compute='_compute_attendance_state',
        selection=[('checked_out', "Checked out"), ('checked_in', "Checked in")],
        groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer,hr.group_hr_user")
    hours_last_month = fields.Float(compute='_compute_hours_last_month')
    hours_last_month_overtime = fields.Float(compute='_compute_hours_last_month')
    hours_today = fields.Float(
        compute='_compute_hours_today',
        groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer,hr.group_hr_user")
    hours_previously_today = fields.Float(
        compute='_compute_hours_today',
        groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer,hr.group_hr_user")
    today_attendance_ids = fields.Many2many(
        'hr.attendance', compute='_compute_hours_today',
        groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer,hr.group_hr_user")
    last_attendance_worked_hours = fields.Float(
        compute='_compute_hours_today',
        groups="hr_attendance.group_hr_attendance_own,hr_attendance.group_hr_attendance_officer,hr.group_hr_user")
    hours_last_month_display = fields.Char(
        compute='_compute_hours_last_month',
        groups="hr.group_hr_user,hr_attendance.group_hr_attendance_officer")
    total_overtime = fields.Float(compute='_compute_total_overtime')
    display_attendances = fields.Boolean(compute="_compute_display_attendances")

    def _has_attendance_check_in_ability(self):
        """Return whether the employee may check in and out from the systray
        (company's ``attendance_from_systray``).

        :rtype: bool
        """
        self.ensure_one()
        return self.company_id.attendance_from_systray

    def get_attendance_data_by_employee(self, date_start, date_stop):
        """Return the hours of the attendances overlapping a period, per employee.

        Hours are the full ``worked_hours`` of the overlapping attendances (not clipped to the
        period).

        :param datetime date_start: naive UTC
        :param datetime date_stop: naive UTC
        :return: ``{employee_id: {'worked_hours': float, 'overtime_hours': float,
            'entries': [{'name': str, 'worked_hours': float}]}}``, one entry with the worked
            hours for the overview card
        :rtype: dict
        """
        attendance_data = {
            employee_id: {
                'worked_hours': 0,
                'overtime_hours': 0,
                'entries': [],
            }
            for employee_id in self.ids
        }
        all_attendances = self.env['hr.attendance']._read_group(
            domain=[
                ('employee_id', 'in', self.ids),
                ('check_in', '<', date_stop),
                ('check_out', '>', date_start),
            ],
            groupby=['employee_id'],
            aggregates=['worked_hours:sum', 'overtime_hours:sum'],
        )
        for employee, worked_hours, overtime_hours in all_attendances:
            attendance_data[employee.id]['worked_hours'] += worked_hours
            attendance_data[employee.id]['overtime_hours'] += overtime_hours
            attendance_data[employee.id]['entries'].append({
                'name': self.env._('Attendance'),
                'worked_hours': worked_hours,
            })

        return attendance_data

    def write(self, vals):
        """Write ``vals``; the previous ``attendance_manager_id`` lose the attendance officer
        group when they approve no other employee (the new ones get it from
        :meth:`_grant_approver_groups`)."""
        old_officers = self.env['res.users']
        if 'attendance_manager_id' in vals:
            old_officers = self.attendance_manager_id

        res = super().write(vals)
        old_officers.sudo()._clean_attendance_officers()

        return res

    def _get_user_m2o_to_empty_on_archived_employees(self):
        return super()._get_user_m2o_to_empty_on_archived_employees() + ['attendance_manager_id']

    def action_archive(self):
        """Archive the employees and check out their open attendances (now)."""
        res = super().action_archive()
        open_attendances = self.env['hr.attendance'].sudo().search([
            ('employee_id', 'in', self.ids),
            ('check_out', '=', False),
        ])
        if open_attendances:
            open_attendances.write({
                'check_out': fields.Datetime.now(),
            })
        return res

    def _get_approver_fields(self):
        return super()._get_approver_fields() | {'attendance_manager_id': 'hr_attendance.group_hr_attendance_officer'}

    @api.depends_context('uid')
    @api.depends('user_id', 'user_id.group_ids')
    def _compute_display_attendances(self):
        current_user = self.env.user
        if not current_user:
            self.display_attendances = False
            return

        is_attendance_officer = current_user.has_group('hr_attendance.group_hr_attendance_officer')
        has_attendance_user_group = current_user.has_group('hr_attendance.group_hr_attendance_user')  # manager implies user
        has_attendance_own_reader_group = current_user.has_group('hr_attendance.group_hr_attendance_own_reader')

        for employee in self:
            is_approver = is_attendance_officer and employee._is_acting_approver('attendance_manager_id')
            is_users_employee = has_attendance_own_reader_group and employee in current_user.employee_ids
            employee.display_attendances = has_attendance_user_group or is_approver or is_users_employee

    @api.depends('attendance_ids.overtime_hours', 'attendance_ids.state')
    def _compute_total_overtime(self):
        overtime_by_employee = dict(self.env['hr.attendance']._read_group(
            domain=[
                ('employee_id', 'in', self.ids),
                ('state', '=', 'validated'),
            ],
            groupby=['employee_id'],
            aggregates=['overtime_hours:sum'],
        ))
        for employee in self:
            employee.total_overtime = overtime_by_employee.get(employee, 0.0)

    @api.depends('attendance_ids', 'attendance_ids.check_in', 'attendance_ids.check_out', 'attendance_ids.worked_hours', 'attendance_ids.overtime_hours')
    def _compute_hours_last_month(self):
        """Compute the hours of the **current** month (despite the field names), in the
        employee's timezone.

        Only the closed attendances within the month count: ``hours_last_month`` sums their
        worked hours, ``hours_last_month_overtime`` their overtime hours.
        """
        now = fields.Datetime.now()
        now_utc = now.replace(tzinfo=datetime.UTC)
        for timezone, employees in self.grouped('tz').items():
            tz = ZoneInfo(timezone or 'UTC')
            now_tz = now_utc.astimezone(tz)
            start_tz = now_tz.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            start_naive = start_tz.astimezone(datetime.UTC).replace(tzinfo=None)
            end_tz = datetime.datetime.combine(now_tz + relativedelta(day=31), time.max, tzinfo=now_tz.tzinfo)
            end_naive = end_tz.astimezone(datetime.UTC).replace(tzinfo=None)

            for employee in employees:
                current_month_attendances = employee.attendance_ids.filtered(
                    lambda att: att.check_in >= start_naive and att.check_out and att.check_out <= end_naive
                )
                hours = sum(current_month_attendances.mapped('worked_hours'))
                overtime_hours = sum(current_month_attendances.mapped('overtime_hours'))
                employee.hours_last_month = round(hours, 2)
                employee.hours_last_month_display = self.env._("%(hours)g h in %(month)s") % {'hours': employee.hours_last_month, 'month': now_tz.strftime('%b')}
                employee.hours_last_month_overtime = round(overtime_hours, 2)

    @api.depends('attendance_ids', 'attendance_ids.check_in', 'attendance_ids.check_out', 'attendance_ids.break_duration')
    def _compute_hours_today(self):
        """Compute the hours worked today (employee's timezone) until now, breaks deducted.

        ``hours_today`` is the total, ``last_attendance_worked_hours`` the part of the last
        attendance, ``hours_previously_today`` the rest; ``today_attendance_ids`` are the
        attendances overlapping today.
        """
        now = fields.Datetime.now()
        now_utc = now.replace(tzinfo=datetime.UTC)
        for timezone, employees in self.grouped('tz').items():
            # start of day in the employee's timezone might be the previous day in utc
            tz = ZoneInfo(timezone or 'UTC')
            start_tz = now_utc.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
            start_naive = start_tz.astimezone(datetime.UTC).replace(tzinfo=None)
            end_naive = (start_tz + relativedelta(days=1)).astimezone(datetime.UTC).replace(tzinfo=None)
            start_local = start_tz.replace(tzinfo=None)
            now_local = now_utc.astimezone(tz).replace(tzinfo=None)
            today_interval = Intervals([(start_tz, now_utc, self.env['resource.calendar'])])

            attendances_by_employee = dict(self.env['hr.attendance']._read_group(
                [
                    ('employee_id', 'in', employees.ids),
                    ('check_in', '<', end_naive),
                    '|', ('check_out', '>=', start_naive), ('check_out', '=', False),
                ],
                ['employee_id'],
                ['id:recordset'],
            ))

            for employee in employees:
                attendances = attendances_by_employee.get(employee, self.env['hr.attendance'])
                employee.today_attendance_ids = attendances
                worked_hours = 0
                last_attendance_worked_hours = 0
                for attendance in attendances:
                    check_in = attendance.check_in.replace(tzinfo=datetime.UTC)
                    check_out = (attendance.check_out or now).replace(tzinfo=datetime.UTC)
                    attendance_interval = Intervals([(check_in, check_out, attendance)]) & today_interval
                    attendance_worked_hours = (
                        sum_intervals(attendance_interval)
                        - attendance._get_break_duration_within_period(start_local, now_local)
                    )
                    worked_hours += attendance_worked_hours
                    if attendance == employee.last_attendance_id:
                        last_attendance_worked_hours = attendance_worked_hours
                employee.last_attendance_worked_hours = last_attendance_worked_hours
                employee.hours_previously_today = worked_hours - last_attendance_worked_hours
                employee.hours_today = worked_hours

    @api.depends('attendance_ids')
    def _compute_last_attendance_id(self):
        current_datetime = fields.Datetime.now()
        for employee in self:
            employee.last_attendance_id = self.env['hr.attendance'].search([
                ('employee_id', 'in', employee.ids),
                ('check_in', '<=', current_datetime),
            ], order="check_in desc", limit=1)

    @api.depends('last_attendance_id.check_in', 'last_attendance_id.check_out', 'last_attendance_id')
    def _compute_attendance_state(self):
        for employee in self:
            att = employee.last_attendance_id.sudo()
            employee.attendance_state = att and not att.check_out and 'checked_in' or 'checked_out'

    def _notify_employee_presence_status(self):
        """Send the presence state of the employee on the bus (``hr.employee/presence``)."""
        self.ensure_one()
        payload = {
            "hr_presence_state": self.hr_presence_state,
            "hr_icon_display": self.hr_icon_display,
            "employee_id": self.id,
        }
        self._bus_send("hr.employee/presence", payload)

    def _get_attendance_tolerance_intervals(self, date_from, date_to):
        """Return the planned work of the employee between two datetimes, the reference of the
        check-in/out tolerance: the working schedule, unless it is flexible. Overridden to use
        the planning shifts of the employee.

        :param datetime.datetime date_from: timezone-aware start
        :param datetime.datetime date_to: timezone-aware end
        :return: the planned work as ``(start, stop)`` timezone-aware datetimes
        :rtype: list[tuple]
        """
        self.ensure_one()
        version = self.sudo()._get_version((date_from + (date_to - date_from) / 2).date())
        if not version or version._is_flexible():
            return []
        return [(start, stop) for start, stop, _attendance in self._get_expected_attendances(date_from, date_to)]

    def _get_attendance_tolerance_time(self, action_date, check):
        """Return the time to record for a check-in or a check-out of the employee.

        With the check-in/out tolerance of the company, a time close enough to the start (check-in)
        or the end (check-out) of the planned work is recorded at that planned time, see
        :meth:`_get_attendance_tolerance_intervals`. Otherwise the time is kept as it is.

        :param datetime.datetime action_date: naive UTC time of the check-in or the check-out
        :param str check: ``'in'`` or ``'out'``
        :return: naive UTC time to record
        :rtype: datetime.datetime
        """
        self.ensure_one()
        company = self.company_id
        if not company.attendance_tolerance:
            return action_date
        if check == 'in':
            before, after = company.attendance_tolerance_early_check_in, company.attendance_tolerance_late_check_in
        else:
            before, after = company.attendance_tolerance_early_check_out, company.attendance_tolerance_late_check_out
        if before <= 0 and after <= 0:
            return action_date
        moment = action_date.replace(tzinfo=datetime.UTC)
        intervals = self._get_attendance_tolerance_intervals(
            moment - datetime.timedelta(days=1), moment + datetime.timedelta(days=1))
        planned_times = [start if check == 'in' else stop for start, stop in intervals]
        candidates = [
            planned for planned in planned_times
            if planned - datetime.timedelta(minutes=max(before, 0)) <= moment <= planned + datetime.timedelta(minutes=max(after, 0))
        ]
        if not candidates:
            return action_date
        planned = min(candidates, key=lambda planned: abs(planned - moment))
        return planned.astimezone(datetime.UTC).replace(tzinfo=None)

    def _attendance_action_change_offline(self, action, action_date, mode):
        """Record a check-in or check-out made while the server was unreachable.

        The systray and the kiosk keep the check-ins/outs made offline in the browser and send
        them once the connection is back, with the time they were made and the action, chosen in
        the systray or deduced from the status of the employee on the kiosk: a call sent late,
        twice or out of order is resolved here, silently. The action is ignored
        when it was already done (the employee is already checked in/out), when it is not after
        the last attendance of the employee, or when it is older than
        ``OFFLINE_CHECK_IN_OUT_MAX_DELAY``. A time in the future (the clock of the device is
        ahead) is recorded as now. Neither a location nor a picture is recorded.

        :param str action: ``'check_in'`` or ``'check_out'``
        :param str action_date: when the action was made, a UTC datetime (``'%Y-%m-%d %H:%M:%S'``)
        :param str mode: the ``in_mode``/``out_mode`` of the attendance (``'systray'``, ``'kiosk'``)
        :return: whether the check-in/out was recorded
        :rtype: bool
        :raise ValidationError: if ``action`` is unknown
        """
        self.ensure_one()
        if action not in ('check_in', 'check_out'):
            raise exceptions.ValidationError(self.env._("Unknown attendance action: %s", action))
        now = fields.Datetime.now()
        action_date = min(fields.Datetime.to_datetime(action_date), now)
        if now - action_date > OFFLINE_CHECK_IN_OUT_MAX_DELAY:
            _logger.info("Offline %s of employee %s at %s ignored: too old", action, self.id, action_date)
            return False
        checking_in = action == 'check_in'
        if (self.attendance_state == 'checked_in') == checking_in:
            return False  # already done, e.g. the same call sent again
        last_attendance = self.last_attendance_id
        if last_attendance and action_date <= (last_attendance.check_out if checking_in else last_attendance.check_in):
            _logger.info("Offline %s of employee %s at %s ignored: before their last attendance", action, self.id, action_date)
            return False
        try:
            with self.env.cr.savepoint():
                self._attendance_action_change({'mode': mode}, action_date=action_date)
        except exceptions.UserError as error:  # a ValidationError too
            _logger.info("Offline %s of employee %s at %s ignored: %s", action, self.id, action_date, error)
            return False
        return True

    def _attendance_action_change(self, geo_information=None, check_in_image_data=None, action_date=None):
        """Check the employee in or out, now or at ``action_date``.

        If the employee is not checked in, create an attendance; otherwise set ``check_out`` on
        the open attendance, unless the company uses ``single_check_in`` and the employee's
        schedule is not flexible (then nothing is done). The presence state is sent on the bus.

        :param dict geo_information: values written with an ``in_`` (check-in) or ``out_``
            (check-out) prefix, e.g. ``{'mode': 'kiosk', 'latitude': ..., 'longitude': ...,
            'location': ..., 'ip_address': ..., 'browser': ...}``
        :param dict check_in_image_data: ``{'image': bytes, 'type': str}``, stored in
            ``in_image`` and posted on the attendance at check-in
        :param datetime action_date: when the employee checked in or out (UTC), now by default,
            e.g. the time of a check-in/out recorded offline, see
            :meth:`_attendance_action_change_offline`
        :return: ``False``, or a notification ``{'type': 'warning', 'message': str}`` when the
            company requires a check-in picture and none was given
        :raise UserError: if no open attendance is found to check out, or on a check-out from
            the systray (context ``is_from_systray_check_in_out``) with ``single_check_in``
        """
        self.ensure_one()
        action_date = action_date or fields.Datetime.now()
        notification = False

        if self.attendance_state != 'checked_in':
            vals = {
                'employee_id': self.id,
                'check_in': action_date,
            }
            check_in = self._get_attendance_tolerance_time(action_date, 'in')
            # An early arrival is only moved to the planned time at the check-out: the attendance is open until then
            if check_in < action_date:
                vals['check_in'] = check_in
            if geo_information:
                vals.update({'in_%s' % key: geo_information[key] for key in geo_information})

            attendance = self.env['hr.attendance'].create(vals)
            if check_in_image_data:
                attendance.in_image = BinaryBytes(check_in_image_data['image'])
                attachment = self.env['ir.attachment'].search([
                    ('res_model', '=', attendance._name),
                    ('res_id', '=', attendance.id),
                    ('res_field', '=', 'in_image'),
                ], limit=1)
                attachment.name = f"{self.display_name.replace(' ', '_')}_{str(attendance.check_in).replace(' ', '_')}_UTC"
                message_vals = {
                    'body': self.env._("Check-in image captured"),
                    'attachment_ids': [attachment.id],
                }
                if self.env.user._is_internal():
                    attendance.message_post(**message_vals)
                else:
                    attendance.with_user(SUPERUSER_ID).message_post(**message_vals)
            elif self.company_id.attendance_capture_check_in:
                notification = {
                    'type': 'warning',
                    'message': self.env._("Check-in is recorded, but picture could not be captured"),
                }
            self._notify_employee_presence_status()
            return notification

        attendance = self.env['hr.attendance'].search([('employee_id', '=', self.id), ('check_out', '=', False)], limit=1)
        if attendance:
            if not self.version_id._is_flexible() and self.company_id.single_check_in:
                if self.env.context.get('is_from_systray_check_in_out', False):  # throw user error if user tries to checkout from systray.
                    raise exceptions.UserError(self.env._("You've already checked in."))
                return notification  # no need to checkout the user if single checkin enabled.
            out_vals = {'check_out': action_date}
            check_in = attendance.check_in
            # An early arrival, recorded at the planned time once the attendance is closed
            planned_check_in = self._get_attendance_tolerance_time(check_in, 'in')
            if check_in < planned_check_in < action_date:
                out_vals['check_in'] = check_in = planned_check_in
            check_out = self._get_attendance_tolerance_time(action_date, 'out')
            if check_out != action_date and check_out > check_in:
                out_vals['check_out'] = check_out
            if geo_information:
                out_vals.update({'out_%s' % key: geo_information[key] for key in geo_information})
            attendance.write(out_vals)
            if geo_information:
                attendance._message_log(body=attendance._get_check_in_out_log('out'))
            self._notify_employee_presence_status()
        else:
            raise exceptions.UserError(self.env._(
                'Cannot perform check out on %(empl_name)s, could not find corresponding check in. '
                'Your attendances have probably been modified manually by human resources.',
                empl_name=self.sudo().name))
        return notification

    def action_open_last_month_attendances(self):
        self.ensure_one()
        now = fields.Datetime.now()
        tz = ZoneInfo(self.tz or 'UTC')
        now_tz = now.replace(tzinfo=datetime.UTC).astimezone(tz)
        month_start = now_tz.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(datetime.UTC).replace(tzinfo=None)
        month_end = (now_tz + relativedelta(months=1)).replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(datetime.UTC).replace(tzinfo=None)
        # Same rights as hr.attendance._compute_can_edit and the access rules: the own attendances can be created and
        # edited with the "Self Attendance Edit" right, but only deleted by their attendance manager or an officer
        user = self.env.user
        can_manage = user.has_group('hr_attendance.group_hr_attendance_user') \
            or (user.has_group('hr_attendance.group_hr_attendance_officer') and self._is_acting_approver('attendance_manager_id'))
        can_edit = can_manage or (user.has_group('hr_attendance.group_hr_attendance_own') and self.user_id == user)
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Attendances This Month"),
            "res_model": "hr.attendance",
            "views": [[False, "list"], [False, "kanban"], [False, "form"], [False, "calendar"]],
            "domain": [('employee_id', '=', self.id), ('check_in', '>=', month_start), ('check_in', '<', month_end)],
            "context": {
                "default_employee_id": self.id,
                "create": can_edit,
                "edit": can_edit,
                "delete": can_manage,
            },
        }

    @api.depends("user_id.im_status", "attendance_state")
    def _compute_presence_state(self):
        """Use the attendance state in the presence state, after the login.

        A checked in employee (or an employee without user) is ``present``, unless the
        employee has no user and is out of contract; a checked out employee within working hours
        and in contract is ``absent``.
        """
        super()._compute_presence_state()
        employees = self.filtered(lambda e: e.hr_presence_state != "present")
        employee_to_check_working = self.filtered(lambda e: e.sudo().attendance_state == "checked_out"
                                                            and e.hr_presence_state == "out_of_working_hour")
        working_now_list = employee_to_check_working._get_employee_working_now()
        for employee in employees:
            if employee.sudo().attendance_state == "checked_in":
                employee.hr_presence_state = "present"
            elif employee.sudo().attendance_state == "checked_out" and \
                 employee.hr_presence_state == "out_of_working_hour" and \
                 employee.id in working_now_list and \
                 employee.sudo().is_in_contract:
                employee.hr_presence_state = "absent"

    def _compute_presence_icon(self):
        """Show the presence icon of every employee when the company controls presence with
        attendances (``hr_presence_control_attendance``)."""
        res = super()._compute_presence_icon()
        # All employee must chek in or check out. Everybody must have an icon
        for employee in self:
            employee.show_hr_icon_display = employee.company_id.hr_presence_control_attendance or bool(employee.user_id)
        return res

    def open_barcode_scanner(self):
        return {
            "type": "ir.actions.client",
            "tag": "employee_barcode_scanner",
            "name": "Badge Scanner"
        }

    def _get_default_attendance_slot(self, day):
        """Return the default ``(check_in, check_out)`` of an attendance on ``day``, as naive UTC.

        This is the first slot planned that day in the employee's schedule, at its real hours (a
        night shift lasts until its end on the next day). Without a planned slot, the average
        hours per day are centered on noon; without them, the slot is empty and starts at 07:00.
        The day, noon and 07:00 are in the employee's timezone on that day.

        :param datetime.date day: the day, in the employee's timezone
        :rtype: tuple[datetime.datetime, datetime.datetime]
        """
        self.ensure_one()

        def to_utc(value):
            # a slot ending at midnight stops at 23:59:59.999999
            value = value.astimezone(datetime.UTC).replace(tzinfo=None)
            return value + datetime.timedelta(microseconds=1) if value.microsecond == 999999 else value

        version = self.sudo()._get_version(day)
        calendar = version.resource_calendar_id
        tz = ZoneInfo(version.tz or 'UTC')
        day_start = datetime.datetime.combine(day, time.min, tz)
        day_stop = datetime.datetime.combine(day + datetime.timedelta(days=1), time.min, tz)
        if calendar and not calendar._is_fully_flexible():
            # from the day before to the day after, to merge the night shifts split at midnight
            intervals = self._get_expected_attendances(
                date_from=datetime.datetime.combine(day - datetime.timedelta(days=1), time.min, tz),
                date_to=datetime.datetime.combine(day + datetime.timedelta(days=2), time.min, tz),
            )
            slots = []
            for start, stop, _attendance in intervals:
                if slots and start - slots[-1][1] <= datetime.timedelta(seconds=1):
                    slots[-1][1] = stop
                else:
                    slots.append([start, stop])
            for start, stop in slots:
                if day_start <= start < day_stop:
                    return to_utc(start), to_utc(stop)

        noon = datetime.datetime.combine(day, time(12), tz)
        half_day = datetime.timedelta(hours=calendar.hours_per_day / 2)
        if half_day:
            return to_utc(noon - half_day), to_utc(noon + half_day)
        start = datetime.datetime.combine(day, time(7), tz)
        return to_utc(start), to_utc(start)

    def _get_expected_attendances_by_day(self, days):
        """Return the shifts the employee is expected to work on each of the given days.

        A shift belongs to the day it starts on, in the employee's timezone, like an attendance. So a night shift from
        Monday 22:00 to Tuesday 06:00 belongs to Monday. A day off is in the result with no shift. A day with a flexible
        schedule is not in the result, because no hours are expected.

        :param days: dates
        :return: ``{day: [(start, stop, resource.calendar.attendance)]}``, the shifts sorted by start
        :rtype: dict
        """
        # one employee because hr.employee._get_expected_attendances is for one employee
        self.ensure_one()
        days_by_tz_and_contract = defaultdict(list)
        for day in days:
            if self._get_version(day)._is_flexible():
                continue
            in_contract = bool(self._get_versions_with_contract_overlap_with_period(day, day))
            days_by_tz_and_contract[self._get_tz(day), in_contract].append(day)

        expected_by_day = {}
        for (tz_name, in_contract), group_days in days_by_tz_and_contract.items():
            tz = ZoneInfo(tz_name)
            first_day, last_day = min(group_days), max(group_days)
            # When a period overlaps a contract, _get_expected_attendances gives no shift outside of the contract. So
            # the days out of contract with a contract between them are computed one by one. The others are computed
            # together, with a single call.
            has_contract_between = not in_contract and self._get_versions_with_contract_overlap_with_period(
                first_day, last_day,
            )
            periods = [(day, day) for day in group_days] if has_contract_between else [(first_day, last_day)]
            for period_start, period_end in periods:
                # until the end of the next day, where the night shifts of the last day end. Unless the next day is in
                # contract and the period is not: the period would overlap the contract and get no shift.
                # shortcut: a night shift on the day before a contract is cut at midnight, fix it if anyone needs it
                period_stop = period_end + datetime.timedelta(days=1)
                if not in_contract and self._get_versions_with_contract_overlap_with_period(period_stop, period_stop):
                    period_stop = period_end
                expected = self._get_expected_attendances(
                    datetime.datetime.combine(period_start, time.min, tz),
                    datetime.datetime.combine(period_stop, time.max, tz),
                )
                # The schedule ends a day at 23:59:59.999999. Move that end to midnight, so that Intervals joins it to
                # the next day's shift starting at midnight, i.e. the rest of the night shift.
                # shortcut: a round-the-clock schedule becomes one shift on its first day, split it if one is needed
                shifts = Intervals([
                    (start, stop + datetime.timedelta(microseconds=1) if stop.astimezone(tz).time() == time.max else stop,
                     calendar_attendance)
                    for start, stop, calendar_attendance in expected
                ])
                shifts_by_day = defaultdict(list)
                for shift in shifts:
                    shifts_by_day[shift[0].astimezone(tz).date()].append(shift)
                for day in group_days:
                    if period_start <= day <= period_end:
                        expected_by_day[day] = shifts_by_day[day]
        return expected_by_day

    def _filter_attendance_managed_by_current_user(self):
        """Return the employees whose attendances the current user manages. An attendance manager manages all of them.
        An attendance officer only manages the employees they are the attendance approver of.

        :rtype: hr.employee
        """
        user = self.env.user
        if user.has_group('hr_attendance.group_hr_attendance_user'):
            return self
        if user.has_group('hr_attendance.group_hr_attendance_officer'):
            return self.filtered(lambda employee: employee._is_acting_approver('attendance_manager_id'))
        return self.browse()
