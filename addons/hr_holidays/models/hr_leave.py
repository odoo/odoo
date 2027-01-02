import operator as py_operator

from collections import defaultdict

from datetime import date, datetime, timedelta, time, UTC
from zoneinfo import ZoneInfo

from dateutil import rrule
from dateutil.relativedelta import relativedelta
from math import ceil, floor
from markupsafe import Markup

from odoo import api, fields, models, SUPERUSER_ID
from odoo.addons.base.models.res_partner import _tz_get
from odoo.addons.resource.models.utils import HOURS_PER_DAY
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command, Date, Domain
from odoo.tools.date_utils import convert_timezone, float_to_time, sum_intervals, time_to_float
from odoo.tools.float_utils import float_round, float_compare, float_is_zero
from odoo.tools.intervals import Intervals
from odoo.tools.misc import clean_context, format_date, format_duration
from odoo.tools.translate import _


def get_employee_from_context(values, context, user_employee_id):
    employee_ids_list = [value[2] for value in values.get('employee_ids', []) if len(value) == 3 and value[0] == Command.SET]
    employee_ids = employee_ids_list[-1] if employee_ids_list else []
    employee_id_value = employee_ids[0] if employee_ids else False
    return employee_id_value or context.get('default_employee_id', context.get('employee_id', user_employee_id))


# the fields of the first part of a cut request that the request itself takes, see
# :meth:`HrLeave._split_leaves` and :meth:`HrLeave._split_across_versions_on_write`
SPLIT_PART_FIELDS = (
    'request_date_from', 'request_date_to', 'request_duration', 'request_hour_from',
    'request_hour_to', 'date_from', 'date_to',
)
POSITION_DEPENDS = ('date_from', 'date_to', 'tz', 'request_date_from', 'request_date_to', 'request_duration',
                    'work_entry_type_request_unit')

NO_ALLOCATION_ERROR = 'no_allocation'
NOT_ENOUGH_ALLOCATION_ERROR = 'not_enough_allocation'


class HrLeave(models.Model):
    """Time off request of an employee.

    The request goes through the states ``confirm``, ``validate1`` (first approval of the types
    validated twice), ``validate``, ``refuse`` and ``cancel``; the transitions the current user
    may perform are given by :meth:`_get_next_states_by_state` and checked by
    :meth:`_check_approval_update`. The description (``name``, stored in ``private_name``) is only
    readable by time off officers, the employee and their time off approver. Users who are not
    officers only access their own requests and the requests of the employees they approve, and
    a multi-company rule applies to everyone.
    """
    _name = 'hr.leave'
    _description = "Time Off"
    _order = "date_from desc"
    _inherit = ['mail.thread.main.attachment', 'mail.activity.mixin', 'hr.leave.display.name.mixin', 'hr.time.rule.source.mixin']
    _mail_post_access = 'read'

    _time_rule_source_field = 'source_leave_id'
    _time_rule_output_field = 'output_leave_ids'
    _time_rule_span_start_field = 'date_from'
    _time_rule_span_end_field = 'date_to'
    _time_rule_write_ctx = {
        'skip_time_rules': True,
        'leave_fast_create': True,
        'leave_skip_date_check': True,
        'leave_skip_state_check': True,
        'skip_check_validity': True,
        'tracking_disable': True,
        'mail_activity_automation_skip': True,
        'skip_leave_version_check': True,
        'skip_create_resource_leave': True,
        'leave_time_rule_trim': True,
    }

    @api.model
    def _get_default_work_entry_type_domain(self, defaults):
        """ The time types a new time off can be prefilled with, the first one by sequence being chosen.

        :param dict defaults: the default values of the new time off, its employee included
        :rtype: Domain
        """
        employee = self.env['hr.employee'].browse(defaults.get('employee_id'))
        country = employee.company_id.country_id or self.env.company.country_id
        return Domain([
            ('country_id', '=', country.id),
            ('time_off_selectable', '=', True),
            '|',
                ('requires_allocation', '=', False),
                ('has_valid_allocation', '=', True),
        ])

    @api.model
    def default_get(self, fields):
        defaults = super().default_get(fields)
        defaults = self._default_get_request_dates(defaults)
        if self.env.context.get('work_entry_type_display_name', True) and 'work_entry_type_id' in fields and not defaults.get('work_entry_type_id'):
            defaults['work_entry_type_id'] = False
            work_entry_types = self.env['hr.work.entry.type'].search(
                self._get_default_work_entry_type_domain(defaults), order='sequence')
            selected_work_entry_type = next(
                (
                    work_entry_type for work_entry_type in work_entry_types
                    if (defaults.get('work_entry_type_request_unit') == 'hour' and work_entry_type['request_unit'] == 'hour') or (defaults.get('work_entry_type_request_unit') != 'hour')
                ),
                work_entry_types[0] if work_entry_types else None,
            )
            if selected_work_entry_type:
                defaults['work_entry_type_id'] = selected_work_entry_type.id

        today = Date.context_today(self)
        if 'request_date_from' in fields and 'request_date_from' not in defaults:
            defaults['request_date_from'] = today
        if 'request_date_to' in fields and 'request_date_to' not in defaults:
            defaults['request_date_to'] = today

        return defaults

    def _default_get_request_dates(self, values):
        # The UI views initialize date_{from,to} due to how calendar views work.
        # However it is request_date_{from,to} that should be used instead.
        # Instead of overwriting all the javascript methods to use
        # request_date_{from,to} instead of date_{from,to}, we just convert
        # date_{from,to} to request_date_{from,to} here.

        # Request dates are determined during an onchange scenario.
        # To ensure that the values are correct in the client context (UI),
        # the timezone must be applied (because no processing is carried out
        # when these dates are received on the frontend).
        # Note:
        # Without the application of the timezone, days based on UTC datetimes
        # will be returned (and will therefore not be correct for the client).
        # a default on the computed pair is overwritten by its own compute: read it here too
        client_tz = self.env.tz
        for datetime_field, date_field in (('date_from', 'request_date_from'),
                                           ('date_to', 'request_date_to'),
                                           ('request_date_hour_from', 'request_date_from'),
                                           ('request_date_hour_to', 'request_date_to')):
            if values.get(datetime_field):
                if not values.get(date_field):
                    moment = fields.Datetime.to_datetime(values[datetime_field])
                    values[date_field] = moment.replace(tzinfo=UTC).astimezone(client_tz)
                del values[datetime_field]
        return values

    # description
    name = fields.Char('Description', compute='_compute_description', inverse='_inverse_description', search='_search_description', compute_sudo=False, copy=False)
    private_name = fields.Char('Time Off Description', groups='hr_holidays.group_hr_holidays_responsible')
    state = fields.Selection([
        ('confirm', 'To Approve'),
        ('refuse', 'Refused'),
        ('validate1', 'Second Approval'),
        ('validate', 'Approved'),
        ('cancel', 'Cancelled'),
        ], string='Status', store=True, tracking=True, copy=False, readonly=False, default='confirm')
    user_id = fields.Many2one('res.users', string='User', related='employee_id.user_id', related_sudo=True, compute_sudo=True, store=True, readonly=True, index=True)
    # leave type configuration
    work_entry_type_id = fields.Many2one(
        "hr.work.entry.type", string="Time Type",
        required=True, index=True,
        ui_domain="""[
            [('id', 'in', allowed_work_entry_type_ids)],
            ('time_off_selectable', '=', True),
            '|',
                ('requires_allocation', '=', False),
                ('has_valid_allocation', '=', True),
        ]""",
        context={'work_entry_type_sort_by_allocation': True},
        tracking=True)
    allowed_work_entry_type_ids = fields.Many2many(
        'hr.work.entry.type', compute='_compute_allowed_work_entry_type_ids')
    work_entry_type_requires_allocation = fields.Boolean(related="work_entry_type_id.requires_allocation")
    count_as = fields.Selection(related='work_entry_type_id.count_as')
    color = fields.Integer("Color", related='work_entry_type_id.color')
    validation_type = fields.Selection(string='Validation Type', related='work_entry_type_id.leave_validation_type', readonly=False)
    # HR data

    employee_id = fields.Many2one(
        'hr.employee', string='Employee', index=True, ondelete="restrict", required=True,
        tracking=True, domain=lambda self: self._get_employee_domain(), default=lambda self: self.env.user.employee_id)
    employee_company_id = fields.Many2one(related='employee_id.company_id', string="Employee Company", store=True)
    company_id = fields.Many2one('res.company', compute='_compute_company_id', store=True, index=True)
    active_employee = fields.Boolean(related='employee_id.active', string='Employee Active')
    tz_mismatch = fields.Boolean(compute='_compute_tz_mismatch')
    tz = fields.Selection(_tz_get, compute='_compute_tz')
    department_id = fields.Many2one(
        'hr.department', compute='_compute_department_id', store=True, string='Department',
        readonly=False)
    notes = fields.Text('Reasons', readonly=False)
    # duration
    resource_calendar_id = fields.Many2one('resource.calendar', compute='_compute_resource_calendar_id', store=True, readonly=False, copy=False)
    # allocated leave balance
    max_leaves = fields.Float(compute='_compute_leaves')
    virtual_remaining_leaves = fields.Float(compute='_compute_leaves', string='Available Time Off')
    # These dates are computed based on request_date_{to,from} and should
    # therefore never be set directly.
    date_from = fields.Datetime(
        'Start Date', compute='_compute_date_from_to', store=True, index=True, tracking=True)
    date_to = fields.Datetime(
        'End Date', compute='_compute_date_from_to', store=True, tracking=True)
    number_of_days = fields.Float(
        'Duration (Days)', compute='_compute_duration', store=True, tracking=True,
        help='Number of days of the time off request. Used in the calculation.')
    number_of_hours = fields.Float(
        'Duration (Hours)', compute='_compute_duration', store=True, tracking=True,
        inverse="_inverse_number_of_hours",
        help='Number of hours of the time off request. Used in the calculation.')
    last_several_days = fields.Boolean("All day", compute="_compute_last_several_days")
    duration_display = fields.Char('Requested', compute='_compute_duration_display')
    # details
    meeting_id = fields.Many2one('calendar.event', string='Meeting', copy=False)
    first_approver_id = fields.Many2one(
        'hr.employee', string='First Approval', readonly=True, copy=False,
        help='This area is automatically filled by the user who validate the time off')
    second_approver_id = fields.Many2one(
        'hr.employee', string='Second Approval', readonly=True, copy=False,
        help='This area is automatically filled by the user who validate the time off with second level (If time type need second validation)')

    can_approve = fields.Boolean(compute='_compute_can_approve', export_string_translation=False)
    can_validate = fields.Boolean(compute='_compute_can_validate', export_string_translation=False)
    can_refuse = fields.Boolean(compute='_compute_can_refuse', export_string_translation=False)
    can_cancel = fields.Boolean(compute='_compute_can_cancel', export_string_translation=False)
    can_back_to_approve = fields.Boolean(compute='_compute_can_back_to_approve', export_string_translation=False)
    can_reschedule = fields.Boolean(compute='_compute_can_reschedule', export_string_translation=False)

    attachment_ids = fields.One2many('ir.attachment', 'res_id', string="Attachments")
    # To display in form view
    supported_attachment_ids = fields.Many2many(
        'ir.attachment', string="Attach File", compute='_compute_supported_attachment_ids',
        inverse='_inverse_supported_attachment_ids')
    supported_attachment_ids_count = fields.Integer(compute='_compute_supported_attachment_ids')
    attachment_is_visible = fields.Boolean(compute='_compute_attachment_is_visible', compute_sudo=True)
    # UX fields
    work_entry_type_request_unit = fields.Selection(
        [('day', 'Full Day'), ('half_day', 'Half-Day'), ('hour', 'Custom Hours')],
        compute='_compute_work_entry_type_request_unit', search='_search_work_entry_type_request_unit')
    work_entry_type_support_document = fields.Boolean(related="work_entry_type_id.support_document")
    # Interface fields used when not using hour-based computation
    # These are the fields that should be used to manipulate the start- and
    # end-dates of the leave request. date_from and date_to are computed and
    # should therefore not be set directly.
    request_date_from = fields.Date('Request Start Date')
    request_date_to = fields.Date('Request End Date')
    # Interface fields used when using hour-based computation
    request_hour_from = fields.Float(string='Hour from')
    request_hour_to = fields.Float(string='Hour to')
    # one compute each, on purpose: see _compute_request_date_hour_from
    request_date_hour_from = fields.Datetime(compute='_compute_request_date_hour_from', readonly=False, search='_search_request_date_hour_from', inverse='_inverse_request_date_hour_from_to')
    request_date_hour_to = fields.Datetime(compute='_compute_request_date_hour_to', readonly=False, search='_search_request_date_hour_to', inverse='_inverse_request_date_hour_from_to')
    # view
    is_hatched = fields.Boolean('Hatched', compute='_compute_is_hatched')
    is_striked = fields.Boolean('Striked', compute='_compute_is_hatched')
    has_mandatory_day = fields.Boolean(compute='_compute_has_mandatory_day')
    work_entry_type_increases_duration = fields.Char(compute='_compute_work_entry_type_increases_duration')
    request_duration = fields.Selection(
        [
            ("full", "Full Day"),
            ("am", "Morning"),
            ("pm", "Afternoon"),
            ("specific", "Specific"),
        ],
        default="full",
        string="Duration",
    )
    allowed_request_durations = fields.Json(compute="_compute_allowed_request_durations")
    # warning message
    dashboard_warning_message = fields.Char(compute='_compute_dashboard_warning_message')
    allocation_display_warning = fields.Char(compute='_compute_allocation_warning')

    time_rule_id = fields.Many2one('hr.time.rule', string="Time Rule", copy=False, index=True)
    source_leave_id = fields.Many2one('hr.leave', string="Source Leave", copy=False, index=True)
    output_leave_ids = fields.One2many('hr.leave', 'source_leave_id')
    is_time_rule_trimmed = fields.Boolean(
        string='Trimmed by Time Rule', default=False, copy=False,
        help="Set when a time rule trims this leave's end to sub-day precision. "
             "Prevents _compute_date_from_to from snapping the end back to the schedule boundary.",
    )
    time_rule_time_range = fields.Char(
        compute='_compute_time_rule_time_range',
        help="HH:MM → HH:MM label shown on rule-split and trimmed leaves.",
    )

    @api.depends('request_hour_from', 'request_hour_to', 'is_time_rule_trimmed', 'source_leave_id')
    def _compute_time_rule_time_range(self):
        for leave in self:
            if leave.is_time_rule_trimmed or leave.source_leave_id:
                def fmt(h):
                    return float_to_time(h).strftime('%H:%M')
                leave.time_rule_time_range = '%s → %s' % (
                    fmt(leave.request_hour_from), fmt(leave.request_hour_to))
            else:
                leave.time_rule_time_range = False

    _date_check2 = models.Constraint(
        'CHECK ((date_from <= date_to))',
        'The start date must be before or equal to the end date.',
    )
    _date_check3 = models.Constraint(
        'CHECK ((request_date_from <= request_date_to))',
        'The request start date must be before or equal to the request end date.',
    )
    _duration_check = models.Constraint(
        'CHECK ( number_of_days >= 0 )',
        "If you want to change the number of days you should use the 'period' mode",
    )
    _date_to_date_from_index = models.Index("(date_to, date_from)")

    @api.depends('company_id')
    def _compute_allowed_work_entry_type_ids(self):
        selectable_domain = (
            Domain.TRUE
            if self.env.user.has_group('hr_holidays.group_hr_holidays_manager')
            else Domain('time_off_selectable', '=', True)
        )
        work_entry_types_by_country = dict(self.env['hr.work.entry.type']._read_group(
            domain=Domain.AND([selectable_domain, [('country_id', 'in', self.company_id.country_id.ids + [False])]]),
            groupby=['country_id'],
            aggregates=['id:recordset'],
        ))
        for leave in self:
            leave.allowed_work_entry_type_ids = work_entry_types_by_country.get(leave.company_id.country_id, self.env['hr.work.entry.type'])

    @api.onchange('request_hour_from', 'request_hour_to')
    def _onchange_hours(self):
        # avoid negative or after midnight
        self.request_hour_from = min(max(self.request_hour_from, 0.0), 23.99)
        self.request_hour_to = min(max(self.request_hour_to, 0.0), 24)

    def action_open_employee_calendar(self):
        self.ensure_one()
        return {
            'name': self.env._('Time Off Calendar'),
            'type': 'ir.actions.act_window',
            'res_model': 'hr.leave',
            'views': [[self.env.ref('hr_holidays.hr_leave_employee_view_dashboard').id, 'calendar']],
            'domain': [('employee_id', '=', self.employee_id.id)],
            'context': {
                'default_employee_id': self.employee_id.id,
            },
        }

    @api.depends(
        'number_of_days', 'number_of_hours',
        'work_entry_type_id', 'employee_id', 'request_date_from', 'request_date_to',
        'work_entry_type_id.unit_of_measure'
    )
    @api.depends_context('default_is_multi_employee')
    def _compute_allocation_warning(self):
        self.allocation_display_warning = False
        today = fields.Date.context_today(self)
        for leave in self:
            is_multi_employee = self.env.context.get('default_is_multi_employee', False)

            if not leave.employee_id or is_multi_employee or not leave.work_entry_type_requires_allocation or not leave.work_entry_type_id.time_off_selectable:
                continue

            # A saved request is already deducted from the balance, don't count it twice
            remaining, _allocated = leave.with_context(ignored_leave_ids=leave._origin.ids)._get_allocation_balance(
                leave.request_date_from or today)[leave]
            is_hour = leave.work_entry_type_id.unit_of_measure == 'hour'
            request_amount = leave.number_of_hours if is_hour else leave.number_of_days
            max_excess = leave.work_entry_type_id.max_allowed_negative if leave.work_entry_type_id.allows_negative else 0

            if request_amount > (remaining + max_excess):
                if is_hour:
                    leave.allocation_display_warning = self.env._(
                        "Only %(remaining)s hour(s) available", remaining=float_round(remaining, precision_digits=2))
                else:
                    leave.allocation_display_warning = self.env._(
                        "Only %(remaining)s day(s) available", remaining=float_round(remaining, precision_digits=2))

    @api.depends('work_entry_type_id.request_unit', 'employee_id', 'resource_calendar_id.calendar_type', 'request_duration')
    def _compute_work_entry_type_request_unit(self):
        for leave in self:
            leave.work_entry_type_request_unit = self._get_request_unit(
                leave.work_entry_type_id,
                leave.resource_calendar_id if leave.employee_id else self.env['resource.calendar'],
                leave.request_duration)

    def _search_work_entry_type_request_unit(self, operator, value):
        if operator not in ('in', 'not in'):
            return NotImplemented
        flexible = Domain('employee_id', '!=', False) & Domain('work_entry_type_id', '!=', False) \
            & Domain('resource_calendar_id.calendar_type', '=', 'undefined') & Domain('request_duration', '=', 'specific')
        domain = (flexible if 'hour' in value else Domain.FALSE) \
            | (~flexible & Domain('work_entry_type_id.request_unit', 'in', value))
        return ~domain if operator == 'not in' else domain

    @api.model
    def _get_request_unit(self, work_entry_type, calendar, request_duration):
        """Return the unit a request of work_entry_type is made in on calendar.

        If the schedule is undefined, the user will be prompted to enter the number
        of hours, applied to selected working days of the employee; else the type's
        request_unit.

        :param hr.work.entry.type work_entry_type: type of the request
        :param resource.calendar calendar: schedule of the employee (empty without employee)
        :param str request_duration: request_duration of the request
        :rtype: str
        """
        if work_entry_type and calendar.calendar_type == 'undefined' and request_duration == 'specific':
            return 'hour'
        return work_entry_type.request_unit

    @api.depends("work_entry_type_request_unit", "last_several_days")
    def _compute_allowed_request_durations(self):
        for leave in self:
            leave.allowed_request_durations = leave._get_allowed_request_durations()

    def _get_allowed_request_durations(self):
        """Return the values of ``request_duration`` the request can use.

        ``['full']`` for requests over several days and types requested by day,
        ``['full', 'am', 'pm']`` for half days, plus ``'specific'`` for types requested in hours.

        :rtype: list[str]
        """
        self.ensure_one()
        if self.last_several_days:
            return ["full"]
        return self.work_entry_type_id._get_allowed_request_durations(self.work_entry_type_request_unit)

    @api.onchange("employee_id", "work_entry_type_id", "work_entry_type_request_unit", "last_several_days")
    def _onchange_request_duration_unit(self):
        for leave in self:
            leave._ensure_request_duration()

    @api.onchange("request_duration", "work_entry_type_id")
    def _onchange_request_duration(self):
        for leave in self:
            leave._apply_request_duration()

    def _ensure_request_duration(self):
        allowed = self._get_allowed_request_durations()
        if not allowed:
            self.request_duration = False
            return
        previous_duration = self.request_duration
        calendar = self.resource_calendar_id if self.employee_id else self.env['resource.calendar']
        # an undefined schedule plans no day: a day of any type is requested in its hours, the average day by default
        work_entry_type = self.work_entry_type_id
        in_hours = self._get_request_unit(work_entry_type, calendar, "specific") != work_entry_type.request_unit
        if self.last_several_days:
            self.request_duration = "full"
        elif in_hours:
            self.request_duration = "specific"
        elif self.work_entry_type_request_unit == "day":
            self.request_duration = "full"
        elif self.work_entry_type_request_unit == "hour":
            # left specific without hours by a day type on an undefined schedule: back to the whole day
            if self.request_duration == "specific" and not (self.request_hour_from or self.request_hour_to):
                self.request_duration = "full"
            elif not self.request_duration or self.request_duration not in allowed:
                self.request_duration = "specific"
        elif not self.request_duration or self.request_duration not in allowed:
            self.request_duration = "full"
        if previous_duration != self.request_duration:
            self._apply_request_duration()

    def _apply_request_duration(self):
        for leave in self:
            if leave.request_duration:
                leave.update(self._get_request_duration_values(
                    leave.work_entry_type_id, leave.request_duration, leave.employee_id, leave.request_date_from,
                    leave.request_date_to, leave.request_hour_from, leave.request_hour_to))

    @api.model
    def _get_request_duration_values(self, work_entry_type, request_duration, employee, request_date_from,
                                     request_date_to, request_hour_from=0.0, request_hour_to=0.0):
        """Return the hours ``request_duration`` stands for on a request of ``work_entry_type``."""
        if work_entry_type.request_unit == "hour" and request_duration in ("full", "am", "pm") \
                and employee and request_date_from and request_date_to:
            explicit_hours = (request_hour_from, request_hour_to)
            if request_duration == "full":
                hour_from, hour_to = self._get_request_hours(
                    work_entry_type, employee, request_date_from, request_date_to, None, False, *explicit_hours)
            else:
                day_period = "morning" if request_duration == "am" else "afternoon"
                hour_from, _ = self._get_request_hours(
                    work_entry_type, employee, request_date_from, request_date_from, day_period, False, *explicit_hours)
                _, hour_to = self._get_request_hours(
                    work_entry_type, employee, request_date_to, request_date_to, day_period, False, *explicit_hours)
            return {"request_hour_from": hour_from, "request_hour_to": hour_to}
        return {}

    @api.depends(*POSITION_DEPENDS)
    @api.depends_context('uid', 'tz')
    def _compute_request_date_hour_from(self):
        """ Wall clock of the request, restamped in the reader's timezone: 8:00 in Tokyo
        looks like 8:00 in Brussels. """
        reader_tz = self._reader_tz()
        for leave in self:
            leave.request_date_hour_from = leave._get_request_date_hours(reader_tz)[0]

    @api.depends(*POSITION_DEPENDS)
    @api.depends_context('uid', 'tz')
    def _compute_request_date_hour_to(self):
        """ The end of the request, see _compute_request_date_hour_from. """
        reader_tz = self._reader_tz()
        for leave in self:
            leave.request_date_hour_to = leave._get_request_date_hours(reader_tz)[1]

    def _reader_tz(self):
        """Return the timezone the request is read in, the one the web client draws it on.

        :rtype: zoneinfo.ZoneInfo
        """
        return self.env.tz

    def _get_request_date_hours(self, reader_tz):
        """Return the bounds a calendar view draws the request on.

        Requests in hours return their ``date_from``/``date_to`` with the wall clock of the
        request's timezone restamped in ``reader_tz`` (8:00 in Tokyo is drawn at 8:00 in
        Brussels). Days and half days return midnight or noon of their first and last days in
        ``reader_tz``, so that moving them by half a day is moving them by one period.

        :param zoneinfo.ZoneInfo reader_tz: timezone of the reader, see :meth:`_reader_tz`
        :return: ``(start, stop)`` naive UTC datetimes, ``(False, False)`` without request dates
        :rtype: tuple
        """
        self.ensure_one()
        if self.work_entry_type_request_unit == 'hour':
            return self._get_wall_clock_dates(reader_tz)
        if not (self.request_date_from and self.request_date_to):
            return (False, False)
        is_half_day = self.work_entry_type_request_unit == 'half_day'
        start = datetime.combine(self.request_date_from, time.min) + timedelta(
            hours=12 if is_half_day and self.request_duration == 'pm' else 0)
        stop = datetime.combine(self.request_date_to, time.min) + timedelta(
            hours=12 if is_half_day and self.request_duration == 'am' else 24)
        # same as stamping and converting, 20x cheaper -- runs for every request read
        return start - reader_tz.utcoffset(start), stop - reader_tz.utcoffset(stop)

    def _get_wall_clock_dates(self, reader_tz):
        """Return ``date_from`` and ``date_to`` with the wall clock of the request's timezone restamped in ``reader_tz``."""
        self.ensure_one()
        leave_tz = ZoneInfo(self.tz or 'UTC')
        return tuple(
            value and convert_timezone(value, leave_tz, reader_tz).replace(microsecond=0)
            for value in (self.date_from, self.date_to)
        )

    def _get_generated_leave_domain(self):
        """Return the domain of the leaves generated by time rules (outputs and remainders).

        :rtype: odoo.fields.Domain
        """
        return Domain('source_leave_id', '!=', False) | Domain('time_rule_id', '!=', False)

    @api.depends('employee_id', 'state', 'work_entry_type_id', 'request_date_from', 'request_date_to',
            'request_hour_from', 'request_hour_to', 'request_duration')
    def _compute_dashboard_warning_message(self):
        not_generated = ~self._get_generated_leave_domain()
        check_warning_leaves = self.filtered_domain(
            Domain('state', 'not in', ('refuse', 'cancel'))
            & Domain('work_entry_type_id.allow_request_on_top', '=', False)
            & not_generated
        )
        (self - check_warning_leaves).dashboard_warning_message = False
        if not check_warning_leaves:
            return
        all_leaves = self.search(
            Domain('date_from', '<', max(check_warning_leaves.mapped('date_to')))
            & Domain('date_to', '>', min(check_warning_leaves.mapped('date_from')))
            & Domain('employee_id', 'in', check_warning_leaves.employee_id.ids)
            & Domain('work_entry_type_id.allow_request_on_top', '=', False)
            & Domain('state', 'not in', ['cancel', 'refuse'])
        )
        for holiday in check_warning_leaves:
            conflicting_holidays = all_leaves.filtered_domain([
                ('employee_id', 'in', holiday.employee_id.ids),
                ('count_as', '=', holiday.count_as),
                ('date_from', '<', holiday.date_to),
                ('date_to', '>', holiday.date_from),
                ('id', 'not in', holiday.ids),
            ])
            if not conflicting_holidays:
                holiday.dashboard_warning_message = False
                continue

            conflicting_holidays_list = []
            # Do not display the name of the employee if the conflicting holidays have an employee_id.user_id equivalent to the user id
            holidays_only_have_uid = bool(holiday.employee_id)
            holiday_states = dict(conflicting_holidays.fields_get(allfields=['state'])['state']['selection'])
            for conflicting_holiday in conflicting_holidays:
                conflicting_holiday_data = {
                    'employee_name': conflicting_holiday.employee_id.name,
                    'date_from': format_date(self.env, min(conflicting_holiday.mapped('date_from'))),
                    'date_to': format_date(self.env, min(conflicting_holiday.mapped('date_to'))),
                    'state': holiday_states[conflicting_holiday.state]
                }
                if conflicting_holiday.employee_id.user_id.id != self.env.uid:
                    holidays_only_have_uid = False
                if conflicting_holiday_data not in conflicting_holidays_list:
                    conflicting_holidays_list.append(conflicting_holiday_data)

            msg = ""
            if holidays_only_have_uid:
                msg = self.env._('You\'ve already booked time off which overlaps with this period:')
            else:
                msg = self.env._('An employee already booked time off which overlaps with this period:')

            holiday.dashboard_warning_message = msg + "".join(
                ('\n' + (self.env._('%(employee_name)s from %(date_from)s to %(date_to)s - %(state)s') % {
                    'employee_name': conflicting_holiday_data['employee_name'] if not holidays_only_have_uid else "",
                    'date_from': conflicting_holiday_data['date_from'],
                    'date_to': conflicting_holiday_data['date_to'],
                    'state': conflicting_holiday_data['state']
                }).lstrip()) for conflicting_holiday_data in conflicting_holidays_list
            )

    @api.depends_context('uid')
    def _compute_description(self):
        self.check_access('read')

        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user')

        for leave in self:
            if is_officer or leave.user_id == self.env.user or leave.employee_id._is_acting_approver('leave_manager_id'):
                leave.name = leave.sudo().private_name
            else:
                leave.name = '*****'

    def _inverse_description(self):
        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user')

        for leave in self:
            if is_officer or leave.user_id == self.env.user or leave.employee_id._is_acting_approver('leave_manager_id'):
                leave.sudo().private_name = leave.name

    def _search_description(self, operator, value):
        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user')
        domain = Domain('private_name', operator, value)

        if not is_officer:
            domain &= Domain('user_id', '=', self.env.user.id)
        query = self.sudo()._search(domain)
        return Domain('id', 'in', query)

    def _search_request_date_hour_from(self, operator, value):
        return self._get_search_request_date_hour_from_to_domain('request_date_from', 'request_hour_from', operator, value)

    def _search_request_date_hour_to(self, operator, value):
        return self._get_search_request_date_hour_from_to_domain('request_date_to', 'request_hour_to', operator, value)

    def _get_search_request_date_hour_from_to_domain(self, date_field, hour_field, operator, value):
        """Search ``request_date_hour_from``/``request_date_hour_to`` on the stored request fields.

        Mirrors :meth:`_get_request_date_hours`: the day is compared on ``date_field``, the hour
        on ``hour_field`` for requests in hours, on the period for half days.

        :param str date_field: ``'request_date_from'`` or ``'request_date_to'``
        :param str hour_field: ``'request_hour_from'`` or ``'request_hour_to'``
        :rtype: odoo.fields.Domain
        """
        if not isinstance(value, datetime):
            # a bare False asks about the day, not the moment
            return Domain(date_field, operator, value)
        localized_value = value.replace(tzinfo=UTC).astimezone(self._reader_tz())
        day, hour = localized_value.date(), time_to_float(localized_value.time())
        # '=' and '!=' both ask about the moment itself; the negation comes after
        hour_operator = '=' if operator in ('=', '!=') else operator
        stands = {'=': py_operator.eq, '<': py_operator.lt, '<=': py_operator.le,
                  '>': py_operator.gt, '>=': py_operator.ge}[hour_operator]
        # mirrors _get_request_date_hours
        starts = date_field == 'request_date_from'
        half_day_hours = {'am': 0.0, 'pm': 12.0} if starts else {'am': 12.0, 'pm': 24.0}
        # a half day starts on the afternoon or ends on the morning, a whole day does neither
        half_day_duration = 'pm' if starts else 'am'
        # a whole day starts where its morning does and ends where its afternoon does
        whole_day = half_day_hours['am' if starts else 'pm']
        spans_the_day = Domain.TRUE if stands(whole_day, hour) else Domain.FALSE
        # hours left unset: the request stands where its schedule does, the whole day
        no_hours = Domain('request_hour_from', '=', 0) & Domain('request_hour_to', '=', 0)
        on_hour = Domain.OR([
            Domain('work_entry_type_request_unit', '=', 'hour') & Domain.OR([
                ~no_hours & Domain(hour_field, hour_operator, hour),
                no_hours & spans_the_day,
            ]),
            Domain('work_entry_type_request_unit', '=', 'half_day') & Domain.OR([
                Domain('request_duration', '=' if period == half_day_duration else '!=', half_day_duration)
                for period, stands_on in half_day_hours.items()
                if stands(stands_on, hour)
            ]),
            Domain('work_entry_type_request_unit', 'not in', ('hour', 'half_day')) & spans_the_day,
        ])
        if operator in ('=', '!='):
            same_moment = Domain(date_field, '=', day) & on_hour
            return same_moment if operator == '=' else ~same_moment
        # on the day it names the hour decides, so the day is compared strictly
        beyond_the_day = {'>=': '>', '<=': '<'}.get(operator, operator)
        return Domain(date_field, beyond_the_day, day) | (Domain(date_field, '=', day) & on_hour)

    @api.depends('employee_id', 'request_date_from', 'request_date_to')
    def _compute_resource_calendar_id(self):
        leaves_without_emp_or_date, valid_leaves = self.partitioned(
            lambda leave: not (leave.employee_id and leave.request_date_from and leave.request_date_to)
        )
        leaves_without_emp_or_date.resource_calendar_id = self.env.company.resource_calendar_id
        if not valid_leaves:
            return
        employees_by_dates = defaultdict(lambda: self.env['hr.employee'])
        contracts_by_employee = dict(
            self.env['hr.version']._read_group(
                domain=[('employee_id', 'in', self.employee_id.ids)],
                groupby=['employee_id'],
                aggregates=['id:recordset']
            )
        )
        for leave in valid_leaves:
            employees_by_dates[leave.request_date_from] += leave.employee_id
        calendar_by_dates = {date_from: employees._get_calendars(date_from) for date_from, employees in employees_by_dates.items()}
        for leave in valid_leaves:
            calendar = calendar_by_dates.get(leave.request_date_from, {}).get(leave.employee_id.id) \
                        or self.env.company.resource_calendar_id
            # We use the request dates to find the contracts, because date_from
            # and date_to are not set yet at this point. Since these dates are
            # used to get the contracts for which these leaves apply and
            # contract start- and end-dates are just dates (and not datetimes)
            # these dates are comparable.
            contracts = contracts_by_employee.get(leave.employee_id, self.env['hr.version']).filtered(
                lambda c: c.date_start <= leave.request_date_to and
                          (not c.date_end or c.date_end >= leave.request_date_from))
            if contracts:
                # If there are more than one contract they should all have the
                # same calendar, otherwise a constraint is violated.
                calendar = contracts[:1].resource_calendar_id
            leave.resource_calendar_id = calendar

    def _get_overlapping_versions(self):
        """Return the versions of the employee in effect during the request dates.

        The versions are taken on their effective dates (``date_start`` to ``date_end``), in
        contract or not: the schedule of a day is the one of the version in effect that day.
        Their dates are not readable by every user, see :meth:`_get_version_bounds`.

        :return: the versions, sorted by start date
        :rtype: hr.version
        """
        self.ensure_one()
        if not (self.employee_id and self.request_date_from and self.request_date_to):
            return self.env['hr.version']
        # sudo: ordinary employees cannot read the dates of the versions; only the ids leave it
        version_ids = self.env['hr.version'].sudo()._search(
            [
                ('employee_id', '=', self.employee_id.id),
                ('active', '=', True),
                ('date_start', '<=', self.request_date_to),
                '|', ('date_end', '=', False), ('date_end', '>=', self.request_date_from),
            ],
            order='date_start',
        )
        return self.env['hr.version'].browse(version_ids)

    @api.model
    def _get_version_bounds(self, versions):
        """Return the first and last day of versions, whoever reads them.

        :param versions: ``hr.version`` records
        :return: ``{version id: (date_start, date_end)}``, ``date_end`` is ``False`` when open
        :rtype: dict
        """
        # sudo: ordinary employees cannot read the dates of the versions, only dates leave it
        return {version.id: (version.date_start, version.date_end) for version in versions.sudo()}

    @api.constrains('date_from', 'date_to')
    def _check_contracts(self):
        """Forbid a time off over several versions with different working schedules.

        A request over such versions is cut in one time off per version when it is created or
        moved (:meth:`_get_version_parts_vals`), and a time off is cut when the versions change
        after its creation (``hr.version``). This is the safety net of the other ways to reach
        such a time off. Skipped with the context key ``skip_leave_version_check`` and for time
        rule outputs.
        """
        if self.env.context.get('skip_leave_version_check'):
            return
        for holiday in self.filtered(lambda h: h.employee_id and not h.time_rule_id):
            versions = holiday._get_overlapping_versions()
            if len(versions.resource_calendar_id) > 1:
                raise ValidationError(
                    self.env._("""A leave cannot be set across multiple versions with different working schedules.

    Please create one time off for each version period.

    Time off:
    %(time_off)s

    Versions:
    %(versions)s""",
                      time_off=holiday.display_name,
                      # sudo: only the text of the message leaves it
                      versions='\n'.join(_(
                          "- '%(version)s' from %(start_date)s to %(end_date)s",
                          version=version.name or version.employee_id.name,
                          start_date=format_date(self.env, version.date_start),
                          end_date=format_date(self.env, version.date_end) if version.date_end else self.env._("undefined"),
                      ) for version in versions.sudo())))

    @api.depends('request_duration', 'request_hour_from', 'request_hour_to', 'request_date_from',
                 'request_date_to', 'employee_id', 'work_entry_type_id')
    def _compute_date_from_to(self):
        """Compute ``date_from`` and ``date_to`` (naive UTC) from the request fields.

        The bounds are taken in the employee's timezone: requests in hours use
        ``request_hour_from``/``request_hour_to`` (or the hours of the schedule when both are
        ``0``), half days the hours of the morning or afternoon, days the first and last
        working hours of the first and last days (see :meth:`_get_hour_from_to`). Time rule
        outputs and trimmed sources keep the dates written by the time rules.
        """
        if self.env.context.get('leave_skip_date_from_to_computation'):
            for leave in self:
                leave.date_from = leave._origin.date_from or leave.date_from
                leave.date_to = leave._origin.date_to or leave.date_to
            return

        # rule-managed leaves carry exact rule-assigned dates; don't recompute from request fields
        for leave in self.filtered(lambda l: l.source_leave_id or l.time_rule_id):
            leave.date_from = leave._origin.date_from
            leave.date_to = leave._origin.date_to

        # rule-trimmed source leaves: engine wrote a sub-day end; preserve it
        trimmed_sources = self.filtered(
            lambda l: not l.source_leave_id and (
                l.is_time_rule_trimmed or self.env.context.get('leave_time_rule_trim')
            )
        )
        for leave in trimmed_sources:
            if not self.env.context.get('leave_time_rule_trim'):
                # outside an engine write: restore the committed engine dates from DB
                leave.date_from = leave._origin.date_from or leave.date_from
                leave.date_to = leave._origin.date_to or leave.date_to
            # inside an engine write: dates are already in cache from the write; leave them

        for holiday in self.filtered(lambda l: not l.source_leave_id and not l.time_rule_id and l not in trimmed_sources):
            is_calendar_leave = holiday.work_entry_type_id.count_days_as == 'calendar'
            if not holiday.request_date_from or not holiday.request_date_to:
                holiday.date_from = False
                holiday.date_to = False
                continue

            if not holiday.request_date_from:
                holiday.date_from = False
                continue

            if not holiday.request_date_to:
                holiday.date_to = False
                continue

            if holiday.work_entry_type_request_unit == 'hour':
                hour_from = holiday.request_hour_from
                hour_to = holiday.request_hour_to
                # both falsy means the hours were never initialized yet, a real
                # request never has the same from and to hour
                if not hour_from and not hour_to:
                    hour_from, hour_to = holiday._get_hour_from_to(holiday.request_date_from, holiday.request_date_to)

            elif holiday.work_entry_type_request_unit == 'half_day':
                hour_from, hour_to = holiday._get_hour_from_to(
                    holiday.request_date_from, holiday.request_date_to,
                    {'am': 'morning', 'pm': 'afternoon'}.get(holiday.request_duration),
                    count_non_working_days=is_calendar_leave)

            else:
                hour_from, hour_to = holiday._get_hour_from_to(holiday.request_date_from, holiday.request_date_to, count_non_working_days=is_calendar_leave)

            holiday.date_from = self._to_utc(holiday.request_date_from, hour_from, holiday.employee_id or holiday)
            holiday.date_to = self._to_utc(holiday.request_date_to, hour_to, holiday.employee_id or holiday)

    def reschedule_from_calendar(self, date_from, date_to):
        """Move a request to the bounds a calendar view displays.

        Converts ``date_from``/``date_to`` with :meth:`_get_request_vals_from_date_hours` and
        writes the request fields. An approved request needing validation goes back to
        ``'confirm'``.

        :param date_from: new start, as displayed (``request_date_hour_from``)
        :param date_to: new end, as displayed (``request_date_hour_to``)
        """
        self.ensure_one()
        vals = self._get_request_vals_from_date_hours(
            fields.Datetime.to_datetime(date_from), fields.Datetime.to_datetime(date_to))
        if not vals:
            return
        if self.state in ('validate', 'validate1') and self.validation_type != 'no_validation':
            vals['state'] = 'confirm'
        self.write(vals)

    def _get_employee_domain(self):
        domain = [
            ('active', '=', True),
            ('company_id', 'in', self.env.companies.ids),
        ]
        if not self.env.user.has_group('hr_holidays.group_hr_holidays_user'):
            domain += [
                '|',
                ('user_id', '=', self.env.uid),
                ('leave_manager_id', '=', self.env.uid),
            ]
        return domain

    @api.depends('employee_id')
    def _compute_department_id(self):
        for holiday in self:
            holiday.department_id = holiday.employee_id.department_id

    @api.depends('request_date_from', 'request_date_to', 'work_entry_type_id')
    def _compute_has_mandatory_day(self):
        date_from, date_to = min(self.mapped('request_date_from')), max(self.mapped('request_date_to'))
        if date_from and date_to:
            # Sudo to get access to version fields on employee (job_id)
            mandatory_days = self.employee_id.sudo()._get_mandatory_days(
                date_from,
                date_to,
            )

            for leave in self:
                department_ids = leave.employee_id.department_id.ids
                domain = [
                    ('start_date', '<=', leave.request_date_to),
                    ('end_date', '>=', leave.request_date_from),
                    ('company_id', '=', (leave.employee_company_id or self.env.company).id),
                    '|',
                        ('resource_calendar_id', '=', False),
                        ('resource_calendar_id', '=', leave.resource_calendar_id.id),
                ]
                if department_ids:
                    domain += [
                        '|',
                        ('department_ids', '=', False),
                        ('department_ids', 'parent_of', department_ids),
                    ]
                else:
                    domain += [('department_ids', '=', False)]

                leave.has_mandatory_day = leave.request_date_from and leave.request_date_to and mandatory_days.filtered_domain(domain)
        else:
            self.has_mandatory_day = False

    @api.depends('number_of_days')
    def _compute_work_entry_type_increases_duration(self):
        durations = self._get_durations(check_work_entry_type=False)
        for leave in self:
            days = durations[leave.id][0]
            if leave.work_entry_type_request_unit == 'day' and leave.work_entry_type_requires_allocation and days < leave.number_of_days:
                leave.work_entry_type_increases_duration = self.env._("According to your working schedule you are expected to work"
                " %(days)s days in this period, but %(nb_days)s days will be used because this leave"
                " %(work_entry_type_name)s can only be taken by days.",
                days=days, nb_days=leave.number_of_days, work_entry_type_name=leave.work_entry_type_id.name)
            else:
                leave.work_entry_type_increases_duration = ''

    def _get_hourly_days(self, calendar, work_time_per_day_list):
        return float_round(sum(
            day_hours / day_work_hours
            for day, day_hours in work_time_per_day_list
            if (day_work_hours := sum(calendar.attendance_ids._filter_by_date(day, lambda a: a._is_work_period()).mapped('duration_hours')))
        ), precision_rounding=0.001)

    def _get_public_holidays_domain(self, max_end, min_start):
        return [
            ('resource_id', '=', False),
            ('company_id', 'in', self.company_id.ids),
            ('date_from', '<=', max_end),
            ('date_to', '>=', min_start),
        ]

    def _get_durations(self, check_work_entry_type=True, resource_calendar=None, additional_domain=None):
        """Compute the duration of the requests without assigning the fields.

        Factored out of ``_compute_duration`` so it can be called or overridden without
        triggering the computes depending on ``number_of_days``/``number_of_hours``. The hours
        are the working hours of the schedule within ``[date_from, date_to]``, minus the absence
        leaves: public holidays (unless the type has ``include_public_holidays_in_duration`` or
        the schedule is flexible, which has no expected days for them to apply on) and
        the other validated absences of the employee, but not the leave itself nor its time rule
        source. Then:

        - types counted in calendar days (``count_days_as = 'calendar'``) count every day;
        - a flexible schedule counts the real length of a single-day request;
        - types requested by day are rounded up to whole days, half days to half days;
        - working time types outside the schedule count the days, or the clock hours.

        :param bool check_work_entry_type: ``False`` to skip the rounding to whole days of the
            types requested by day (gives the real number of working days)
        :param resource_calendar: ``resource.calendar`` to use instead of
            ``resource_calendar_id``
        :param additional_domain: domain added to the one of the deducted leaves
        :return: ``{leave.id: (number_of_days, number_of_hours)}``, ``(0, 0)`` for requests
            without dates
        :rtype: dict
        """
        result = {}
        employee_leaves = self.filtered('employee_id')
        employees_by_dates_calendar = defaultdict(lambda: self.env['hr.employee'])
        for leave in employee_leaves:
            if not leave.date_from or not leave.date_to:
                continue
            employees_by_dates_calendar[
                leave.date_from,
                leave.date_to,
                leave.work_entry_type_id.include_public_holidays_in_duration,
                resource_calendar or leave.resource_calendar_id,
                leave.work_entry_type_id.allow_request_on_top,
            ] += leave.employee_id
        # We force the company in the domain as we are more than likely in a compute_sudo
        domain = [('count_as', '=', 'absence'),
                  ('company_id', 'in', self.env.companies.ids + self.env.context.get('allowed_company_ids', [])),
                  # When searching for resource leave intervals, we exclude the one that
                  # is related to the leave we're currently trying to compute for, and the one
                  # of its time rule source, which can still span the output while it is created.
                  '|', ('holiday_id', '=', False),
                  ('holiday_id', 'not in', (employee_leaves | employee_leaves.source_leave_id).ids)]
        if additional_domain:
            domain = Domain.AND([domain, additional_domain])
        # Requests allowed on top keep their duration over employee absences.
        # Public holidays still follow include_public_holidays_in_duration.

        def get_leave_domain(calendar, allow_request_on_top):
            leave_domain = Domain(domain)
            if allow_request_on_top:
                leave_domain &= Domain('holiday_id', '=', False)
            # undefined schedule has no expected days -> the public holidays do not shorten its time off
            if calendar and calendar._is_flexible():
                leave_domain &= Domain('resource_id', '!=', False)
            return leave_domain

        # Precompute values in batch for performance purposes
        work_time_per_day_mapped = {
            (date_from, date_to, include_public_holidays_in_duration, calendar, allow_request_on_top): employees.with_context(
                    compute_leaves=not include_public_holidays_in_duration)._list_work_time_per_day(
                        date_from, date_to, domain=get_leave_domain(calendar, allow_request_on_top), calendar=calendar)
            for (date_from, date_to, include_public_holidays_in_duration, calendar, allow_request_on_top), employees in employees_by_dates_calendar.items()
        }
        work_days_data_mapped = {
            (date_from, date_to, include_public_holidays_in_duration, calendar, allow_request_on_top): employees._get_work_days_data_batch(
                date_from, date_to, compute_leaves=not include_public_holidays_in_duration,
                domain=get_leave_domain(calendar, allow_request_on_top), calendar=calendar)
            for (date_from, date_to, include_public_holidays_in_duration, calendar, allow_request_on_top), employees in employees_by_dates_calendar.items()
        }

        min_start = max_end = False
        for rec in self:
            start = rec.request_date_from
            end = rec.request_date_to
            if start:
                min_start = start if not min_start or start < min_start else min_start
            if end:
                max_end = end if not max_end or end > max_end else max_end

        public_holidays = self.env['resource.calendar.leaves']
        if min_start and max_end:
            public_holidays = public_holidays.search(
                self._get_public_holidays_domain(max_end, min_start)
            )

        public_holidays_per_company = public_holidays.grouped('company_id')
        for leave in self:
            calendar = resource_calendar or leave.resource_calendar_id
            if not leave.date_from or not leave.date_to or (not calendar and not leave.employee_id):
                result[leave.id] = (0, 0)
                continue
            is_calendar_days = False
            if not leave.employee_id:
                today_hours = calendar.get_work_hours_count(
                    datetime.combine(leave.date_from.date(), time.min),
                    datetime.combine(leave.date_from.date(), time.max),
                    False)
                hours = calendar.get_work_hours_count(leave.date_from, leave.date_to, compute_leaves=not leave.work_entry_type_id.include_public_holidays_in_duration)
                days = hours / (today_hours or HOURS_PER_DAY)
            elif leave.work_entry_type_id.count_days_as == 'calendar':
                is_calendar_days = True
                start_date = leave.request_date_from
                end_date = leave.request_date_to
                include_public = leave.work_entry_type_id.include_public_holidays_in_duration
                day_start, day_end = leave.employee_id.sudo()._get_hours_for_date(start_date, count_non_working_days=True)

                if leave.work_entry_type_request_unit == 'day':
                    if include_public or (calendar and calendar._is_flexible()):
                        days = (end_date - start_date).days + 1
                    else:
                        filtered_public_holiday = public_holidays.filtered(lambda h:
                            (h.calendar_id == calendar or not h.calendar_id) and
                            h.company_id == leave.company_id
                        )
                        days = ceil(leave._subtract_public_holidays(filtered_public_holiday) / 24)
                    hours = days * (day_end - day_start)
                else:
                    # Partial Day Leave
                    work_days_data = work_days_data_mapped[leave.date_from, leave.date_to, include_public, calendar, leave.work_entry_type_id.allow_request_on_top][leave.employee_id.id]
                    hours, days = work_days_data['hours'], work_days_data['days']

                    # sudo as is_flexible is on version model and employee does not have access to it.
                    if not calendar._is_flexible():
                        # Identify workin days
                        work_time_per_day_list = work_time_per_day_mapped[leave.date_from, leave.date_to, include_public, calendar, leave.work_entry_type_id.allow_request_on_top][leave.employee_id.id]
                        if leave.work_entry_type_request_unit == 'hour':
                            days = leave._get_hourly_days(calendar, work_time_per_day_list)
                        working_dates = {interval[0] for interval in work_time_per_day_list}

                        total_dates = {
                            day.date()
                            for day in rrule.rrule(rrule.DAILY,
                                                dtstart=leave.request_date_from,
                                                until=leave.request_date_from + timedelta(days=(end_date - start_date).days)
                                            )
                        }
                        # days of the public holidays, in the timezone of the employee
                        tz = ZoneInfo(leave.employee_id.sudo()._get_tz())
                        public_holiday_dates = set()
                        for ph in public_holidays_per_company.get(leave.company_id, []):
                            ph_start = ph.date_from.replace(tzinfo=UTC).astimezone(tz).date()
                            ph_end = ph.date_to.replace(tzinfo=UTC).astimezone(tz).date()
                            public_holiday_dates.update(
                                ph_start + timedelta(days=day) for day in range((ph_end - ph_start).days + 1)
                            )
                        weekend_dates = total_dates - working_dates - public_holiday_dates

                        if weekend_dates:
                            if start_date == end_date:
                                # Count only the hours within the calendar working range
                                day_hours = min(day_end, leave.request_hour_to) - max(day_start, leave.request_hour_from)
                                hours += max(0, day_hours)
                                days += day_hours / calendar.hours_per_day
                                weekend_dates.remove(start_date)
                            else:
                                if start_date in weekend_dates:
                                    days += 1
                                    hours += max(0, day_end - max(day_start, leave.request_hour_from))
                                    weekend_dates.remove(start_date)
                                if end_date in weekend_dates:
                                    days += 1
                                    hours += max(0, min(day_end, leave.request_hour_to) - day_start)
                                    weekend_dates.remove(end_date)

                            days += len(weekend_dates)
                            hours += len(weekend_dates) * calendar.hours_per_day

            # For flexible employees, if it's a single day leave, we force it to the real duration since the virtual intervals might not match reality on that day, especially for custom hours
            # sudo as is_flexible is on version model and employee does not have access to it.
            elif calendar._is_fully_flexible() or (calendar._is_flexible() and leave.request_date_to == leave.request_date_from):
                # an undefined schedule has no expected days -> public holidays do not shorten its time off
                hours = (leave.date_to - leave.date_from).total_seconds() / 3600
                # without hours per day the window covers the whole day, count at most the average hours of a day instead
                average_day_hours = 0
                if calendar._is_flexible() and not calendar._is_fully_flexible() and not calendar.hours_per_day:
                    average_day_hours = calendar.hours_per_week / 7
                if leave.work_entry_type_request_unit != 'hour':
                    days = (leave.request_date_to - leave.request_date_from).days + 1
                    if leave._is_half_day():
                        days -= 0.5
                    if average_day_hours:
                        hours = days * average_day_hours
                elif calendar._is_fully_flexible() or not calendar.hours_per_day:
                    days = hours / 24
                    if average_day_hours:
                        hours = min(hours, average_day_hours)
                else:
                    days = hours / calendar.hours_per_day
            elif leave.work_entry_type_request_unit == 'day' and check_work_entry_type:
                # list of tuples (day, hours)
                work_time_per_day_list = work_time_per_day_mapped[leave.date_from, leave.date_to, leave.work_entry_type_id.include_public_holidays_in_duration, calendar, leave.work_entry_type_id.allow_request_on_top][leave.employee_id.id]
                days = len(work_time_per_day_list)
                hours = sum(t[1] for t in work_time_per_day_list)
                if (hours, days) == (0, 0) and leave.work_entry_type_id.count_as == "working_time":
                    # outside the schedule working time is still valid, count the days.
                    days = (leave.request_date_to - leave.request_date_from).days + 1
                    hours_per_day = calendar.hours_per_day if calendar else leave.employee_id.sudo().resource_calendar_id.hours_per_day
                    hours = days * (hours_per_day or HOURS_PER_DAY)
            else:
                work_days_data = work_days_data_mapped[leave.date_from, leave.date_to, leave.work_entry_type_id.include_public_holidays_in_duration, calendar, leave.work_entry_type_id.allow_request_on_top][leave.employee_id.id]
                hours, days = work_days_data['hours'], work_days_data['days']
                if (hours, days) == (0, 0) and leave.work_entry_type_id.count_as == "working_time":
                    # an end on the last microsecond of a day is that day's end
                    hours = ceil((leave.date_to - leave.date_from).total_seconds()) / 3600
                if leave.work_entry_type_request_unit == 'hour' and calendar and not calendar._is_flexible():
                    work_time_per_day_list = work_time_per_day_mapped[leave.date_from, leave.date_to, leave.work_entry_type_id.include_public_holidays_in_duration, calendar, leave.work_entry_type_id.allow_request_on_top][leave.employee_id.id]
                    days = leave._get_hourly_days(calendar, work_time_per_day_list)
            # The calendar days branch already returns a final duration, it must not be rounded again.
            if not is_calendar_days:
                if leave.work_entry_type_request_unit == 'day' and check_work_entry_type:
                    if (leave.is_time_rule_trimmed or leave.source_leave_id) and hours > 0:
                        # rule-split leaves report actual fraction
                        hours_per_day = (calendar.hours_per_day if calendar else None) \
                            or (leave.employee_id.sudo().resource_calendar_id.hours_per_day if leave.employee_id else HOURS_PER_DAY) \
                            or HOURS_PER_DAY
                        days = hours / hours_per_day
                    else:
                        days = ceil(days)
                elif leave.work_entry_type_request_unit == 'half_day':
                    days = float_round(days, precision_rounding=0.5)
            if leave._plans_hours_on_the_clock(hours):
                hours = ceil((leave.date_to - leave.date_from).total_seconds()) / 3600
            result[leave.id] = (days, hours)
        for leave in self._get_leaves_outside_versions():
            result[leave.id] = (0, 0)
        return result

    def _get_leaves_outside_versions(self):
        """Return the requests that have no day in any version of their employee.

        The employee is not working outside their versions: such a request counts for nothing,
        neither days nor hours, whatever the schedule it would get from the fallbacks of
        :meth:`_compute_resource_calendar_id`. A request partly in a version is cut on the
        versions when it is created or moved (:meth:`_get_version_parts_vals`) and when the
        versions change, so that the requests are in a version or outside of them.

        .. note::
            Only the duration of the request knows about the versions. The code counting the days
            by their dates, without going through ``number_of_days`` (for instance the accrual
            plans), still counts the days outside the versions.

        :rtype: hr.leave
        """
        leaves = self.filtered(lambda leave: leave.employee_id and leave.request_date_from and leave.request_date_to)
        if not leaves:
            return leaves
        # sudo: ordinary employees cannot read the dates of the versions, only dates leave it
        versions = self.env['hr.version'].sudo().search_fetch(
            [
                ('employee_id', 'in', leaves.employee_id._origin.ids),
                ('active', '=', True),
                ('date_start', '<=', max(leaves.mapped('request_date_to'))),
                '|', ('date_end', '=', False), ('date_end', '>=', min(leaves.mapped('request_date_from'))),
            ],
            ['employee_id', 'date_start', 'date_end'],
        )
        periods = defaultdict(list)
        for version in versions:
            periods[version.employee_id.id].append((version.date_start, version.date_end))
        return leaves.filtered(lambda leave: not any(
            date_start <= leave.request_date_to and (not date_end or date_end >= leave.request_date_from)
            for date_start, date_end in periods[leave.employee_id._origin.id]
        ))

    def _get_durations_over_versions(self):
        """Return the duration of an unsaved request cut or trimmed on versions.

        Such a request is created as one time off per version, see
        :meth:`_get_version_parts_vals`: what is shown before the request is saved (the
        duration, the allocation warning) is the sum of its parts, not the duration of the whole
        period with the schedule of its first day.

        :return: ``(number_of_days, number_of_hours)``, ``None`` for a saved request, for a request
            that is not cut, or when no part has working time
        :rtype: tuple
        """
        self.ensure_one()
        # the parts of a request are already cut on the versions, see _prepare_split_leave_vals
        if self.id or self.env.context.get('skip_leave_version_check') \
                or not (self.employee_id and self.request_date_from and self.request_date_to):
            return None
        vals = {
            'employee_id': self.employee_id.id,
            'work_entry_type_id': self.work_entry_type_id.id,
            'request_date_from': self.request_date_from,
            'request_date_to': self.request_date_to,
            'request_hour_from': self.request_hour_from,
            'request_hour_to': self.request_hour_to,
            **{
                fname: self[fname]
                for fname in ('request_duration',)
                if self[fname]
            },
        }
        try:
            parts_vals = self._get_version_parts_vals(vals)
        except ValidationError:
            # several contracts: the creation raises, the form keeps the duration of the request
            return None
        if not parts_vals or any('number_of_days' not in part_vals for part_vals in parts_vals):
            return None
        return (
            sum(part_vals['number_of_days'] for part_vals in parts_vals),
            sum(part_vals['number_of_hours'] for part_vals in parts_vals),
        )

    @api.depends('date_from', 'date_to', 'resource_calendar_id')
    def _compute_duration(self):
        durations = self._get_durations()
        for leave in self.filtered(lambda record: not record.id):
            if (durations_over_versions := leave._get_durations_over_versions()):
                durations[leave.id] = durations_over_versions
        for leave in self:
            days, hours = durations.get(leave.id, (0, 0))
            if float_compare(leave.number_of_days, days, precision_digits=2) != 0:
                leave.number_of_days = days

            if float_compare(leave.number_of_hours, hours, precision_digits=2) != 0:
                leave.number_of_hours = hours

    @api.depends('employee_company_id')
    def _compute_company_id(self):
        for holiday in self:
            holiday.company_id = holiday.employee_company_id or holiday.department_id.company_id or self.env.company

    @api.depends('request_date_from', 'request_date_to')
    def _compute_last_several_days(self):
        for holiday in self:
            # an end before its start is a request half edited
            holiday.last_several_days = holiday.request_date_from and holiday.request_date_to \
                                        and holiday.request_date_to > holiday.request_date_from

    @api.depends('tz')
    @api.depends_context('uid')
    def _compute_tz_mismatch(self):
        for leave in self:
            leave.tz_mismatch = leave.tz != self.env.user.tz

    @api.depends('employee_id.tz')
    def _compute_tz(self):
        for leave in self:
            tz = self.env.user.tz or 'UTC'
            if leave.employee_id:
                tz = leave.employee_id._get_tz(leave.date_from) or tz
            leave.tz = tz

    @api.depends('number_of_hours', 'number_of_days', 'work_entry_type_id')
    def _compute_duration_display(self):
        for leave in self:
            duration = float_round(leave.number_of_days, precision_digits=2)
            unit = _('day') if duration == 1 else _('days')
            display = "%g %s" % (duration, unit)
            if leave.work_entry_type_request_unit == "hour" \
                    or (leave.work_entry_type_request_unit in ('day', 'half_day')
                        and (leave.is_time_rule_trimmed or leave.source_leave_id)
                        and leave.number_of_hours > 0
                        and leave.number_of_days < 1):
                # hour-type leaves, and sub-day rule-split segments of day/half-day type,
                # show H:MM hours for clarity instead of a fractional day count
                hours, minutes = divmod(abs(leave.number_of_hours) * 60, 60)
                minutes = round(minutes)
                if minutes == 60:
                    minutes = 0
                    hours += 1
                duration = '%d:%02d' % (hours, minutes)
                unit = _("hours")
                display = f"{duration} {unit}"
            leave.duration_display = display

    def _get_time_off_banner_context(self):
        employee_id = self.env.context.get('employee_id')
        if isinstance(employee_id, (list, tuple)):
            employee_id = employee_id[0]
        if not employee_id and self.env.context.get('active_model') == 'hr.employee':
            employee_id = self.env.context.get('active_id')
        context = {'from_dashboard': True}
        if employee_id:
            context['employee_id'] = employee_id
        return context

    @api.model
    def get_time_off_banner_data(self, domain=None):
        """Return the data of the banner of the time off calendar: the balances of the
        contextual employee.

        :return: the result of ``hr.employee.get_time_off_dashboard_data``, with the
            ``employee_id`` added, and ``can_allocate``: whether the user can allocate
            time off to this employee
        :rtype: dict
        """
        context = self._get_time_off_banner_context()
        data = self.env['hr.employee'].with_context(**context).get_time_off_dashboard_data()
        data['employee_id'] = context.get('employee_id', False)
        data['can_allocate'] = bool(data['employee_id']) and self.env.user.has_group('hr_holidays.group_hr_holidays_user')
        return data

    def action_open_pending_allocations(self):
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Pending Allocations"),
            'res_model': 'hr.leave.allocation',
            'views': [[False, 'list'], [False, 'form']],
            'domain': [['state', 'in', ['confirm', 'validate1']]],
            'context': self._get_time_off_banner_context(),
        }

    def _get_request_vals_from_date_hours(self, date_hour_from, date_hour_to):
        """Return the request values matching bounds drawn by a calendar view.

        Reverse of :meth:`_get_request_date_hours`; the stop is exclusive, so 00:00 on D+1 ends
        the afternoon of D. An empty bound keeps its current value.

        :param datetime date_hour_from: new start, naive UTC
        :param datetime date_hour_to: new end, naive UTC
        :return: values to write (request dates, hours, ``request_duration``), ``{}``
            when the bounds are invalid or unchanged
        :rtype: dict
        """
        self.ensure_one()
        tz = self._reader_tz()
        current_from, current_to = self._get_request_date_hours(tz)
        # an empty bound means unmoved, not unset
        date_hour_from = date_hour_from or current_from
        date_hour_to = date_hour_to or current_to
        if not (date_hour_from and date_hour_to):
            return {}
        date_hour_from = date_hour_from.replace(microsecond=0)
        date_hour_to = date_hour_to.replace(microsecond=0)
        if date_hour_to <= date_hour_from:
            return {}
        if (date_hour_from, date_hour_to) == (current_from, current_to):
            # an echo of the compute, not a move: re-deriving would snap onto whole halves
            return {}
        local_from = date_hour_from.replace(tzinfo=UTC).astimezone(tz)
        local_to = date_hour_to.replace(tzinfo=UTC).astimezone(tz)
        local_to_incl = local_to - timedelta(seconds=1)

        vals = {
            'request_date_from': local_from.date(),
            'request_date_to': local_to_incl.date(),
            'request_duration': 'full',
        }
        unit = self.work_entry_type_request_unit
        if (unit == 'half_day' and vals['request_date_from'] == vals['request_date_to']
                and (local_from.hour < 12) == (local_to_incl.hour < 12)):
            vals['request_duration'] = 'am' if local_from.hour < 12 else 'pm'
        elif unit == 'hour':
            # a request_hour of 0 reads as unset everywhere: keep the hour it already has
            vals['request_duration'] = 'specific'
            vals['request_hour_from'] = (self.request_hour_from if local_from.time() == time.min
                                         else time_to_float(local_from.time()))
            vals['request_hour_to'] = 24.0 if local_to.time() == time.min else time_to_float(local_to.time())
        elif self._is_half_day() and date_hour_to - date_hour_from == current_to - current_from:
            # a move keeps the length of a half day: snap it onto the nearest one rather than grow it into whole days
            stood_on = datetime.combine(self.request_date_from, time(12 if self.request_duration == 'pm' else 0))
            moved_by = (local_from.replace(tzinfo=None) - stood_on) / timedelta(hours=12)
            landed_on = stood_on + timedelta(hours=12) * int(float_round(moved_by, precision_digits=0))
            vals['request_date_from'] = vals['request_date_to'] = landed_on.date()
            vals['request_duration'] = 'am' if landed_on.hour < 12 else 'pm'
        elif not self._is_half_day() and self.request_date_from and self.request_date_to and (
                local_from.time() != time.min or local_to.time() != time.min):
            # whole days have no boundary to snap on: quantize the move on wall clocks, or the
            # two bounds part ways at a change of offset
            for fname, days_after, moved in (('request_date_from', 0, local_from),
                                             ('request_date_to', 1, local_to)):
                stood_on = datetime.combine(self[fname], time.min) + timedelta(days=days_after)
                moved_by = (moved.replace(tzinfo=None) - stood_on).total_seconds() / 86400
                vals[fname] = self[fname] + timedelta(days=int(float_round(moved_by, precision_digits=0)))
        return vals

    @api.onchange('request_date_hour_from', 'request_date_hour_to')
    def _onchange_request_date_hour_from_to(self):
        # an inverse never runs on a draft record, so the form maps the pair itself
        if self.work_entry_type_request_unit != 'hour':
            return
        if vals := self._get_request_vals_from_date_hours(self.request_date_hour_from, self.request_date_hour_to):
            self.update(vals)

    def _inverse_request_date_hour_from_to(self):
        moved_per_vals = defaultdict(self.browse)
        for leave in self:
            if vals := leave._get_request_vals_from_date_hours(leave.request_date_hour_from, leave.request_date_hour_to):
                moved_per_vals[tuple(vals.items())] |= leave
        for vals, moved in moved_per_vals.items():
            moved.write(dict(vals))
        # the datetimes are protected, so modified() propagates nothing
        all_moved = self.browse().union(*moved_per_vals.values())
        all_moved.mark_to_compute(['date_from', 'date_to', 'number_of_days', 'number_of_hours'])

    @api.onchange('number_of_hours')
    def _onchange_number_of_hours(self):
        # an inverse only runs at save, and the form needs the end to follow at once
        if self.work_entry_type_request_unit != 'hour':
            return
        if self._origin and self.request_date_hour_to != self._origin.request_date_hour_to:
            return  # the end moved, the duration only followed it
        self.with_context(leave_place_hours=self.request_duration == 'full')._inverse_number_of_hours()

    def _plans_hours_on_the_clock(self, worked_hours):
        """Tell whether the duration in hours of the request is clock time.

        True for working time types requested in hours when the request is on a single day or
        covers no working time: the end is then ``date_from`` plus the duration, not planned on
        the schedule.

        :param float worked_hours: working hours of the schedule within the request days
        :rtype: bool
        """
        self.ensure_one()
        return (self.work_entry_type_id.count_as != 'absence' and self.work_entry_type_id.request_unit == 'hour'
                and (self.request_date_from and self.request_date_from == self.request_date_to
                     or float_is_zero(worked_hours, precision_digits=2)))

    def _is_amendable(self):
        """Tell whether the request still changes in place, its end following its hours: until it is approved."""
        self.ensure_one()
        return self.state == 'confirm'

    def _inverse_number_of_hours(self):
        """Move the end of the requests to give them the ``number_of_hours`` set.

        Only for requests still amended (see :meth:`_is_amendable`): the end is planned on the version's schedule from
        ``date_from`` (or on the clock, see :meth:`_plans_hours_on_the_clock`, and for a single
        day on a flexible schedule) and written on ``request_date_to``/``request_hour_to``.

        :raise ValidationError: if the hours do not fit in the working time of the request days
        """
        # a duration is counted in worked hours, so the end is planned in them too
        candidates = self.filtered(lambda leave: leave.employee_id and leave.request_date_from
                                   and leave.date_from and leave._is_amendable())
        implied = candidates._get_durations()
        for leave in candidates:
            _days, implied_hours = implied.get(leave.id, (0, 0))
            if float_compare(leave.number_of_hours, implied_hours, precision_digits=2) == 0:
                continue  # the dates already say this duration
            calendar = leave.employee_id.sudo()._get_version(leave.request_date_from).resource_calendar_id
            compute_leaves = not leave.work_entry_type_id.include_public_holidays_in_duration
            # a request stands on the days it selects, so it is planned within them
            days_start = leave._to_utc(leave.request_date_from, 0, leave.employee_id).replace(tzinfo=UTC)
            days_end = leave._to_utc(leave.request_date_to + timedelta(days=1), 0, leave.employee_id).replace(tzinfo=UTC)
            worked_hours = calendar.get_work_hours_count(days_start, days_end, compute_leaves=compute_leaves)
            hours_given = (leave.request_hour_from or leave.request_hour_to) \
                and not self.env.context.get('leave_place_hours')
            date_from = leave.date_from
            if leave.work_entry_type_request_unit == 'hour' and not hours_given:
                date_from = leave._get_start_fitting(leave.number_of_hours)
            # a flexible schedule plans no hours of its own on a day: a single day request lasts
            # the hours asked, as _get_durations counts it, not its average day
            if leave._plans_hours_on_the_clock(worked_hours) or (
                    calendar._is_flexible() and leave.request_date_from == leave.request_date_to):
                request_date_hour_to = date_from + relativedelta(hours=leave.number_of_hours)
            else:
                # an approved request amended in place does not stand in its own way
                plan_domain = [('count_as', '=', 'absence'), '|', ('holiday_id', '=', False), ('holiday_id', '!=', leave._origin.id)]
                if calendar._is_flexible():
                    plan_domain.append(('resource_id', '!=', False))
                request_date_hour_to = calendar.plan_hours(
                    leave.number_of_hours,
                    date_from,
                    compute_leaves=compute_leaves,
                    domain=plan_domain,
                    resource=leave.employee_id.resource_id
                )
            if request_date_hour_to:
                leave_tz = ZoneInfo(leave.tz or 'UTC')
                if request_date_hour_to.tzinfo is None:
                    request_date_hour_to = request_date_hour_to.replace(tzinfo=UTC)
                if request_date_hour_to > days_end:
                    raise ValidationError(self.env._(
                        "A duration of %s per day does not fit in the working time of the selected dates.",
                        format_duration(leave.number_of_hours)))
                date_hour_to_user_tz = request_date_hour_to.astimezone(leave_tz).replace(tzinfo=None)
                if date_hour_to_user_tz.time() == time.min and date_hour_to_user_tz.date() > leave.request_date_from:
                    # an end at midnight ends the day before, not the next one
                    date_hour_to_user_tz -= timedelta(microseconds=1)
                new_request_date_to = date_hour_to_user_tz.date()
                new_request_hour_to = time_to_float(date_hour_to_user_tz.time())
                changes = {}
                if leave.request_date_to != new_request_date_to:
                    changes['request_date_to'] = new_request_date_to
                if float_compare(leave.request_hour_to, new_request_hour_to, precision_digits=2) != 0:
                    changes['request_hour_to'] = new_request_hour_to
                if changes and leave.work_entry_type_request_unit == 'hour' and not hours_given:
                    # the end alone would move the start to midnight
                    changes['request_hour_from'] = time_to_float(
                        date_from.replace(tzinfo=UTC).astimezone(leave_tz).time())
                if changes:
                    # create() protects these fields while its inverses run, so an
                    # assignment would reach the cache only and leave date_to stale
                    leave.update(changes)

                self.env.remove_to_compute(self._fields['work_entry_type_id'], leave)   # to stop onchange methods from resetting the wet chosen earlier

        # number_of_days shares its compute with number_of_hours, so it is protected here
        durations = candidates._get_durations()
        for leave in candidates:
            days, _hours = durations.get(leave.id, (0, 0))
            if float_compare(leave.number_of_days, days, precision_digits=2) != 0:
                leave.number_of_days = days

    @api.depends_context('uid')
    @api.depends('state', 'employee_id', 'department_id')
    def _compute_can_approve(self):
        for holiday in self:
            holiday.can_approve = holiday._check_approval_update('validate1', raise_if_not_possible=False)

    @api.depends_context('uid')
    @api.depends('state', 'employee_id', 'department_id')
    def _compute_can_back_to_approve(self):
        for holiday in self:
            holiday.can_back_to_approve = holiday._check_approval_update('confirm', raise_if_not_possible=False)

    @api.depends_context('uid')
    @api.depends('state', 'employee_id', 'department_id', 'validation_type', 'date_from')
    def _compute_can_reschedule(self):
        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user')
        today = fields.Date.context_today(self)
        for holiday in self:
            if holiday.state in ('validate', 'validate1') and holiday.validation_type != 'no_validation':
                holiday.can_reschedule = holiday._check_approval_update('confirm', raise_if_not_possible=False)
            elif holiday.state in ('confirm', 'validate', 'validate1'):
                began_in_past = holiday.date_from and holiday.date_from.date() < today
                holiday.can_reschedule = (
                    (is_officer or not began_in_past or holiday.employee_id._is_acting_approver('leave_manager_id'))
                    and holiday.has_access('write')
                )
            else:
                holiday.can_reschedule = False

    @api.depends_context('uid')
    @api.depends('state', 'employee_id', 'department_id')
    def _compute_can_validate(self):
        for holiday in self:
            holiday.can_validate = holiday._check_approval_update('validate', raise_if_not_possible=False)

    @api.depends_context('uid')
    @api.depends('state', 'employee_id', 'department_id')
    def _compute_can_refuse(self):
        for holiday in self:
            holiday.can_refuse = holiday._check_approval_update('refuse', raise_if_not_possible=False)

    @api.depends_context('uid')
    @api.depends('state', 'employee_id')
    def _compute_can_cancel(self):
        for holiday in self:
            holiday.can_cancel = holiday._check_approval_update('cancel', raise_if_not_possible=False)

    @api.depends('state')
    def _compute_is_hatched(self):
        for holiday in self:
            holiday.is_striked = holiday.state == 'refuse'
            holiday.is_hatched = holiday.state not in ['refuse', 'validate']

    @api.depends('work_entry_type_support_document', 'attachment_ids')
    def _compute_supported_attachment_ids(self):
        for holiday in self:
            holiday.supported_attachment_ids = holiday.attachment_ids
            holiday.supported_attachment_ids_count = len(holiday.attachment_ids.ids)

    @api.depends_context('uid')
    def _compute_attachment_is_visible(self):
        is_privileged_user = self.env.user.has_groups('hr_holidays.group_hr_holidays_user,hr_holidays.group_hr_holidays_manager')
        for leave in self:
            if (is_privileged_user or self.env.uid in (leave.user_id.id, leave.create_uid.id)):
                leave.attachment_is_visible = True
            else:
                leave.attachment_is_visible = False

    @api.depends('employee_id', 'work_entry_type_id')
    def _compute_leaves(self):
        date_from_fields = [field for field in ("default_request_date_hour_from", "default_request_date_from") if field in self.env.context]
        date_from = fields.Date.from_string(self.env.context[date_from_fields[0]]) if date_from_fields else fields.Date.context_today(self)
        balance_per_leave = self._get_allocation_balance(date_from)
        for leave in self:
            leave.virtual_remaining_leaves, leave.max_leaves = balance_per_leave[leave]

    def _get_allocation_balance(self, target_date):
        """Return the balance of the allocations each request can use on ``target_date``.

        Counts the allocations not expired on ``target_date``, based on
        :meth:`~odoo.addons.hr_holidays.models.hr_employee.HrEmployee._get_consumed_leaves`.

        :param datetime.date target_date: date of the balance
        :return: ``{leave: (virtual_remaining_leaves, max_leaves)}``, in the unit of the type
            (``unit_of_measure``)
        :rtype: dict
        """
        employee_days_per_allocation = self.employee_id._get_consumed_leaves(self.work_entry_type_id, target_date)[0]
        balance_per_leave = {}
        for leave in self:
            virtual_remaining_leaves = 0
            max_leaves = 0
            primary_unit = 'hour' if leave.work_entry_type_id.unit_of_measure == 'hour' else 'day'
            for allocation, allocation_dict in employee_days_per_allocation[leave.employee_id][leave.work_entry_type_id].items():
                if allocation and (not allocation.date_to or allocation.date_to >= target_date) and (allocation.date_from <= target_date):
                    max_leaves += allocation_dict[f'{primary_unit}_max_leaves']
                    virtual_remaining_leaves += allocation_dict[f'{primary_unit}_virtual_remaining_leaves']
            balance_per_leave[leave] = (virtual_remaining_leaves, max_leaves)
        return balance_per_leave

    def _inverse_supported_attachment_ids(self):
        assigned_attachments = self.env['ir.attachment']
        for holiday in self:
            attachments = holiday.supported_attachment_ids
            # The gantt multi create gives the same files to several leaves, each keeps its own copy
            shared_attachments = attachments & assigned_attachments
            if shared_attachments:
                attachments = (attachments - shared_attachments) | shared_attachments.copy()
            holiday.attachment_ids = attachments
            assigned_attachments |= attachments
        self.invalidate_recordset(['attachment_ids'])

    def _get_max_allowed_absence_hours(self, base_max_hours):
        """Hook returning the maximum number of hours of an absence requested in hours.

        ``_check_max_absence_per_day`` passes the planned hours of the request days (24 per
        day for flexible schedules); localizations can raise or lower it.

        :param float base_max_hours: the default maximum
        :rtype: float
        """
        self.ensure_one()
        return base_max_hours

    @api.constrains('number_of_hours', 'request_date_from', 'request_date_to', 'work_entry_type_id')
    def _check_max_absence_per_day(self):
        for leave in self:
            if leave.work_entry_type_request_unit != 'hour' or leave.work_entry_type_id.count_as != 'absence':
                continue
            calendar = leave.resource_calendar_id or leave.employee_id.resource_calendar_id
            if not calendar or not leave.request_date_from or not leave.request_date_to:
                continue

            tz = ZoneInfo(leave.tz or 'UTC')
            start_dt = datetime.combine(leave.request_date_from, time.min, tzinfo=tz)
            end_dt = datetime.combine(leave.request_date_to, time.max, tzinfo=tz)
            expected_attendance_hours = calendar.get_work_hours_count(start_dt, end_dt, compute_leaves=False)
            days_spanned = (leave.request_date_to - leave.request_date_from).days + 1

            if calendar._is_flexible():
                base_max_allowed = (24.0 * days_spanned)
            else:
                base_max_allowed = min(expected_attendance_hours, (24.0 * days_spanned))

            max_allowed_absence_hours = leave._get_max_allowed_absence_hours(base_max_allowed)

            if float_compare(leave.number_of_hours, max_allowed_absence_hours, precision_digits=2) == 1:
                raise ValidationError(
                    self.env._(
                        "You cannot encode more absence hours than allowed for this period.\n"
                        "Expected attendance: %(attendance)g hours.\n"
                        "Maximum allowed absence: %(max_absence)g hours.\n"
                        "Requested absence: %(requested)g hours.",
                        attendance=expected_attendance_hours,
                        max_absence=max_allowed_absence_hours,
                        requested=leave.number_of_hours
                    )
                )

    def _is_half_day(self):
        return self.work_entry_type_request_unit == 'half_day' and self.request_duration in ('am', 'pm')

    @api.constrains('request_duration', 'request_date_from', 'request_date_to', 'work_entry_type_id')
    def _check_half_day(self):
        if any(
            leave._is_half_day() and leave.request_date_from != leave.request_date_to
            for leave in self
        ):
            raise ValidationError(_("A half day is a time off of its own, it cannot start or end a time off of several days."))

    @api.constrains('date_from', 'date_to', 'employee_id', 'state')
    def _check_date(self):
        if self.env.context.get('leave_skip_date_check', False):
            return
        for holiday in self:
            if holiday.state in ('refuse', 'cancel'):
                continue
            if holiday.dashboard_warning_message:
                raise ValidationError(holiday.dashboard_warning_message)

    @api.constrains('date_from', 'date_to', 'employee_id')
    def _check_date_state(self):
        if self.env.context.get('leave_skip_state_check'):
            return
        for holiday in self:
            if holiday.state in ['validate1', 'validate']:
                message = _(
                    "To modify an approved time off, make sure you unapprove it first (%(employee)s: %(date_from)s to %(date_to)s).",
                    employee=holiday.employee_id.name,
                    date_from=format_date(self.env, holiday.date_from),
                    date_to=format_date(self.env, holiday.date_to),
                )
                if self.env.context.get('import_file'):
                    message += "\n" + _("To import it as a new time off request instead, leave the External ID column empty.")
                raise ValidationError(message)

    def _check_validity(self):
        """Check that the requests are covered by allocations and avoid mandatory days.

        For the types requiring an allocation (unless the context has
        ``skip_allocation_check``), the balance of the employee on the first day of the request
        must cover it, within ``max_allowed_negative`` when the type allows a negative balance
        (see ``hr.work.entry.type.get_allocation_data()``). Users who are not time off officers
        cannot request time off on a mandatory day. With the context key ``multi_leave_request``,
        the allocations are not checked: :meth:`create` drops the requests they do not cover.

        :raise ValidationError: when a request is not covered or is on a mandatory day
        """
        if not self.env.context.get('multi_leave_request'):
            allocation_errors = self._get_allocation_errors()
            if allocation_errors:
                employee, work_entry_type, error = allocation_errors[0]
                raise ValidationError(self._get_allocation_error_message(error, employee, work_entry_type))
        self._check_mandatory_days()

    def _get_allocation_errors(self):
        """ :return: list of ``(employee, work_entry_type, error)`` for the leaves not covered
                 by the allocations of their employees, ``error`` being
                 ``NO_ALLOCATION_ERROR`` or ``NOT_ENOUGH_ALLOCATION_ERROR``
        """
        leaves_by_type_and_date = defaultdict(lambda: self.env['hr.leave'])
        # a time off outside the versions of the employee consumes nothing: it needs no allocation
        outside_leaves = self.filtered(
            lambda leave: not leave.number_of_days and not leave.number_of_hours,
        )._get_leaves_outside_versions()
        for leave in self - outside_leaves:
            leaves_by_type_and_date[leave.work_entry_type_id, leave.date_from.date()] |= leave
        allocation_errors = []
        for (work_entry_type, date_from), leaves in leaves_by_type_and_date.items():
            if not work_entry_type.requires_allocation or self.env.context.get('skip_allocation_check'):
                continue
            leaves = leaves.filtered(lambda leave: leave.state not in ('cancel', 'refuse'))
            if not leaves:
                continue
            allocation_info_by_employee = work_entry_type._get_allocation_info(leaves.employee_id, date_from)
            previous_allocation_info_by_employee = {}
            if not work_entry_type.allows_negative:
                # Without excess, the request cannot create one: only compute the balance without it
                # for the employees that have some (an empty recordset would fall back on the
                # contextual employee).
                employees_with_excess = leaves.employee_id.filtered(
                    lambda employee: allocation_info_by_employee[employee]['virtual_excess_data'])
                if employees_with_excess:
                    previous_allocation_info_by_employee = work_entry_type.with_context(
                        ignored_leave_ids=leaves.ids,
                    )._get_allocation_info(employees_with_excess, date_from)
            for employee in leaves.employee_id:
                allocation_info = allocation_info_by_employee[employee]
                if not allocation_info['max_leaves']:
                    allocation_errors.append((employee, work_entry_type, NO_ALLOCATION_ERROR))
                if work_entry_type.allows_negative:
                    if allocation_info['virtual_remaining_leaves'] < -work_entry_type.max_allowed_negative:
                        allocation_errors.append((employee, work_entry_type, NOT_ENOUGH_ALLOCATION_ERROR))
                elif excess := allocation_info['virtual_excess_data']:
                    previous_excess = previous_allocation_info_by_employee[employee]['virtual_excess_data']
                    if excess != previous_excess and len(excess) >= len(previous_excess):
                        allocation_errors.append((employee, work_entry_type, NOT_ENOUGH_ALLOCATION_ERROR))
        return allocation_errors

    @api.model
    def _get_allocation_error_message(self, error, employee, work_entry_type):
        if error == NO_ALLOCATION_ERROR:
            return self.env._(
                "You do not have any allocation for this time type.\n"
                "Please request an allocation before submitting your time off request.")
        return self.env._(
            "%(name)s does not have a valid allocation for the leave type %(leave_type)s to cover that request.",
            name=employee.name, leave_type=work_entry_type.name)

    def _check_mandatory_days(self):
        if self.env.user.has_group('hr_holidays.group_hr_holidays_user'):
            return
        if any(leave.has_mandatory_day for leave in self if leave.state not in ('cancel', 'refuse')):
            raise ValidationError(self.env._('You are not allowed to request time off on a Mandatory Day.'))

    def _get_zero_duration_employees(self):
        return self.filtered(
            lambda leave: leave.work_entry_type_id.count_as == 'absence'
            and float_is_zero(leave.number_of_hours, precision_digits=3),
        ).employee_id

    ####################################################
    # ORM Overrides methods
    ####################################################

    @api.depends(
        'tz', 'date_from', 'date_to', 'employee_id',
        'work_entry_type_id', 'number_of_hours',
        'work_entry_type_request_unit', 'number_of_days', 'department_id',
    )
    @api.depends_context('uid', 'short_name', 'hide_employee_name', 'group_by', 'scale')
    def _compute_display_name(self):
        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user')
        for leave in self:
            # Same users as _compute_description, checked on the user because the name is also computed under sudo.
            show_type = is_officer or self.env.user in (leave.user_id, leave.employee_id.leave_manager_id)
            leave.display_name = self._build_leave_display_name(
                tz=leave.tz,
                leave=leave,
                employee_name=leave.employee_id.name or "",
                work_entry_type_display=show_type and (
                    leave.work_entry_type_id.display_code
                    or leave.work_entry_type_id.name
                ),
                duration_display=leave.duration_display,
            )

    def onchange(self, values, field_names, fields_spec):
        # Try to force the work_entry_type display_name when creating new records
        # This is called right after pressing create and returns the display_name for
        # most fields in the view.
        if values and 'employee_id' in fields_spec and 'employee_id' not in self.env.context:
            employee_id = get_employee_from_context(values, self.env.context, self.env.user.employee_id.id)
            self = self.with_context(employee_id=employee_id)
        return super().onchange(values, field_names, fields_spec)

    def add_follower(self, employee_id):
        employee = self.env['hr.employee'].browse(employee_id)
        if employee.user_id:
            self.message_subscribe(partner_ids=employee.user_id.partner_id.ids)

    def _check_double_validation_rules(self, employees, state):
        """Check the rights to approve requests of a type validated twice (``'both'``).

        Time off administrators may do everything. Otherwise, a first approval (``'validate1'``)
        requires being the time off approver of the employees or a time off officer, and the
        second one (``'validate'``) being a time off officer.

        :param employees: ``hr.employee`` of the requests
        :param str state: target state
        :raise AccessError: when not allowed
        """
        if self.env.user.has_group('hr_holidays.group_hr_holidays_manager'):
            return

        is_leave_user = self.env.user.has_group('hr_holidays.group_hr_holidays_user')
        if state == 'validate1':
            employees = employees.filtered(lambda employee: not employee._is_acting_approver('leave_manager_id'))
            if employees and not is_leave_user:
                raise AccessError(_('You cannot first approve a time off for %s, because you are not his time off manager', employees[0].name))
        elif state == 'validate' and not is_leave_user:
            # Is probably handled via ir.rule
            raise AccessError(_('You don\'t have the rights to apply second approval on a time off request'))

    @api.model_create_multi
    def create(self, vals_list):
        """Create time off requests, check them and start their approval.

        Requests whose type is selectable are checked with :meth:`_check_validity` (unless the
        context has ``skip_check_validity``). Each request is then auto-approved or gets approval
        activities (:meth:`_process_auto_approve_activities`) and the time rules run on it. With the
        context key ``leave_fast_create``, the double validation rights, the approval and the time
        rules are skipped, and the validated requests directly get their resource leave.

        A request over versions with different working schedules is created as one time off per
        version (:meth:`_get_version_parts_vals`); the result holds the first part of each request
        only, to keep one record per values.
        """
        # A request over versions with different working schedules is created as one time off
        # per version, all of them checked in the same transaction
        parts_vals_list = [] if self.env.context.get('skip_leave_version_check') else [
            self._get_version_parts_vals(vals) for vals in vals_list]
        if parts_vals_list:
            vals_list = [vals for parts_vals in parts_vals_list for vals in parts_vals]
        fast_create = self.env.context.get('leave_fast_create')
        skip_time_rules = self.env.context.get('skip_time_rules', False)
        if not fast_create:
            work_entry_types = self.env['hr.work.entry.type'].browse([vals['work_entry_type_id'] for vals in vals_list if vals.get('work_entry_type_id')])
            validation_type_by_work_entry_type = {work_entry_type.id: work_entry_type.leave_validation_type for work_entry_type in work_entry_types}
            for vals in vals_list:
                work_entry_type_id = vals.get('work_entry_type_id')
                if work_entry_type_id and validation_type_by_work_entry_type.get(work_entry_type_id) == 'both':
                    employees = self.env['hr.employee'].browse(vals.get('employee_id'))
                    self._check_double_validation_rules(employees, vals.get('state', False))
        if any(not vals.get('employee_id', self.env.context.get('default_employee_id')) for vals in vals_list):
            raise UserError(self.env._("There is no employee set on the time off. Please make sure you're logged in the correct company."))

        # Don't subscribe the creator: followers are added by _process_auto_approve_activities().
        # Outside fast create, the time rules are only triggered below, once the auto-approved leaves are validated.
        create_self = self.with_context(mail_create_nosubscribe=True, skip_time_rules=skip_time_rules or not fast_create)
        leaves = super(HrLeave, create_self).create(vals_list).with_context(skip_time_rules=skip_time_rules)
        created = leaves

        employees_without_allocation = zero_duration_employees = self.env['hr.employee']
        if not self.env.context.get('skip_check_validity'):
            time_off_leaves = leaves.filtered(lambda leave: leave.work_entry_type_id.time_off_selectable)
            time_off_leaves._check_validity()
            if self.env.context.get('multi_leave_request'):
                # the leaves of a multi leave request that cannot be taken are dropped instead of raising
                allocation_errors = time_off_leaves._get_allocation_errors()
                employees_without_allocation = employees_without_allocation.union(
                    employee for employee, _work_entry_type, _error in allocation_errors)
                # an employee with a part outside their versions (no duration) keeps the other parts
                zero_duration_employees = time_off_leaves._get_zero_duration_employees() \
                    - time_off_leaves.filtered(lambda leave: leave.number_of_hours).employee_id
                invalid_leaves = time_off_leaves.filtered(
                    lambda leave: leave.employee_id in employees_without_allocation | zero_duration_employees)
                leaves -= invalid_leaves
                # sudo: drop the time off just created, the creator (e.g. the time off manager of the
                # employee) is not always allowed to delete them
                invalid_leaves.sudo().unlink()

        if fast_create:
            if not self.env.context.get('skip_create_resource_leave'):
                leaves.filtered(lambda leave: leave.state == 'validate')._create_resource_leave()
        else:
            # nothing to approve outside the versions: the request is only shown
            outside_leaves = leaves.filtered(
                lambda leave: not leave.number_of_days and not leave.number_of_hours,
            )._get_leaves_outside_versions()
            for leave in leaves:
                if leave in outside_leaves and leave.state == 'confirm' and not leave._is_approved_on_creation():
                    # superuser: nothing is to approve, whatever the rights of the creator (the second
                    # approval of a type validated twice is not allowed to an employee). It has no
                    # approver, see _reset_covered_by_versions
                    leave.with_user(SUPERUSER_ID).with_context(skip_time_rules=True)._action_validate(check_state=False)
                else:
                    leave._process_auto_approve_activities()
            if not skip_time_rules:
                leaves._trigger_time_rules()

        if employees_without_allocation:
            employee_names = ', '.join(employees_without_allocation.mapped('name'))
            self.env.user._bus_send('simple_notification', {
                'type': 'danger',
                'message': self.env._('There is no valid allocation to cover this request for the following employees: %s', employee_names),
            })
        if zero_duration_employees:
            self.env.user._bus_send('simple_notification', {
                'type': 'danger',
                'message': self.env._('The time off is outside the working schedule of the employee'),
            })
        # one record per values, as expected from create: the other parts of a request cut over
        # versions are created too, a caller needing them cuts the values first
        index = 0
        for parts_vals in parts_vals_list:
            parts = created[index:index + len(parts_vals)].exists()
            index += len(parts_vals)
            if len(parts) > 1:
                parts._post_version_split_note()
                leaves -= parts[1:]
        return leaves

    def _is_approved_on_creation(self):
        """Return whether a new request needs no approval from anyone else than its creator.

        Its type needs no validation, or it is created by a time off officer for another employee.

        :rtype: bool
        """
        self.ensure_one()
        return self.validation_type == "no_validation" or (
            self.env.user.has_group("hr_holidays.group_hr_holidays_user")
            and (
                self.employee_id != self.env.user.employee_id
                or not self.employee_id.leave_manager_id
            )
        )

    def _process_auto_approve_activities(self):
        """Approve a new request automatically, or notify its approvers.

        The request is approved (as superuser) when :meth:`_is_approved_on_creation`. Otherwise,
        approval activities are scheduled for :meth:`_get_responsible_for_approval`.
        """

        # Everything that is done here must be done using sudo because we might
        # have different create and write rights
        # eg : holidays_user can create a leave request with validation_type = 'manager' for someone else
        # but they can only write on it if they are leave_manager_id
        self.ensure_one()
        holiday_sudo = self.sudo()
        holiday_sudo.add_follower(self.employee_id.id)
        if self.validation_type == 'manager':
            holiday_sudo.message_subscribe(partner_ids=self.employee_id.leave_manager_id.partner_id.ids)
        if self._is_approved_on_creation():
            # Automatic validation should be done in sudo, because user might not have the rights to do it by himself
            # skip_time_rules: bulk trigger below, once resource.calendar.leaves exist for all auto-approved leaves
            holiday_sudo.with_context(skip_time_rules=True).action_approve()
            holiday_sudo.message_subscribe(partner_ids=self._get_responsible_for_approval().partner_id.ids)
            holiday_sudo.message_post(body=self.env._("The time off has been automatically approved"), subtype_xmlid="mail.mt_comment")  # Message from OdooBot (sudo)
        elif not self.env.context.get('import_file'):
            holiday_sudo.activity_update()

    def write(self, vals):
        """Write on time off requests, keeping their resource leave in sync.

        Changing the state checks :meth:`_check_approval_update`. Leaving the ``'validate'``
        state removes the resource leave and reverses the time rule allocation credits; changing
        the dates or the type of a validated request amends its resource leave
        (:meth:`_amend_resource_leave_dates`). Users who are not officers cannot modify started
        or cancelled requests.
        """
        values = vals
        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user') or self.env.su
        if not is_officer and values.keys() - {'attachment_ids', 'supported_attachment_ids', 'message_main_attachment_id'}:
            if any(hol.date_from.date() < fields.Date.today() and not hol.employee_id._is_acting_approver('leave_manager_id')
                   and hol.state not in ('confirm', 'draft') for hol in self):
                raise UserError(_('You must have manager rights to modify/validate a time off that already begun'))
            if any(leave.state == 'cancel' for leave in self):
                raise UserError(_('Only a manager can modify a canceled leave.'))

        # A time off moved over versions with different working schedules is cut in one time
        # off per version, the first part being the time off itself
        if {'request_date_from', 'request_date_to', 'employee_id'} & values.keys() \
                and not self.env.context.get('skip_leave_version_check'):
            self -= self._split_across_versions_on_write(values)
            if not self:
                return True

        # If a leave changes state from validated unlink the corresponding resource calendar leave
        validated_leaves = self.filtered(lambda l: l.state == 'validate')
        state_invalidated = 'state' in values and values['state'] != 'validate'
        if validated_leaves and state_invalidated:
            validated_leaves._remove_resource_leave()
            # Preserve allocation reversal logic from existing codebase
            self.env['hr.time.rule']._reverse_allocation_credits('hr.leave', validated_leaves.ids)

        employee_id = values.get('employee_id', False)
        if values.get('state'):
            self._check_approval_update(values['state'])
            if any(holiday.validation_type == 'both' for holiday in self):
                if values.get('employee_id'):
                    employees = self.env['hr.employee'].browse(values.get('employee_id'))
                else:
                    employees = self.mapped('employee_id')
                self._check_double_validation_rules(employees, values['state'])

        skip_leave_version_check = False
        if {'date_from', 'date_to'} & values.keys():
            new_df = fields.Datetime.to_datetime(values.get('date_from'))
            new_dt = fields.Datetime.to_datetime(values.get('date_to'))
            skip_leave_version_check = all(
                r.date_from and r.date_to
                and (not new_df or new_df.date() >= r.date_from.date())
                and (not new_dt or new_dt.date() <= r.date_to.date())
                for r in self
            )

        write_self = self.with_context(skip_leave_version_check=True) if skip_leave_version_check else self
        result = super(HrLeave, write_self).write(values)

        # If the dates or the type of a validated leave were changed, amend the resource calendar leave
        amended_fields = {'date_from', 'date_to', 'request_date_from', 'request_date_to', 'request_hour_from', 'request_hour_to', 'work_entry_type_id'}
        resource_leave_amended = bool(amended_fields.intersection(values))
        if validated_leaves and resource_leave_amended and not state_invalidated:
            if not self.env.context.get('skip_create_resource_leave'):
                validated_leaves._amend_resource_leave_dates()

        if any(field in values for field in ['request_date_from', 'date_from', 'request_date_to', 'date_to', 'work_entry_type_id', 'employee_id', 'state']):
            if not values.get('state') or values.get('state') not in ('refuse', 'cancel'):
                # Preserve context check for date validation skip
                if not self.env.context.get('leave_skip_date_check'):
                    self.filtered(lambda leave: leave.work_entry_type_id.time_off_selectable)._check_validity()

        if not self.env.context.get('leave_fast_create'):
            for holiday in self:
                if employee_id:
                    holiday.add_follower(employee_id)

        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_if_correct_states(self):
        error_message = self.env._('Oops! %(state)s Time-Off requests can only be deleted by Administrators.')
        state_description_values = {elem[0]: elem[1] for elem in self._fields['state']._description_selection(self.env)}
        now = fields.Datetime.now().date()

        if not self.env.user.has_group('hr_holidays.group_hr_holidays_user'):
            for hol in self:
                if hol.state not in ['confirm', 'validate1', 'cancel']:
                    raise UserError(error_message % {'state': state_description_values.get(hol.state)})
                if hol.date_from.date() < now:
                    raise UserError(_("You can't delete a time off request that is in the past."))
        elif not self.env.user.has_group('hr_holidays.group_hr_holidays_manager'):
            for holiday in self.filtered(lambda holiday: holiday.state not in ['cancel', 'confirm']):
                error_message = self.env._('Oops! %(state)s Time-Off requests can only be deleted by Administrators.')
                raise UserError(error_message % {'state': state_description_values.get(holiday.state)})

    def unlink(self):
        """Delete requests, after reversing their time rule credits and removing their leaves."""
        self._prepare_leave_unlink()
        return super(HrLeave, self.with_context(leave_skip_date_check=True)).unlink()

    def _prepare_leave_unlink(self):
        """Undo the effects of the requests before their deletion.

        Reverses the time rule allocation credits, archives the meetings and removes the
        resource leaves.
        """
        self.env['hr.time.rule']._reverse_allocation_credits('hr.leave', self.ids)
        self.sudo()._post_leave_cancel()

    def _apply_record_output(self, rules, excess, deficit, active_iv=None):
        """Apply the result of the time rules on the requests.

        See :meth:`~odoo.addons.hr_holidays.models.hr_time_rule.HrTimeRule._apply_leave_output`.
        """
        rules._apply_leave_output(excess, deficit, active_iv=active_iv)

    def _get_pipeline_intervals_local(self, schedule):
        """Return the parts of the request that the time rules consider.

        Absences are clipped to the schedule: nights, breaks and days off within the request do
        not count toward the thresholds. Other types keep their whole span.

        :param Intervals schedule: schedule of the employee, naive local datetimes
        :return: list of ``(start, stop)`` naive datetimes in the employee's timezone
        :rtype: list
        """
        self.ensure_one()
        tz = ZoneInfo(self.employee_id.sudo()._get_tz())
        start = self.date_from.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        stop = self.date_to.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        if self.work_entry_type_id.count_as != 'absence':
            return [(start, stop)]
        raw_iv = Intervals([(start, stop, self.env['resource.calendar'])])
        clipped = raw_iv & schedule
        return [(s, e) for s, e, _ in clipped] if clipped else [(start, stop)]

    def _get_source_extra_fields_domain(self):
        """Only validated requests are time rule sources.

        :rtype: list
        """
        return [('state', '=', 'validate')]

    def _get_write_source_extra_source_fields(self):
        """Run the time rules again when the type or the state of a request changes.

        :rtype: set[str]
        """
        return {'work_entry_type_id', 'state'}

    def _get_time_rule_end_write_vals(self, end_utc, stop_local):
        """Return the values shortening a request to ``end_utc``.

        Writes ``date_to`` and the request fields; requests by day or half day are flagged
        ``is_time_rule_trimmed`` so that their end is not recomputed from the schedule.

        :param datetime end_utc: new end, naive UTC
        :param datetime stop_local: the same instant in the employee's timezone
        :rtype: dict
        """
        tz = ZoneInfo(self.employee_id._get_tz())
        start_local = self.date_from.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        vals = {
            'date_to': end_utc,
            'request_date_to': stop_local.date(),
            'request_hour_from': start_local.hour + start_local.minute / 60,
            'request_hour_to': stop_local.hour + stop_local.minute / 60,
        }
        if self.work_entry_type_request_unit in ('day', 'half_day'):
            vals['is_time_rule_trimmed'] = True
        return vals

    def _get_time_rule_deficit_occupied(self, employee_id, start_utc, period_end_utc):
        """Return the validated time off of the employee within a period.

        Deficit outputs are only placed outside these intervals.

        :param int employee_id: employee id
        :param datetime start_utc: naive UTC
        :param datetime period_end_utc: naive UTC
        :return: intervals of naive UTC datetimes
        :rtype: Intervals
        """
        dummy = self.env['resource.calendar']
        existing = self.env['hr.leave'].sudo().search([
            ('employee_id', '=', employee_id),
            ('date_from', '<', period_end_utc),
            ('date_to', '>', start_utc),
            ('state', '=', 'validate'),
        ])
        return Intervals([(l.date_from, l.date_to, dummy) for l in existing], keep_distinct=True)

    def _get_time_rule_output_vals(self, rule, df, dt, pp):
        """Return the creation values of an output time off.

        See :meth:`~odoo.addons.hr_holidays.models.hr_time_rule.HrTimeRule._get_output_leave_vals`.

        :rtype: dict
        """
        return rule._get_output_leave_vals(self.employee_id, rule, df, dt, self, accumulated_pp=pp)

    def _get_time_rule_remainder_vals(self, df, dt):
        """Return the creation values of a remainder: a validated time off linked to the source.

        :param datetime df: start, naive UTC
        :param datetime dt: end, naive UTC
        :rtype: dict
        """
        tz = ZoneInfo(self.employee_id._get_tz())
        df_local = df.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        dt_local = dt.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        return {
            'employee_id': self.employee_id.id,
            'date_from': df,
            'date_to': dt,
            'request_date_from': df_local.date(),
            'request_date_to': dt_local.date(),
            'request_hour_from': df_local.hour + df_local.minute / 60,
            'request_hour_to': dt_local.hour + dt_local.minute / 60,
            'source_leave_id': self.id,
            'resource_calendar_id': self.resource_calendar_id.id,
            'state': 'validate',
        }

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        if self.env.context.get('skip_copy_check'):
            return vals_list
        if all(leave.state in ['cancel', 'refuse'] for leave in self):  # No overlap constraint in these cases
            return vals_list
        # Those fields have to be passed explictly, because otherwise they will take the default value of today().
        # In that case, if there exists a leave for that employee that includes today, it will block the duplication.
        for leave, vals in zip(self, vals_list):
            if vals.get('request_date_hour_from') or vals.get('request_date_hour_to'):
                vals.update(leave._get_request_vals_from_date_hours(
                    fields.Datetime.to_datetime(vals.get('request_date_hour_from')),
                    fields.Datetime.to_datetime(vals.get('request_date_hour_to')),
                ))
        return vals_list


    ####################################################
    # Business methods
    ####################################################

    def _prepare_resource_leave_vals(self):
        """Return the values of the ``resource.calendar.leaves`` of a validated request.

        Hook to add values. The leave copies the type (``work_entry_type_id``, ``count_as``,
        ``elligible_for_accrual_rate``), the dates and the calendar of the request, and is linked
        to the employee's resource and to the request (``holiday_id``).

        :rtype: dict
        """
        self.ensure_one()
        return {
            'name': _("%s: Time Off", self.employee_id.name),
            'work_entry_type_id': self.work_entry_type_id.id,
            'count_as': self.work_entry_type_id.count_as,
            'elligible_for_accrual_rate': self.work_entry_type_id.elligible_for_accrual_rate,
            'resource_id': self.employee_id.resource_id.id,
            'calendar_id': self.resource_calendar_id.id,
            'holiday_id': self.id,
            'date_from': self.date_from,
            'date_to': self.date_to,
        }

    def _create_resource_leave(self):
        """Create the ``resource.calendar.leaves`` of the requests, replacing existing ones.

        Requests with an empty span get none. Called on validation.

        :return: the created leaves
        :rtype: resource.calendar.leaves
        """
        self.env['resource.calendar.leaves'].sudo().search([('holiday_id', 'in', self.ids)]).unlink()
        vals_list = [
            leave._prepare_resource_leave_vals()
            for leave in self.filtered(lambda l: l.date_from and l.date_to and l.date_from != l.date_to)
        ]
        return self.env['resource.calendar.leaves'].sudo().create(vals_list)

    def _remove_resource_leave(self):
        """Delete the ``resource.calendar.leaves`` of the requests (on refusal, cancellation, ...).
        """
        self.env.flush_all()  # mimic old behaviour of unlink
        leaves = self.env['resource.calendar.leaves'].search([('holiday_id', 'in', self.ids)])
        if self.has_access('write'):
            leaves = leaves.sudo()
        leaves.unlink()
        self.env.invalidate_all()

    def _amend_resource_leave_dates(self):
        """Update the resource leaves of validated requests whose dates or type changed.

        Rewrites them with :meth:`_prepare_resource_leave_vals`; requests without resource
        leave are ignored.
        """
        resource_leaves = self.env['resource.calendar.leaves'].sudo().search([
            ('holiday_id', 'in', self.ids),
        ])

        resource_leaves_by_holiday_id = {resource_leave.holiday_id: resource_leave for resource_leave in resource_leaves}

        for leave in self:
            resource_leave = resource_leaves_by_holiday_id.get(leave)
            if resource_leave:
                resource_leave.write(leave._prepare_resource_leave_vals())

    def _validate_leave_request(self):
        """Apply the effects of the validation of the requests.

        Creates the resource leaves (:meth:`_create_resource_leave`), the calendar events when
        the type has ``create_calendar_meeting``, and posts a message to the employee.
        """
        holidays = self.filtered("employee_id")
        holidays.sudo()._create_resource_leave()
        meeting_holidays = holidays.filtered(lambda l: l.work_entry_type_id.create_calendar_meeting and not (l.meeting_id and l.meeting_id.active))
        meetings = self.env['calendar.event']
        if meeting_holidays:
            Meeting = self.env['calendar.event']
            Meeting.check_access('create')
            meeting_values_for_user_id = meeting_holidays._prepare_holidays_meeting_values()
            Meeting = self.env['calendar.event']
            for user_id, meeting_values in meeting_values_for_user_id.items():
                meetings += Meeting.with_user(user_id or self.env.uid).sudo().with_context(clean_context({**self.env.context, **dict(
                                allowed_company_ids=[],
                                no_mail_to_attendees=True,
                                calendar_no_videocall=True,
                                active_model=self._name
                            )})).create(meeting_values)
        Holiday = self.env['hr.leave']
        for meeting in meetings:
            Holiday.browse(meeting.res_id).meeting_id = meeting

        for holiday in holidays:
            user_tz = ZoneInfo(holiday.tz)
            utc_tz = holiday.date_from.replace(tzinfo=UTC).astimezone(user_tz)
            notify_partner_ids = holiday.employee_id.user_id.partner_id.ids
            holiday.message_post(
                body=_(
                    'Your %(work_entry_type)s planned on %(date)s has been accepted',
                    work_entry_type=holiday.work_entry_type_id.display_name,
                    date=utc_tz.replace(tzinfo=None)
                ),
                partner_ids=notify_partner_ids)

    def _subtract_public_holidays(self, public_holidays):
        """Return the clock hours of the request minus the given public holidays.

        :param public_holidays: global ``resource.calendar.leaves``
        :rtype: float
        """
        self.ensure_one()
        public_holidays_intervals = Intervals([])
        if public_holidays:
            public_holidays_intervals = Intervals([(ph.date_from, ph.date_to, ph) for ph in public_holidays])
        leave_intervals = Intervals([(self.date_from, self.date_to, self)])
        real_leave_intervals = leave_intervals - public_holidays_intervals
        return sum_intervals(real_leave_intervals)

    def _prepare_holidays_meeting_values(self):
        result = defaultdict(list)
        for holiday in self:
            user = holiday.user_id
            meeting_name = _(
                "%(employee)s on Time Off : %(duration)s",
                employee=holiday.employee_id.name,
                duration=holiday.duration_display)
            allday_value = not holiday._is_half_day()
            if holiday.work_entry_type_request_unit == 'hour':
                allday_value = float_compare(holiday.number_of_days, 1.0, 1) >= 0

            if allday_value:
                leave_tz = ZoneInfo(holiday.tz) if holiday.tz else UTC
                start_value = holiday.date_from.replace(tzinfo=UTC).astimezone(leave_tz).replace(tzinfo=None)
                stop_value = holiday.date_to.replace(tzinfo=UTC).astimezone(leave_tz).replace(tzinfo=None)
            else:
                start_value = holiday.date_from
                stop_value = holiday.date_to

            meeting_values = {
                'name': meeting_name,
                'duration': self.env['calendar.event']._get_duration(start_value, stop_value),
                'description': holiday.notes,
                'user_id': user.id,
                'start': start_value,
                'stop': stop_value,
                'allday': allday_value,
                'privacy': 'confidential',
                'event_tz': user.tz,
                'meeting_activity_ids': [(5, 0, 0)],
                'res_id': holiday.id,
            }
            if holiday.count_as == 'working_time':
                meeting_values['show_as'] = 'free'
            # Add the partner_id (if exist) as an attendee
            partner_id = (user and user.partner_id) or (holiday.employee_id and holiday.employee_id.work_contact_id)
            if partner_id:
                meeting_values['partner_ids'] = [(4, partner_id.id)]
            result[user.id].append(meeting_values)
        return result

    def action_cancel(self):
        self.ensure_one()

        return {
            'name': _('Cancel Time Off'),
            'type': 'ir.actions.act_window',
            'target': 'new',
            'res_model': 'hr.holidays.cancel.leave',
            'view_mode': 'form',
            'views': [[False, 'form']],
            'context': {
                'default_leave_id': self.id,
                'dialog_size': "medium",
            }
        }

    def action_approve(self, check_state=True):
        """Approve the requests.

        A request goes to ``'validate'`` (see :meth:`_action_validate`) when the user can
        validate it, otherwise to ``'validate1'`` (first approval of a type validated twice)
        when the user can approve it. Time off officers can validate in one step.

        :param bool check_state: ``False`` to skip the rights check: types validated twice go
            to ``'validate1'``, others are validated
        :raise UserError: when the user can neither approve nor validate a request
        """
        current_employee = self.env.user.employee_id
        leave_to_validate, leave_to_approve, invalid_leaves = self.partitioned(
            lambda leave: (check_state and leave.can_validate) or (not check_state and leave.validation_type != "both"),
            lambda leave: (check_state and leave.can_approve) or (not check_state and leave.validation_type == 'both'),
        )
        if invalid_leaves:
            raise UserError(self.env._('You cannot approve this leave.'))
        leave_to_approve.write({'state': 'validate1', 'first_approver_id': current_employee.id})
        leave_to_validate._action_validate(check_state)
        if not self.env.context.get('leave_fast_create'):
            self.activity_update()
        return True

    def action_back_to_approval(self):
        """Reset to ``'confirm'`` the requests the user may reset; others are ignored."""
        self.filtered(lambda l: l.can_back_to_approve)._move_validate_leave_to_confirm()
        return True

    def _move_validate_leave_to_confirm(self):
        """Reset the requests to ``'confirm'``, removing their meetings and resource leaves."""
        self.write({'state': 'confirm'})
        self.activity_update()
        self._post_leave_cancel()

    def _get_leaves_without_duration(self):
        """Return the requests, to approve or approved, that count for nothing.

        They are the ones outside the versions (:meth:`_get_leaves_outside_versions`), once the
        versions changed but before the durations follow.

        :rtype: hr.leave
        """
        return self.filtered(
            lambda leave: not (leave.number_of_days or leave.number_of_hours)
            and not (leave.time_rule_id or leave.source_leave_id))

    def _reset_covered_by_versions(self):
        """Send back to approval the validated requests that a change of the versions gives a duration.

        To call on :meth:`_get_leaves_without_duration`, once the durations follow the versions
        (e.g. the contract is extended). A validated request is to approve when:

        - nobody approved it: outside the versions it was validated by the superuser on its creation
          (:meth:`create`), so it has no approver while its type needs an approval;
        - or the allocations do not cover it: they were not checked as it counted for nothing.
        """
        # superuser: the approval is asked again whoever changes the versions (an HR officer has no
        # right on the time off); leave_skip_date_check: a missing allocation is an issue for the
        # approval, it does not block the change of the contract
        leaves = self.with_user(SUPERUSER_ID).with_context(leave_skip_date_check=True).filtered(
            lambda leave: leave.state == 'validate' and (leave.number_of_days or leave.number_of_hours) and (
                (leave.validation_type != 'no_validation' and not (leave.first_approver_id or leave.second_approver_id))
                or leave._get_allocation_errors()
            ))
        if not leaves:
            return
        leaves._move_validate_leave_to_confirm()
        for leave in leaves:
            leave.message_post(
                body=self.env._("The contract of the employee now covers this time off: it has to be approved."),
                subtype_xmlid='mail.mt_note',
            )

    def _get_leaves_on_public_holiday(self):
        """Return the absences of zero duration, which cannot be validated.

        Such a request covers no working time (e.g. a public holiday). Some types (sick leave,
        maternity, work accident codes) are accepted anyway.

        :rtype: hr.leave
        """
        bypass_work_entry_types = [
            '013.00',  # Sick Time Off
            '128.00',  # Maternity Time Off
            '123.00',  # Long Term Sick
            '010.00',  # Incapacity for work with guaranteed salary - 1st week
            '082.00',  # Incapacity for work with guaranteed salary system for workers - 2nd week
            '072.01',  # Incapacity for work with guaranteed salary system for workers - 2nd week (Short Term Employee)
            '072.00',  # Incapacity for work with salary supplement for workers - after the 2nd week CCT 12bis/13bis
            '121.00',  # Days of illness with less than 1 month of seniority
            '122.00',  # days of illness after 30th day
            '126.00',  # Days of illness (Not paid)
            '009.00',  # Work accident or occupational illness with normal daily pay at 100% for the first week
            '070.00',  # Work accident or occupational illness with employer supplement from the 2nd week of CCT 12bis/13bis
            '082.01',  # Work accident or occupational illness with employer supplement from the 2nd week of CCT 12bis/13bis (Short Term Employee)
            '110.00',  # Work Accident (Unpaid)
            '086.00',  # Public holiday during temporary unemployment - no onss
            '006.11',  # Public holiday during temporary unemployment - with onss
        ]
        leaves = self.filtered(
            lambda l: l.employee_id and not l.number_of_days and not l.number_of_hours and l.work_entry_type_id.count_as == 'absence' and l.work_entry_type_id.code not in bypass_work_entry_types)
        # outside the versions, nothing is counted: the request is only shown
        return leaves - leaves._get_leaves_outside_versions()

    def _get_split_hour_vals(self, date_from=None, date_to=None):
        """Return the hours of a part of a request in hours, see :meth:`_get_split_part_vals`.

        The part whose first (or last) day changes takes the first (or last) hour of the
        schedule on that day.

        :rtype: dict
        """
        self.ensure_one()
        if self.work_entry_type_request_unit != 'hour':
            return {}
        vals = {'request_duration': 'specific'}
        # without hours the request lasts whole days: so do its parts, on both sides
        whole_days = not self.request_hour_from and not self.request_hour_to
        if date_from and (whole_days or date_from != self.request_date_from):
            vals['request_hour_from'] = self.employee_id.sudo()._get_hours_for_date(date_from)[0]
        if date_to and (whole_days or date_to != self.request_date_to):
            vals['request_hour_to'] = self.employee_id.sudo()._get_hours_for_date(date_to)[1]
        return vals

    def _get_split_part_vals(self, request_date_from, request_date_to):
        """Return the request values of the part of the request between two days.

        A part of a request in hours keeps the hours of the request where it still starts or
        ends with it. Where it is cut, it takes the first and last hours of the schedule on that
        day. A request in days is whole.

        :param datetime.date request_date_from: first day of the part
        :param datetime.date request_date_to: last day of the part
        :rtype: dict
        """
        self.ensure_one()
        return {
            'request_date_from': request_date_from,
            'request_date_to': request_date_to,
            # a half day is a time off of its own: a part of several days is whole, a part that is
            # the request itself stays as it is
            'request_duration': (
                self.request_duration
                if (request_date_from, request_date_to) == (self.request_date_from, self.request_date_to)
                else 'full'
            ),
            **self._get_split_hour_vals(request_date_from, request_date_to),
        }

    def _get_version_split_vals(self, versions):
        """Return the request values of the parts of the request, in the versions and outside them.

        The request is cut on the periods of the versions, whatever their schedules, see
        :meth:`_get_split_part_vals` for the bounds of the parts. The days of the request that are
        in no version of the employee (before the first one, between a contract end and a later
        version, after the end of the last one) make parts of their own, without version: the
        employee is not working then, nothing is counted for them, see
        :meth:`_get_leaves_outside_versions`.

        :param versions: ``hr.version`` records overlapping the request, see
            :meth:`_get_overlapping_versions`
        :return: ``[(version, request values of the part)]`` in the order of the dates, the
            version of a part outside the versions is empty
        :rtype: list
        """
        self.ensure_one()
        bounds = self._get_version_bounds(versions)
        parts = []
        next_day = self.request_date_from
        for version in versions:
            date_start, date_end = bounds[version.id]
            if date_start > next_day:
                parts.append((self.env['hr.version'], self._get_split_part_vals(next_day, date_start - timedelta(days=1))))
                next_day = date_start
            part_end = min(self.request_date_to, date_end) if date_end else self.request_date_to
            parts.append((version, self._get_split_part_vals(next_day, part_end)))
            next_day = part_end + timedelta(days=1)
        if next_day <= self.request_date_to:
            parts.append((self.env['hr.version'], self._get_split_part_vals(next_day, self.request_date_to)))
        return parts

    @api.model
    def _get_request_across_versions(self, vals):
        """Return the versions a request goes over, when it is not inside a single version.

        :param dict vals: creation values of a request
        :return: ``(request, versions)``: a new record holding the request and the versions it
            goes over, sorted by start (empty when no version covers a day of the request);
            ``request`` is empty when there is nothing to check (no employee or dates, time rule
            output) or when the request is inside a single version
        :rtype: tuple
        """
        employee_id = vals.get('employee_id') or self.env.context.get('default_employee_id')
        if not (employee_id and vals.get('request_date_from') and vals.get('request_date_to')) \
                or vals.get('time_rule_id') or vals.get('source_leave_id'):
            return self.browse(), self.env['hr.version']
        request = self.new({
            'employee_id': employee_id,
            **{
                fname: vals[fname]
                for fname in ('work_entry_type_id', 'request_date_from', 'request_date_to',
                              'request_duration', 'request_hour_from', 'request_hour_to')
                if vals.get(fname)
            },
        })
        versions = request._get_overlapping_versions()
        if len(versions) == 1:
            date_start, date_end = self._get_version_bounds(versions)[versions.id]
            if date_start <= request.request_date_from and (not date_end or date_end >= request.request_date_to):
                return self.browse(), versions
        return request, versions

    @api.model
    def _get_contract_periods(self, versions):
        """Return the contracts the versions belong to, as ``(contract_date_start, contract_date_end)``.

        The versions without contract are not in a contract.
        """
        # sudo: ordinary employees cannot read the contract dates, only dates leave it
        return sorted({
            (version.contract_date_start, version.contract_date_end)
            for version in versions.sudo()
            if version.contract_date_start
        })

    def _check_one_contract(self, versions):
        """Raise if the versions are not all in the same contract.

        :param versions: ``hr.version`` records overlapping the request, see
            :meth:`_get_overlapping_versions`
        :raise ValidationError: if the request goes over several contracts
        """
        self.ensure_one()
        contracts = self._get_contract_periods(versions)
        if len(contracts) > 1:
            raise ValidationError(self.env._(
                "A time off cannot be taken across several contracts of %(employee)s, "
                "please request one time off per contract.\nContracts: %(contracts)s",
                employee=self.employee_id.name,
                contracts=', '.join(
                    f"{format_date(self.env, date_start)} - "
                    f"{format_date(self.env, date_end) if date_end else self.env._('no end')}"
                    for date_start, date_end in contracts
                ),
            ))

    @api.model
    def _get_version_parts_vals(self, vals):
        """Return the creation values of a request, cut in one part per version.

        A request over several versions, or partly outside them, is cut on the periods of the
        versions, see :meth:`_get_version_split_vals`: each part has its own working schedule and
        its own approval. The days outside the versions are parts of their own, that count for
        nothing. A request over several contracts is refused.

        A request with no day in any version is refused, as nobody can take time off while not
        working: it is only accepted by an import made by a time off officer (context key
        ``import_file``, the time off of employees imported with a start date later than their time
        off history) and in a request for several employees at once (``multi_leave_request``,
        dropped by ``create``). Such a request is left as it is and counts for nothing, see
        :meth:`_get_leaves_outside_versions`.

        .. warning::
            The context keys ``import_file`` and ``multi_leave_request`` are given by the client
            (an RPC call can send them): they are a guard against mistakes, not a security
            boundary. Using them only gets a time off that counts for nothing.

        .. note::
            The context key ``skip_leave_version_check`` skips all of this (no cut, no refusal, no
            ``_check_contracts``, no preview of the sum of the parts). It is for the cuts of an
            existing request (:meth:`_split_leaves`, the localizations' splits) and the time rule
            outputs, whose dates are already right.

        :param dict vals: creation values of a request
        :return: the values of the parts, ``[vals]`` when the request is not cut
        :rtype: list
        :raise ValidationError: if the request goes over several contracts, or has no day in any
            version of the employee (outside an import by a time off officer)
        """
        request, versions = self._get_request_across_versions(vals)
        if not request:
            return [vals]
        if not versions:
            is_officer = self.env.su or self.env.user.has_group('hr_holidays.group_hr_holidays_user')
            if self.env.context.get('multi_leave_request') or (is_officer and self.env.context.get('import_file')):
                return [vals]
            request._raise_no_version()
        request._check_one_contract(versions)
        return request._get_parts_vals_on_versions(vals, versions) or [vals]

    def _raise_no_version(self):
        """Refuse a request with no day in any version of its employee."""
        self.ensure_one()
        raise ValidationError(self.env._(
            "%(employee)s has no employee record covering the period from %(date_from)s to %(date_to)s: "
            "time off cannot be taken while the employee is not working.",
            employee=self.employee_id.name,
            date_from=format_date(self.env, self.request_date_from),
            date_to=format_date(self.env, self.request_date_to),
        ))

    def _get_parts_vals_on_versions(self, vals, versions):
        """Return the creation values of the parts of a request cut on its versions.

        A part of a version with nothing to take off (an absence without working time, for
        instance a weekend) is dropped. The first part is the first one in a version, the ones
        outside the versions follow: it is the one ``create`` returns and the one a request moved
        over versions keeps.

        :param dict vals: creation values of the request
        :param versions: ``hr.version`` records overlapping the request, see
            :meth:`_get_overlapping_versions`
        :return: the values of the parts, empty when none is left (the request is then left as it is)
        :rtype: list
        """
        self.ensure_one()
        work_entry_type = self.env['hr.work.entry.type'].browse(vals.get('work_entry_type_id'))
        parts_vals = []
        in_version = []
        for version, period_vals in self._get_version_split_vals(versions):
            # the employee may come from the context: the part is timed with its schedule
            part_vals = self._prepare_split_leave_vals(
                {**vals, 'employee_id': self.employee_id.id, **period_vals})
            # the days outside the versions are kept, they are shown with no duration
            if not part_vals or (
                version
                and work_entry_type.count_as == 'absence'
                and float_is_zero(part_vals.get('number_of_hours', 0), precision_digits=3)
            ):
                continue
            parts_vals.append(part_vals)
            in_version.append(bool(version))
        if True in in_version:
            parts_vals.insert(0, parts_vals.pop(in_version.index(True)))
        return parts_vals

    def _post_version_split_note(self):
        """Post on each part of a request cut by versions a note listing the other parts.

        :param self: the parts of one request
        """
        for part in self:
            part.message_post(
                body=self.env._(
                    "This time off is one part of a request across several working schedules. Other parts: %(parts)s",
                    parts=Markup(', ').join(other._get_html_link() for other in self - part),
                ),
                message_type='comment',
                subtype_xmlid='mail.mt_note',
            )

    def _split_across_versions_on_write(self, values):
        """Cut the requests that ``values`` move over versions with different schedules.

        Each one keeps the part of the first version, written with ``values``; the other parts
        are created as new requests (their own approval), see :meth:`_get_version_parts_vals`.
        The parts are checked as the requests are written and created, an error cancels the whole
        change.

        :param dict values: values written on ``self``
        :return: the requests that were written (cut or not) with ``values``
        :rtype: hr.leave
        """
        split_leaves = self.browse()
        # the datetimes of the views are derived from the request, and their inverse would move the
        # request back over the versions: only the request fields are written
        values = {k: v for k, v in values.items() if k not in ('request_date_hour_from', 'request_date_hour_to')}
        for leave in self.filtered(lambda record: record.employee_id and not record.time_rule_id and not record.source_leave_id):
            # cheap check first: most of the requests stay in one version
            moved_vals = {
                'employee_id': values.get('employee_id') or leave.employee_id.id,
                'work_entry_type_id': values.get('work_entry_type_id') or leave.work_entry_type_id.id,
                **{
                    fname: values.get(fname) or leave[fname]
                    for fname in ('request_date_from', 'request_date_to', 'request_duration')
                },
            }
            if not self._get_request_across_versions(moved_vals)[0]:
                continue
            # the fields the user cannot read (private_name, the ones of other modules) are not
            # copied: the description goes through its public field, name
            unreadable = {
                fname: False
                for fname, field in leave._fields.items()
                if field.copy and not leave._has_field_access(field, 'read')
            }
            base_vals = leave.with_context(skip_copy_check=True).copy_data({**values, **unreadable})[0]
            for fname in unreadable:
                del base_vals[fname]
            base_vals['name'] = leave.name
            first_vals, *other_vals = self._get_version_parts_vals(base_vals)
            # the parts are in one version each: neither the write nor the creation cut them again
            leave.with_context(skip_leave_version_check=True).write(
                {**values, **{fname: first_vals[fname] for fname in SPLIT_PART_FIELDS if fname in first_vals}})
            if other_vals:
                # the other parts are timed now that the request is shortened, not on the new records
                for vals in other_vals:
                    vals.pop('number_of_days', None)
                    vals.pop('number_of_hours', None)
                (leave | self.with_context(skip_leave_version_check=True).create(other_vals))._post_version_split_note()
            split_leaves |= leave
        return split_leaves

    @api.model
    def _prepare_split_leave_vals(self, base_vals, compute_duration=True):
        """Return the creation values of a part of a request, without creating it.

        The part is built on a new record to compute its dates, and its duration, with the
        schedule it will have.

        :param dict base_vals: values of the part, for instance the ones copied from a request
            (``copy_data``) or given to ``create``, with the dates and the state of the part
        :param bool compute_duration: ``False`` to let the creation compute the duration, for
            a part created after the request it is cut from was shortened (its resource leave
            would still be counted as an absence of the part on a new record)
        :return: the values, or an empty dict when the part has no working time
        :rtype: dict
        """
        # the part is in one version, or outside of them: its duration is not the sum of parts
        new_leave = self.with_context(skip_leave_version_check=True).new(base_vals)
        new_leave._compute_date_from_to()
        if compute_duration:
            new_leave._compute_duration()
        if new_leave.date_from < new_leave.date_to:
            return new_leave._convert_to_write(new_leave._cache)
        return {}

    @api.model
    def _create_split_leaves(self, vals_list):
        """Create the parts of split requests, see :meth:`_prepare_split_leave_vals`.

        The creation skips the tracking, the activities, the approval and the time rules (context
        key ``leave_fast_create``): the parts keep the state they are given, and the validated
        ones get their resource leave from ``create``. The parts are cuts of an existing
        request: they are not cut again on the versions, nor refused for days outside them (the
        part after the departure of an employee, for instance).

        :rtype: hr.leave
        """
        return self.with_context(
            tracking_disable=True,
            mail_activity_automation_skip=True,
            leave_fast_create=True,
            leave_skip_state_check=True,
            skip_leave_version_check=True,
        ).create(vals_list)

    def _split_leaves(self, split_date_from, split_date_to=False):
        """Cut the requests out of a period, keeping the parts before and after it.

        ``[request_date_from, request_date_to]`` becomes
        ``[request_date_from, split_date_from - 1 day]`` and
        ``[split_date_to, request_date_to]``; parts without working time are dropped. The
        request keeps the first part (or the only one), a copy in the same state is created for
        the other one. Used when an employee leaves the company.

        :param datetime.date split_date_from: first day removed
        :param datetime.date split_date_to: first day kept after the cut; defaults to
            ``split_date_from``, which cuts the request in two without removing anything
        :return: the created requests
        :rtype: hr.leave
        """
        new_leaves_vals = []
        if not split_date_to:
            split_date_to = split_date_from

        # Only leaves that span a period outside of the split interval need
        # to be split.
        multi_day_leaves = self.filtered(lambda l: l.request_date_from < split_date_from or l.request_date_to >= split_date_to)
        for leave in multi_day_leaves:
            parts_vals = []
            # both parts are whole where they are cut
            if leave.request_date_from < split_date_from:
                date_to = split_date_from + timedelta(days=-1)
                parts_vals.append({
                    **leave._get_split_part_vals(leave.request_date_from, date_to),
                    'state': leave.state,
                })

            # Do the same for the new leave after the split
            if leave.request_date_to >= split_date_to:
                parts_vals.append({
                    **leave._get_split_part_vals(split_date_to, leave.request_date_to),
                    'state': leave.state,
                    'first_approver_id': leave.first_approver_id.id,
                    'second_approver_id': leave.second_approver_id.id,
                })

            # For those two new leaves, only create them if they actually have a non-zero duration.
            target_leave_vals = [
                part_vals
                for part_vals in (
                    self._prepare_split_leave_vals(
                        leave.with_context(skip_copy_check=True).copy_data(vals)[0], compute_duration=False)
                    for vals in parts_vals
                )
                if part_vals
            ]

            if target_leave_vals:
                vals = target_leave_vals.pop(0)
                # a cut of an existing request: not cut again on the versions, nor refused
                leave.with_context(leave_skip_state_check=True, skip_leave_version_check=True).write({
                    # date_from/date_to too, so this part is not left waiting for a recompute
                    fname: vals[fname]
                    for fname in SPLIT_PART_FIELDS
                    if fname in vals
                })
                if target_leave_vals:
                    new_leaves_vals.extend(target_leave_vals)

        if not new_leaves_vals:
            return self.env['hr.leave']

        # TODO To check: leave_fast_create skips the creation of resource calendar leaves.
        return self._create_split_leaves(new_leaves_vals)

    def _action_validate(self, check_state=True):
        """Validate the requests (state ``'validate'``).

        Sets the approvers, creates the resource leaves and meetings
        (:meth:`_validate_leave_request`), closes the activities and runs the time rules.

        :param bool check_state: check that the user can validate the requests
        :raise UserError: when the user cannot validate a request
        :raise ValidationError: when an absence covers no working time, see
            :meth:`_get_leaves_on_public_holiday`
        """
        if not self:
            return True
        current_employee = self.env.user.employee_id
        leaves = self._get_leaves_on_public_holiday()
        if check_state and any(not holiday.can_validate for holiday in self):
            raise UserError(_('You can\'t validate this leave.'))
        if leaves:
            raise ValidationError(_('The following employees are not supposed to work during that period:\n %s') % ','.join(leaves.mapped('employee_id.name')))

        # skip_time_rules: resource.calendar.leaves doesn't exist yet so recompute after _validate_leave_request
        self.with_context(skip_time_rules=True).write({'state': 'validate'})

        leaves_second_approver, leaves_first_approver = self.partitioned(lambda leave: leave.validation_type == 'both')

        leaves_second_approver.write({'second_approver_id': current_employee.id})
        leaves_first_approver.write({'first_approver_id': current_employee.id})

        self._validate_leave_request()
        if not self.env.context.get('leave_fast_create'):
            self.filtered(lambda holiday: holiday.validation_type != 'no_validation').activity_update()

        if not self.env.context.get('skip_time_rules'):
            self._trigger_time_rules()

        return True

    def action_refuse(self):
        """Refuse requests to approve or approved: the resource leaves and meetings are removed.

        :raise UserError: when a request is not ``'confirm'``, ``'validate1'`` or ``'validate'``
        """
        current_employee = self.env.user.employee_id
        if any(holiday.state not in ['confirm', 'validate', 'validate1'] for holiday in self):
            raise UserError(_('Time off request must be confirmed or validated in order to refuse it.'))

        self._notify_manager()
        validated_holidays = self.filtered(lambda hol: hol.state == 'validate1')
        validated_holidays.with_context(skip_time_rules=True).write({'state': 'refuse', 'first_approver_id': current_employee.id})
        (self - validated_holidays).with_context(skip_time_rules=True).write({'state': 'refuse', 'second_approver_id': current_employee.id})
        # Delete the meeting
        self.mapped('meeting_id').write({'active': False})
        # Post a second message, more verbose than the tracking message
        for holiday in self:
            if holiday.employee_id.user_id:
                holiday.message_post(
                    body=_('Your %(work_entry_type)s planned on %(date)s has been refused', work_entry_type=holiday.work_entry_type_id.display_name, date=holiday.date_from),
                    partner_ids=holiday.employee_id.user_id.partner_id.ids)

        self.activity_update()
        return True

    def _notify_manager(self):
        """Notify the time off approver of the employee when a request it approved is refused."""
        leaves = self.filtered(lambda hol: (hol.validation_type == 'both' and hol.state in ['validate1', 'validate']) or (hol.validation_type == 'manager' and hol.state == 'validate'))
        model_description = self.env['ir.model']._get('hr.leave').name
        for holiday in leaves:
            responsible = holiday.employee_id.leave_manager_id.partner_id.ids
            if responsible:
                holiday.sudo().with_context(
                    email_notification_force_header=True,
                    email_notification_force_footer=True,
                ).message_notify(
                    partner_ids=responsible,
                    model_description=model_description,
                    subject=_('Refused Time Off'),
                    body=_(
                        '%(holiday_name)s has been refused.',
                        holiday_name=holiday.display_name,
                    ),
                    email_layout_xmlid="mail.mail_notification_layout",
                    subtitles=[holiday.display_name],
                )

    def _action_user_cancel(self, reason=None):
        """Cancel a request on behalf of its employee, see :meth:`_force_cancel`.

        :param str reason: reason posted on the request
        :raise ValidationError: when the user cannot cancel the request (``can_cancel``)
        """
        self.ensure_one()
        if not self.can_cancel:
            raise ValidationError(_('This time off cannot be cancelled.'))

        self._force_cancel(reason, 'mail.mt_note')

    def _force_cancel(self, reason=None, msg_subtype='mail.mt_comment', notify_responsibles=True):
        """Cancel the requests without checking the rights.

        The state becomes ``'cancel'``, the meetings and resource leaves are removed. With a
        reason, it is posted on each request and the approvers who already approved it are
        notified.

        :param str reason: reason of the cancellation
        :param str msg_subtype: xmlid of the subtype of the posted message
        :param bool notify_responsibles: notify the approvers
        """
        leaves = self.browse() if self.env.context.get('force_delete') else self
        if reason:
            model_description = self.env['ir.model']._get('hr.leave').display_name
            for leave in leaves:
                body = self.env._(
                    "The time off request has been cancelled for the following reason:%(reason)s",
                    reason=Markup("<p>{reason}</p>").format(reason=reason)
                )
                leave.message_post(
                    body=body,
                    subtype_xmlid=msg_subtype
                )

                if not notify_responsibles:
                    continue

                responsibles = self.env['res.partner']
                employee_sudo = leave.employee_id.sudo()
                # manager
                if (leave.work_entry_type_id.leave_validation_type == 'manager' and leave.state == 'validate') or (leave.work_entry_type_id.leave_validation_type == 'both' and leave.state == 'validate1'):
                    responsibles = employee_sudo.leave_manager_id.partner_id
                # officer
                elif leave.work_entry_type_id.leave_validation_type == 'hr' and leave.state == 'validate':
                    responsibles = employee_sudo.hr_responsible_id.partner_id
                # both
                elif leave.work_entry_type_id.leave_validation_type == 'both' and leave.state == 'validate':
                    responsibles = employee_sudo.leave_manager_id.partner_id
                    responsibles |= employee_sudo.hr_responsible_id.partner_id

                if responsibles:
                    body = self.env._(
                        "%(leave_name)s has been cancelled for the following reason: %(reason)s",
                        leave_name=leave.display_name,
                        reason=Markup("<blockquote>{reason}</blockquote>").format(reason=reason),
                    )
                    leave.with_context(
                        email_notification_force_header=True,
                        email_notification_force_footer=True,
                    ).message_notify(
                        partner_ids=responsibles.ids,
                        model_description=model_description,
                        subject=self.env._('Cancelled Time Off'),
                        body=body,
                        email_layout_xmlid="mail.mail_notification_layout",
                        subtitles=[leave.display_name],
                    )
        leaves_sudo = self.sudo()
        leaves_sudo.state = "cancel"
        leaves_sudo.activity_update()
        leaves_sudo._post_leave_cancel()

    def _post_leave_cancel(self):
        """Archive the meetings and remove the resource leaves of the requests."""
        self.meeting_id.active = False
        self._remove_resource_leave()

    def action_documents(self):
        domain = [('id', 'in', self.attachment_ids.ids)]
        return {
            'name': _("Supporting Documents"),
            'type': 'ir.actions.act_window',
            'res_model': 'ir.attachment',
            'context': {'create': False},
            'view_mode': 'kanban',
            'domain': domain
        }

    def _get_next_states_by_state(self):
        """Return the states the current user can move the request to, from each state.

        Officers can move between all states (and to ``'validate1'`` for types validated twice),
        time off approvers of the employee can approve and refuse depending on the validation
        type, and employees can cancel their own requests, unless started.

        :return: ``{state: set(next_states)}``
        :rtype: dict
        """
        self.ensure_one()
        state_result = {
            'confirm': set(),
            'validate1': set(),
            'validate': set(),
            'refuse': set(),
            'cancel': set()
        }
        validation_type = self.validation_type

        user_employees = self.env.user.employee_ids
        is_own_leave = self.employee_id in user_employees
        is_in_past = self.date_from and self.date_from.date() < fields.Date.context_today(self)

        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user')
        is_time_off_manager = self.employee_id._is_acting_approver('leave_manager_id')

        if is_own_leave and (not is_in_past or is_officer):
            state_result['validate1'].add('cancel')
            state_result['validate'].add('cancel')
            state_result['refuse'].add('cancel')

        if is_officer:
            if validation_type == 'both':
                state_result['confirm'].add('validate1')
                state_result['refuse'].add('validate1')
                state_result['cancel'].add('validate1')
            state_result['confirm'].update({'validate', 'refuse'})
            state_result['validate1'].update({'confirm', 'validate', 'refuse'})
            state_result['validate'].update({'confirm', 'refuse'})
            state_result['refuse'].update({'confirm', 'validate'})
            state_result['cancel'].update({'confirm', 'validate', 'refuse'})
        elif is_time_off_manager:
            if validation_type != 'hr':
                state_result['confirm'].add('refuse')
                state_result['validate'].add('refuse')
            if validation_type == 'both':
                state_result['confirm'].add('validate1')
                state_result['validate1'].add('refuse')
            elif validation_type == 'manager':
                state_result['confirm'].add('validate')
                state_result['refuse'].add('validate')

        return state_result

    def _check_approval_update(self, state, raise_if_not_possible=True):
        """Check that the current user can move the requests to ``state``.

        Based on :meth:`_get_next_states_by_state`; the superuser can do everything.

        :param str state: target state
        :param bool raise_if_not_possible: raise instead of returning ``False``
        :rtype: bool
        :raise UserError: when not possible and ``raise_if_not_possible``
        """
        if self.env.su:
            return True

        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user')

        for holiday in self:
            is_time_off_manager = holiday.employee_id._is_acting_approver('leave_manager_id')
            dict_all_possible_state = holiday._get_next_states_by_state()
            validation_type = holiday.validation_type
            error_message = ""
            # Standard Check
            if holiday.state == state:
                error_message = self.env._('You can\'t do the same action twice.')
            elif state == 'validate1' and validation_type != 'both':
                error_message = self.env._('Not possible state. State Approve is only used for leave needed 2 approvals')
            elif holiday.state == 'cancel':
                error_message = self.env._('A cancelled leave cannot be modified.')
            elif state not in dict_all_possible_state.get(holiday.state, {}):
                if state == 'cancel':
                    error_message = self.env._('You can only cancel your own leave. You can cancel a leave only if this leave \
    is approved, validated or refused.')
                elif state == 'confirm':
                    error_message = self.env._('You can\'t reset a leave. Cancel/delete this one and create an other')
                elif state == 'validate1':
                    if not is_time_off_manager:
                        error_message = self.env._('Only a Time Off Officer/Manager can approve a leave.')
                    else:
                        error_message = self.env._('You can\'t approve a validated leave.')
                elif state == "validate":
                    if not is_time_off_manager:
                        error_message = self.env._('Only a Time Off Officer/Manager can validate a leave.')
                    elif holiday.state == "refuse":
                        error_message = self.env._('You can\'t approve this refused leave.')
                    else:
                        error_message = self.env._('You can only validate a leave with validation by Time Off Manager.')
                elif state == "refuse":
                    if not is_time_off_manager:
                        error_message = self.env._('Only a Time Off Officer/Manager can refuse a leave.')
                    else:
                        error_message = self.env._('You can\'t refuse a leave with validation by Time Off Officer.')
            elif state != "cancel":
                try:
                    holiday.check_access('write')
                except UserError as e:
                    if raise_if_not_possible:
                        raise UserError(e)
                    return False
                else:
                    continue
            if error_message:
                if raise_if_not_possible:
                    raise UserError(error_message)
                return False
        return True

    @api.model
    def open_pending_requests(self):
        user_employee = self.env.user.employee_id
        employee = self.env['hr.employee']._get_contextual_employee()
        context = {'search_default_approve': True, 'search_default_second_approval': True}
        domain = []
        if employee != user_employee:
            view_name = 'hr_holidays.hr_leave_allocation_view_tree'
            context.update({'search_default_employee_id': employee.id})
        else:
            view_name = 'hr_holidays.hr_leave_allocation_view_tree_my'
            domain = [('employee_id', '=', employee.id)]
        return {
            'name': self.env._('Allocation Requests'),
            'type': 'ir.actions.act_window',
            'res_model': 'hr.leave.allocation',
            'views': [(self.env.ref(view_name).id, 'list'), (False, 'form')],
            'domain': domain,
            'context': context,
        }
    # ------------------------------------------------------------
    # Activity methods
    # ------------------------------------------------------------

    def _get_responsible_for_approval(self):
        """Return the user who must approve the request in its current state.

        For the approval by the time off approver (``'manager'``, or ``'both'`` in
        ``'confirm'``): the employee's ``leave_manager_id``, else the manager's user, else the
        HR responsible. For the approval by HR (``'hr'``, or ``'both'`` in ``'validate1'``): the
        employee's ``hr_responsible_id``.

        :rtype: res.users
        """
        self.ensure_one()

        responsible = self.env['res.users']
        if self.validation_type == 'manager' or (self.validation_type == 'both' and self.state == 'confirm'):
            if self.employee_id.leave_manager_id:
                responsible = self.employee_id.leave_manager_id
            elif self.employee_id.parent_id.user_id:
                responsible = self.employee_id.parent_id.user_id
            elif self.employee_id.hr_responsible_id:
                responsible = self.employee_id.hr_responsible_id
        elif self.validation_type == 'hr' or (self.validation_type == 'both' and self.state == 'validate1'):
            if self.employee_id.hr_responsible_id:
                responsible = self.employee_id.hr_responsible_id
        return responsible

    def _get_to_clean_activities(self):
        return ['hr_holidays.mail_act_leave_approval', 'hr_holidays.mail_act_leave_second_approval']

    def activity_update(self):
        """Schedule or close the approval activities according to the state of the requests."""
        if not self or self.env.context.get('mail_activity_automation_skip'):
            return

        to_clean, to_do, to_do_confirm_activity = self.env['hr.leave'], self.env['hr.leave'], self.env['hr.leave']
        activity_vals = []
        today = fields.Date.context_today(self)
        model_id = self.env['ir.model']._get_id('hr.leave')
        confirm_activity = self.env.ref('hr_holidays.mail_act_leave_approval')
        approval_activity = self.env.ref('hr_holidays.mail_act_leave_second_approval')
        for holiday in self:
            if holiday.state in ['confirm', 'validate1']:
                if holiday.work_entry_type_id.leave_validation_type != 'no_validation':
                    if holiday.state == 'confirm':
                        activity_type = confirm_activity
                        note = _(
                            'New %(work_entry_type)s Request created by %(user)s',
                            work_entry_type=holiday.work_entry_type_id.name,
                            user=holiday.create_uid.name,
                        )
                    else:
                        activity_type = approval_activity
                        note = _(
                            'Second approval request for %(work_entry_type)s',
                            work_entry_type=holiday.work_entry_type_id.name,
                        )
                        to_do_confirm_activity += holiday
                    user_ids = holiday.sudo()._get_responsible_for_approval().ids
                    for user_id in user_ids:
                        date_deadline = (
                            (holiday.date_from -
                             relativedelta(**{activity_type.delay_unit or 'days': activity_type.delay_count or 0})).date()
                            if holiday.date_from else today)
                        if date_deadline < today:
                            date_deadline = today
                        activity_vals.append({
                            'activity_type_id': activity_type.id,
                            'automated': True,
                            'date_deadline': date_deadline,
                            'note': note,
                            'user_id': user_id,
                            'res_id': holiday.id,
                            'res_model_id': model_id,
                        })
            elif holiday.state == 'validate':
                to_do |= holiday
            elif holiday.state in ['refuse', 'cancel']:
                to_clean |= holiday
        if to_clean:
            to_clean.activity_unlink(self._get_to_clean_activities(), only_automated=False)
        if to_do_confirm_activity:
            to_do_confirm_activity.activity_feedback(['hr_holidays.mail_act_leave_approval'])
        if to_do:
            to_do.activity_feedback(['hr_holidays.mail_act_leave_approval', 'hr_holidays.mail_act_leave_second_approval'])
        self.env['mail.activity'].with_context(short_name=False, mail_activity_quick_update=True).create(activity_vals)
        if activity_vals:
            self._notify_leave_request()

    ####################################################
    # Messaging methods
    ####################################################

    def _notify_change(self, message, subtype_xmlid='mail.mt_note'):
        """Post ``message`` on the requests and notify their employee.

        :param str message: message to post
        :param str subtype_xmlid: subtype of the posted message
        """
        for leave in self:
            leave.message_post(body=message, subtype_xmlid=subtype_xmlid)

            recipient = None
            if leave.user_id:
                recipient = leave.user_id.partner_id.id
            elif leave.employee_id:
                recipient = leave.employee_id.work_contact_id.id

            if recipient:
                self.env['mail.thread'].sudo().message_notify(
                    body=message,
                    partner_ids=[recipient],
                    subject=_('Your Time Off'),
                )

    def _track_log_get_default_subtype(self, track_init_values):
        if 'state' in track_init_values and self.state == 'validate':
            leave_notif_subtype = (
                self.work_entry_type_id.leave_notif_subtype_id
                or self.env.ref('hr_holidays.mt_leave', raise_if_not_found=False)
            )
            if leave_notif_subtype:
                return leave_notif_subtype
        return super()._track_log_get_default_subtype(track_init_values)

    def message_subscribe(self, partner_ids=None, subtype_ids=None):
        # due to record rule can not allow to add follower and mention on validated leave so subscribe through sudo
        if any(holiday.state in ['validate', 'validate1'] for holiday in self):
            self.check_access('read')
            return super(HrLeave, self.sudo()).message_subscribe(partner_ids=partner_ids, subtype_ids=subtype_ids)
        return super().message_subscribe(partner_ids=partner_ids, subtype_ids=subtype_ids)

    def _notify_leave_request(self):
        """Notify the approvers (:meth:`_get_responsible_for_approval`) of new requests."""
        if self.env.context.get('mail_activity_automation_skip'):
            return False

        leave_model_description = self.env['ir.model']._get(self._name).display_name
        subject = self.env.ref('hr_holidays.new_timeoff_request_template')._render_field('subject', self.ids, compute_lang=True)
        for holiday in self:
            if holiday.work_entry_type_id.leave_validation_type == 'no_validation':
                continue

            partner_ids = holiday.sudo()._get_responsible_for_approval().mapped('partner_id')

            if not partner_ids:
                continue
            leave_msg = self.env.ref('hr_holidays.new_timeoff_request_template').with_context(
                manager=', '.join(partner_ids.mapped('name'))
            )._render_field(
                'body_html',
                holiday.ids,
                compute_lang=True
            )[holiday.id]

            subtitles = [
                self.env._('%(employee_name)s requested a time-off \n',
                    employee_name=holiday.employee_id.name),
                self.env._('%(start_date)s → %(end_date)s (%(duration)s)',
                    start_date=format_date(self.env, holiday.request_date_from, date_format='MMM dd'),
                    end_date=format_date(self.env, holiday.request_date_to, date_format='MMM dd'),
                    duration=holiday.duration_display)
            ]
            holiday.message_notify(
                subject=subject[holiday.id],
                body=leave_msg,
                partner_ids=partner_ids.ids,
                email_layout_xmlid='mail.mail_notification_layout',
                model_description=leave_model_description,
                subtitles=subtitles,
            )

    @api.model
    def get_unusual_days(self, date_from, date_to=None):
        """Return the unusual days of the employee of the context (or of the user).

        See :meth:`~odoo.addons.hr.models.hr_employee.HrEmployee._get_unusual_days`.

        :return: ``{'YYYY-MM-DD': bool}``
        :rtype: dict
        """
        employee_id = self.env.context.get('employee_id', False)
        employee = self.env['hr.employee'].browse(employee_id) if employee_id else self.env.user.employee_id
        return employee.sudo(False)._get_unusual_days(date_from, date_to)

    def _to_utc(self, date, hour, resource):
        """Return the naive UTC datetime of ``hour`` on ``date`` in the resource's timezone.

        :param datetime.date date: local day
        :param float hour: local hour, capped at 24
        :param resource: record with a ``tz`` field (employee); the user's timezone without it
        :rtype: datetime.datetime
        """
        # float_to_time carries the rounded minutes itself, but stops at 24h
        holiday_tz = ZoneInfo(resource.tz) if resource.tz else self.env.tz
        return datetime.combine(date, float_to_time(min(float(hour), 24.0)), tzinfo=holiday_tz).astimezone(UTC).replace(tzinfo=None)

    def _get_hour_from_to(self, request_date_from, request_date_to, day_period=None, count_non_working_days=False):
        """Return the local hours a request starts and ends at.

        The start is the first hour of the schedule of the employee on ``request_date_from``,
        the end the last hour on ``request_date_to``, see
        :meth:`~odoo.addons.hr_holidays.models.hr_employee.HrEmployee._get_hours_for_date`.
        Working time types in hours keep their explicit hours, or last the planned hours of the
        day from its start.

        :param datetime.date request_date_from: first day
        :param datetime.date request_date_to: last day
        :param str day_period: ``'morning'`` or ``'afternoon'`` for a half day
        :param bool count_non_working_days: count the days off as working days, centered on noon
        :return: ``(hour_from, hour_to)`` as float hours
        :rtype: tuple
        """
        return self._get_request_hours(
            self.work_entry_type_id, self.employee_id, request_date_from, request_date_to, day_period,
            count_non_working_days, self.request_hour_from, self.request_hour_to)

    @api.model
    def _get_request_hours(self, work_entry_type, employee, request_date_from, request_date_to, day_period=None,
                           count_non_working_days=False, request_hour_from=0.0, request_hour_to=0.0):
        """:meth:`_get_hour_from_to` of a request of ``work_entry_type`` by ``employee``, of explicit hours ``request_hour_from`` to ``request_hour_to``."""
        working_time_in_hours = work_entry_type.request_unit == "hour" and work_entry_type.count_as == "working_time"
        if working_time_in_hours and request_hour_to > request_hour_from:
            # explicit hours given
            hour_from, hour_to = request_hour_from, request_hour_to
        else:
            hour_from, _ = employee.sudo()._get_hours_for_date(request_date_from, day_period, count_non_working_days)
            _, hour_to = employee.sudo()._get_hours_for_date(request_date_to, day_period, count_non_working_days)
            if working_time_in_hours and hour_to - hour_from >= 24:
                half_day = HOURS_PER_DAY / 2
                hour_from, hour_to = 12.0 - half_day, 12.0 + half_day
            elif working_time_in_hours and employee and request_date_from == request_date_to and not day_period:
                # a day of work is counted on the clock, so by default it lasts its planned hours from their start
                calendar = employee.sudo()._get_version(request_date_from).resource_calendar_id
                tz = ZoneInfo(employee.tz) if employee.tz else self.env.tz
                skips_absences = self._skips_scheduled_absences(work_entry_type)
                # a flexible schedule plans no hours of its own: the day lasts its average day
                planned = calendar and not calendar._is_flexible() and [
                    interval for interval in calendar._attendance_intervals_batch(
                        datetime.combine(request_date_from, time.min, tz),
                        datetime.combine(request_date_from + timedelta(days=1), time.min, tz),
                    )[False]
                    if not skips_absences or all(attendance._is_work_period() for attendance in interval[2])
                ]
                if planned:
                    hour_from = time_to_float(planned[0][0].time())
                hour_to = min(hour_from + (sum_intervals(planned or []) or calendar.hours_per_day or HOURS_PER_DAY), 24)
            if not day_period:
                hour_from, hour_to = self._place_default_hours(
                    work_entry_type, employee, request_date_from, request_date_to, hour_from, hour_to)

        return (hour_from, hour_to)

    @api.model
    def _skips_scheduled_absences(self, work_entry_type):
        """Tell whether a day of work of ``work_entry_type`` leaves out what the schedule plans as an
        absence, like a time credit, lasting only the work periods of the day.

        :rtype: bool
        """
        return True

    def _get_busy_hours(self, work_entry_type, employee, request_date_from, request_date_to):
        """Return the sorted local ``(hour_from, hour_to)`` of the other working time requests of
        ``employee`` on the days, or nothing for the types allowed to overlap them."""
        if not employee or work_entry_type.count_as != 'working_time' or work_entry_type.allow_request_on_top:
            return []
        others = self.search(
            Domain('employee_id', '=', employee.id)
            & Domain('id', 'not in', self._origin.ids)
            & Domain('state', 'not in', ['refuse', 'cancel'])
            & Domain('work_entry_type_id.count_as', '=', 'working_time')
            & Domain('work_entry_type_id.allow_request_on_top', '=', False)
            & Domain('date_from', '<', self._to_utc(request_date_to + timedelta(days=1), 0, employee))
            & Domain('date_to', '>', self._to_utc(request_date_from, 0, employee)),
        )
        tz = ZoneInfo(employee.tz) if employee.tz else self.env.tz

        def local_hours(other):
            local_from = other.date_from.replace(tzinfo=UTC).astimezone(tz)
            local_to = other.date_to.replace(tzinfo=UTC).astimezone(tz)
            if local_from.date() != local_to.date():
                return 0.0, 24.0
            return time_to_float(local_from.time()), time_to_float(local_to.time())

        return sorted(local_hours(other) for other in others)

    def _place_default_hours(self, work_entry_type, employee, request_date_from, request_date_to, hour_from, hour_to):
        """Move the default hours of a working time request to the first free hour of its days,
        until the next request at the latest.

        Over several days (split per day by the Gantt view), the hours must be free every day.
        Without room left, the hours are kept.

        :return: local ``(hour_from, hour_to)``
        """
        if request_date_from != request_date_to and work_entry_type.request_unit != 'hour':
            return hour_from, hour_to
        busy = self._get_busy_hours(work_entry_type, employee, request_date_from, request_date_to)
        new_hour_from = hour_from
        for busy_from, busy_to in busy:
            if busy_from <= new_hour_from < busy_to:
                new_hour_from = busy_to
        new_hour_to = min([hour_to] + [busy_from for busy_from, _busy_to in busy if busy_from > new_hour_from])
        if new_hour_from >= new_hour_to:
            return hour_from, hour_to
        return new_hour_from, new_hour_to

    def _get_start_fitting(self, number_of_hours):
        """Return the first start from ``date_from`` where ``number_of_hours`` fit between the other
        working time requests of the days, or ``date_from`` without room left.

        :rtype: datetime
        """
        busy = self._get_busy_hours(self.work_entry_type_id, self.employee_id, self.request_date_from, self.request_date_to)
        tz = ZoneInfo(self.employee_id.tz) if self.employee_id.tz else self.env.tz
        local_from = self.date_from.replace(tzinfo=UTC).astimezone(tz)
        start = time_to_float(local_from.time())
        for busy_from, busy_to in busy:
            if busy_from < start + number_of_hours and busy_to > start:
                start = busy_to
        if start + number_of_hours > 24.0:
            return self.date_from
        return self._to_utc(local_from.date(), start, self.employee_id)

    ####################################################
    # Cron methods
    ####################################################

    @api.model
    def _cancel_invalid_leaves(self):
        """Cron: cancel the requests of the next 31 days that accruals will not cover.

        Only types with an accrual allocation are checked: a request whose balance on its start
        date exceeds the allowed negative amount is cancelled.
        """
        inspected_date = fields.Date.context_today(self) + timedelta(days=31)
        start_datetime = datetime.combine(fields.Date.context_today(self), datetime.min.time())
        end_datetime = datetime.combine(inspected_date, datetime.max.time())
        concerned_leaves = self.search([
            ('date_from', '>=', start_datetime),
            ('date_from', '<=', end_datetime),
            ('state', 'in', ['confirm', 'validate1', 'validate']),
        ], order='date_from desc')
        accrual_allocations = self.env['hr.leave.allocation'].search([
            ('employee_id', 'in', concerned_leaves.employee_id.ids),
            ('work_entry_type_id', 'in', concerned_leaves.work_entry_type_id.ids),
            ('accrual_plan_id', '!=', False),
            ('date_from', '<=', end_datetime),
            '|',
            ('date_to', '>=', start_datetime),
            ('date_to', '=', False),
        ])
        # only take leaves linked to accruals
        concerned_leaves = concerned_leaves\
            .filtered(lambda leave: leave.work_entry_type_id in accrual_allocations.work_entry_type_id)\
            .sorted('date_from', reverse=True)
        reason = _("the accruated amount is insufficient for that duration.")
        for leave in concerned_leaves:
            work_entry_type = leave.work_entry_type_id
            date = leave.date_from.date()
            allocation_info = work_entry_type._get_allocation_info(leave.employee_id, date)[leave.employee_id]
            if not allocation_info['max_leaves']:
                leave._force_cancel(reason, 'mail.mt_note')
                continue
            total_virtual_excess = allocation_info['total_virtual_excess']
            excess_limit = work_entry_type.max_allowed_negative if work_entry_type.allows_negative else 0
            if total_virtual_excess <= excess_limit:
                continue
            leave._force_cancel(reason, 'mail.mt_note')

    def _get_calendar_days_between_leaves(self, leave_from, leave_to):
        """Return the number of calendar days between two requests.

        The days strictly between the end of ``leave_from`` and the start of ``leave_to``.

        Half days are counted as 0.5.

        :param leave_from: the first ``hr.leave``
        :param leave_to: the second ``hr.leave``
        :rtype: float
        """
        date_from = leave_from.date_to.astimezone(ZoneInfo(leave_from.tz)).date()
        date_to = leave_to.date_from.astimezone(ZoneInfo(leave_to.tz)).date()
        full_days = (date_to - date_from).days + 1

        half_days_correction = -2.0
        if leave_from.work_entry_type_request_unit == "half_day" and leave_from.request_duration == "am":
            half_days_correction += 0.5
        if leave_to.work_entry_type_request_unit == "half_day" and leave_to.request_duration == "pm":
            half_days_correction += 0.5

        return full_days + half_days_correction

    def _get_calendar_days(self, date_min=date.min, date_max=date.max):
        """Return the number of calendar days of the request within ``[date_min, date_max]``.

        Half days are counted as 0.5.

        :rtype: float
        """
        self.ensure_one()
        leave_tz = ZoneInfo(self.tz)
        date_from = max(date_min, self.date_from.astimezone(leave_tz).date())
        date_to = min(date_max, self.date_to.astimezone(leave_tz).date())
        days = (date_to - date_from).days + 1
        if self._is_half_day():
            return days - 0.5
        return days

    def _create_leaves_from_split(self, leave_split, use_worked_days=False):
        """Split the request into consecutive requests of the given types and durations.

        Used by localizations to switch the type of a long absence (e.g. a sick leave paid by
        the employer, then by the social security). With a single entry, only the type of the
        request changes.

        :param list leave_split: ``(work_entry_type, number_of_days)`` tuples, in order
        :param bool use_worked_days: count the working days of the schedule instead of the
            calendar days
        :return: the request and the created ones
        :rtype: hr.leave
        """
        # leave_split: List of tuple (work_entry_type_id, number_of_days) of the time off to create
        # use_worked_days: Take into account the working days instead of the calendar days
        #                  If True, we will deduct the time off date to value according to the
        #                  employee working schedule and public time off according to time type
        #                  configuration
        self.ensure_one()
        if not leave_split:
            # nothing to split, e.g. no day to count outside the versions of the employee
            return self
        if len(leave_split) == 1:
            # If the split results on one work entry type, change it if it differs from the original one
            work_entry_type = leave_split[0][0]
            if work_entry_type != self.work_entry_type_id:
                self.work_entry_type_id = work_entry_type
            return self

        res = self.env['hr.leave']
        current_leave = self
        remaining_days = self.number_of_days if use_worked_days else self._get_calendar_days()
        if use_worked_days:
            domain = [('count_as', '=', 'absence'),
                      ('company_id', 'in', self.env.companies.ids + self.env.context.get('allowed_company_ids', [])),
                      '|', ('holiday_id', '=', False), ('holiday_id', '!=', self.id)]
            if self.resource_calendar_id and self.resource_calendar_id._is_flexible():
                domain.append(('resource_id', '!=', False))
            work_intervals = self.resource_calendar_id._work_intervals_batch(
                self.date_from.astimezone(UTC), self.date_to.astimezone(UTC), resources_per_tz=self.employee_id.resource_id._get_resources_per_tz(),
                domain=domain, compute_leaves=not self.work_entry_type_id.include_public_holidays_in_duration,
            )[self.employee_id.resource_id.id]
            compined_intervals = {}
            for start, stop, _ in work_intervals:
                compined_intervals[start.date()] = 1
            days_data = sorted(compined_intervals.items())

        period_from = 'pm' if self.request_duration == 'pm' else 'am'
        request_date_to = self.request_date_to
        for work_entry_type, nbr_days in leave_split:
            full_days = floor(nbr_days)
            half_days = nbr_days - full_days

            remaining_days -= nbr_days

            if use_worked_days:
                if half_days or period_from == 'pm':
                    new_request_date_to, period_to = current_leave._get_request_date_to_with_period(nbr_days, work_intervals, period_from)
                else:
                    new_request_date_to = current_leave._get_request_date_to(nbr_days, days_data)
                    period_to = 'pm'
            else:
                new_request_date_to = current_leave.request_date_from + relativedelta(days=full_days - 1)
                if half_days:
                    period_to = period_from
                else:
                    period_to = 'am' if period_from == 'pm' else 'pm'

                if half_days or period_from == 'pm':
                    new_request_date_to += relativedelta(days=1)

            first_day = current_leave.request_date_from
            bounds = [(first_day, new_request_date_to, period_from if period_from == period_to else 'full')]
            # a half day is a request of its own, the one at either end of several days is split off
            if work_entry_type.request_unit == 'half_day' and first_day != new_request_date_to:
                bounds = [(first_day, first_day, 'pm')] if period_from == 'pm' else []
                last_day = new_request_date_to - relativedelta(days=1) if period_to == 'am' else new_request_date_to
                if period_from == 'pm':
                    first_day += relativedelta(days=1)
                if first_day <= last_day:
                    bounds.append((first_day, last_day, 'full'))
                if period_to == 'am':
                    bounds.append((new_request_date_to, new_request_date_to, 'am'))
            (date_from, date_to, duration), *split_off_bounds = bounds
            # the pieces of an existing request are not cut again on the versions, nor refused (outside them)
            current_leave.with_context(skip_leave_version_check=True).write({
                'request_date_from': date_from,
                'request_date_to': date_to,
                'work_entry_type_id': work_entry_type.id,
                **({'request_duration': duration} if work_entry_type.request_unit == 'half_day' else {}),
            })
            res += current_leave
            for date_from, date_to, duration in split_off_bounds:
                res += current_leave.with_context(skip_copy_check=True, leave_fast_create=True, skip_leave_version_check=True).copy(default={
                    'request_date_from': date_from,
                    'request_date_to': date_to,
                    'request_duration': duration,
                })

            if remaining_days:
                period_from = 'pm' if period_to == 'am' else 'am'
                new_leave_request_date_from = new_request_date_to + relativedelta(days=1 if period_from == 'am' else 0)
                # the afternoon left of a morning is a half day of its own until the next part ends it
                afternoon = period_from == 'pm' and work_entry_type.request_unit == 'half_day'
                current_leave = current_leave.with_context(skip_copy_check=True, leave_fast_create=True, skip_leave_version_check=True).copy(default={
                    'request_date_from': new_leave_request_date_from,
                    'request_date_to': new_leave_request_date_from if afternoon else request_date_to,
                    'request_duration': 'pm' if afternoon else False,
                    **current_leave._get_extra_default_leave_values_for_split(),
                })
        return res

    def _get_extra_default_leave_values_for_split(self):
        """Hook returning extra values for the requests created when splitting.

        See :meth:`_create_leaves_from_split`.

        :rtype: dict
        """
        return {}

    def _get_request_date_to(self, number_of_days, days_data):
        """Return the day at which ``number_of_days`` working days are reached, from the start.

        :param float number_of_days: number of working days
        :param list days_data: ``(date, duration)`` of the working days
        :return: the day, ``False`` if not reached
        """
        self.ensure_one()
        for day, duration in days_data:
            if day < self.request_date_from:
                continue
            number_of_days -= 1
            if number_of_days == 0:
                return day
        return False

    def _get_request_date_to_with_period(self, number_of_days, work_intervals, period_from):
        """Return the day and the period at which ``number_of_days`` working days are reached.

        :param float number_of_days: number of working days, possibly with a half day
        :param work_intervals: work intervals of the request
        :param str period_from: ``'pm'`` if the request starts on the afternoon of its first day, ``'am'`` otherwise
        :return: ``(date, 'am' or 'pm')``, ``False`` if not reached
        """
        self.ensure_one()
        date_from = self.date_from.replace(tzinfo=UTC)
        for interval in work_intervals:
            if interval[1].date() < self.request_date_from:
                continue
            if interval[1] <= date_from:
                continue
            if interval[0] < date_from:
                interval = (date_from, interval[1], interval[2])
            is_first_afternoon = period_from == 'pm' and interval[1].date() == self.request_date_from
            interval_days = self.resource_calendar_id._get_attendance_intervals_days_data([interval])['days']
            if number_of_days < interval_days:
                return (interval[1].date(), 'am')
            if number_of_days == interval_days:
                if float_compare(number_of_days, 0.5, precision_digits=2) == 0 and not is_first_afternoon:
                    last_day_morning_hours = self.employee_id._get_hours_for_date(interval[0].date(), day_period='morning')
                    last_day_morning = last_day_morning_hours[1] - last_day_morning_hours[0]
                    return (interval[1].date(), 'am') if interval[2].day_period != 'afternoon' and last_day_morning else (interval[1].date(), 'pm')
                return (interval[1].date(), 'pm')
            number_of_days -= interval_days
        return False

    def _get_work_entry_type_change_warning(self, leave_split):
        """Return the message warning that the request will be split or change type.

        :param list leave_split: see :meth:`_create_leaves_from_split`
        :rtype: str
        """
        self.ensure_one()
        if len(leave_split) > 1:
            lines = []
            for work_entry_type, nbr_days in leave_split:
                days_display = nbr_days if nbr_days != int(nbr_days) else int(nbr_days)
                lines.append(self.env._("- %(code)s - %(name)s: %(nbr_days)s days", code=work_entry_type.code, name=work_entry_type.name, nbr_days=days_display))
            return self.env._("This time off will be split into:\n") + "\n".join(lines)
        if len(leave_split) == 1 and leave_split[0][0] != self.work_entry_type_id:
            work_entry_type = leave_split[0][0]
            return self.env._(
                "This time off will be entirely replaced with %(code)s - %(name)s", code=work_entry_type.code, name=work_entry_type.name
            )
        return ""
