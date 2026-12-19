# Part of Odoo. See LICENSE file for full copyright and licensing details.

# Copyright (c) 2005-2006 Axelor SARL. (http://www.axelor.com)
from calendar import monthrange
from datetime import datetime, date, time, timedelta
from dateutil.relativedelta import relativedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models, _
from odoo.tools import format_date
from odoo.fields import Domain
from odoo.addons.hr_holidays.models.hr_leave import get_employee_from_context
from odoo.exceptions import UserError, ValidationError
from odoo.tools.float_utils import float_round


class HrLeaveAllocation(models.Model):
    """Allocation of time off: credits an employee with days or hours of a time type.

    A regular allocation grants ``number_of_days`` (``number_of_hours`` for types allocated in
    hours); an accrual allocation (``accrual_plan_id`` set) earns it over time, see
    :meth:`_update_accrual`.

    Some accrual methods are tagged *Accrual inconsistent*: they must not read the
    allocation fields loaded by :meth:`_get_accrual_allocation_data` nor write any field, but
    read and update their ``allocation_data`` dict instead, so that the accrual can be
    simulated (e.g. a future balance) without writing anything. Methods tagged *Possibly
    accrual inconsistent* take ``allocation_data={}`` and read the fields when it is empty.
    """
    _name = 'hr.leave.allocation'
    _description = "Time Off Allocation"
    _order = "create_date desc"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _mail_post_access = 'read'

    def _default_work_entry_type_id(self):
        if self.env.user.has_group('hr_holidays.group_hr_holidays_user'):
            domain = [('id', 'in', self.allowed_work_entry_type_ids.ids), ('has_valid_allocation', '=', True), ('requires_allocation', '=', True)]
        else:
            domain = [('id', 'in', self.allowed_work_entry_type_ids.ids), ('has_valid_allocation', '=', True), ('requires_allocation', '=', True), ('employee_requests', '=', True)]
        return self.env['hr.work.entry.type'].search(domain, limit=1)

    @api.model
    def default_get(self, fields):
        defaults = super().default_get(fields)
        if 'work_entry_type_id' not in fields:
            return defaults
        employee = defaults.get('employee_id')
        country = self.env['hr.employee'].browse(employee).company_id.country_id or self.env.company.country_id
        work_entry_type = self.env['hr.work.entry.type'].browse(defaults.get('work_entry_type_id'))
        if work_entry_type and not work_entry_type._is_allowed_in_country(country):
            defaults['work_entry_type_id'] = False
        elif self.env.context.get('default_work_entry_type_id'):
            return defaults
        domain = [
                ('country_id', '=', country.id),
                ('requires_allocation', '=', True)
            ]
        WorkEntryType = self.env['hr.work.entry.type']
        if self.env.context.get('is_employee_allocation') or not self.env.user.has_group('hr_holidays.group_hr_holidays_user'):
            # requested by the employee: a time type allowing it, preferably one already allocated
            domain = Domain.AND([domain, [('employee_requests', '=', True), ('time_off_selectable', '=', True)]])
            work_entry_type = WorkEntryType.search(Domain.AND([domain, [('has_valid_allocation', '=', True)]]), limit=1) \
                or WorkEntryType.search(domain, limit=1)
        else:
            work_entry_type = WorkEntryType.search(Domain.AND([domain, [('has_valid_allocation', '=', True)]]), limit=1)
        if work_entry_type:
            defaults['work_entry_type_id'] = work_entry_type.id
        return defaults

    def _domain_work_entry_type_id(self):
        domain = [
            ('requires_allocation', '=', True),
            ('time_off_selectable', '=', True),
        ]
        if self.env.user.has_group('hr_holidays.group_hr_holidays_user'):
            return domain
        return Domain.AND([domain, [('employee_requests', '=', True)]])

    def _domain_employee_id(self):
        domain = [('company_id', 'in', self.env.companies.ids)]
        if not self.env.user.has_group('hr_holidays.group_hr_holidays_user'):
            domain += [
                ('leave_manager_id', '=', self.env.user.id)
            ]
        return domain

    name = fields.Char(
        string='Description',
        compute='_compute_description',
        store=True,
        readonly=False,
        compute_sudo=False)
    is_name_custom = fields.Boolean(compute='_compute_is_name_custom')
    name_validity = fields.Char('Description with validity', compute='_compute_description_validity')
    state = fields.Selection([
        ('confirm', 'To Approve'),
        ('refuse', 'Refused'),
        ('validate1', 'Second Approval'),
        ('validate', 'Approved'),
        ], string='Status', default='confirm', tracking=True, copy=False, readonly=True,
        help="The status is 'To Approve', when an allocation request is created."
        "\nThe status is 'Refused', when an allocation request is refused by manager."
        "\nThe status is 'Approved', when an allocation request is approved by manager.")
    date_from = fields.Date('Start Date', index=True, copy=False, default=fields.Date.context_today,
        tracking=True, required=True)
    date_to = fields.Date('End Date', copy=False, tracking=True)
    work_entry_type_id = fields.Many2one(
        "hr.work.entry.type", compute='_compute_work_entry_type_id', store=True, string="Time Type", required=True, index=True, readonly=False,
        domain=_domain_work_entry_type_id)
    allowed_work_entry_type_ids = fields.Many2many(
        'hr.work.entry.type', compute='_compute_allowed_work_entry_type_ids')
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', default=lambda self: self.env.user.employee_id,
        index=True, ondelete="restrict", required=True, tracking=True, domain=_domain_employee_id)
    employee_company_id = fields.Many2one(related='employee_id.company_id', readonly=True, store=True)
    active_employee = fields.Boolean('Active Employee', related='employee_id.active', readonly=True)
    manager_id = fields.Many2one('hr.employee', compute='_compute_manager_id', store=True, string='Manager')
    notes = fields.Text('Reasons', readonly=False)
    # duration
    number_of_days = fields.Float(
        'Number of Days', readonly=False, tracking=True, default=1,
        help='Duration in days. Reference field to use when necessary.')
    number_of_days_display = fields.Float(
        'Duration (days)', compute='_compute_number_of_days_display', inverse='_inverse_number_of_days_display',
        help="For an Accrual Allocation, this field contains the theorical amount of time given to the employee, due to a previous start date, on the first run of the plan. This can be manually edited.")
    number_of_hours = fields.Float(
        'Duration (hours)', default_export_compatible=True, compute='_compute_number_of_hours', store=True,
        inverse='_inverse_number_of_hours',
        help="For an Accrual Allocation, this field contains the theorical amount of time given to the employee, due to a previous start date, on the first run of the plan. This can be manually edited.")
    duration_display = fields.Char('Allocated (Days/Hours)', compute='_compute_duration_display',
        help="Field allowing to see the allocation duration in days or hours depending on the type_request_unit")
    # details
    approver_id = fields.Many2one(
        'hr.employee', string='First Approval', readonly=True, copy=False,
        help='This area is automatically filled by the user who validates the allocation')
    second_approver_id = fields.Many2one(
        'hr.employee', string='Second Approval', readonly=True, copy=False,
        help='This area is automatically filled by the user who validates the allocation with second level (If time type need second validation)')
    validation_type = fields.Selection(string='Validation Type', related='work_entry_type_id.allocation_validation_type', readonly=True)
    can_approve = fields.Boolean('Can Approve', compute='_compute_can_approve')
    can_validate = fields.Boolean('Can Validate', compute='_compute_can_validate')
    can_refuse = fields.Boolean('Can Refuse', compute='_compute_can_refuse')
    type_request_unit = fields.Selection([
        ('hour', 'Hours'),
        ('half_day', 'Half-Day'),
        ('day', 'Day'),
    ], compute="_compute_type_request_unit")
    department_id = fields.Many2one('hr.department', compute='_compute_department_id', store=True, string='Department', readonly=False)
    is_officer = fields.Boolean(compute='_compute_is_officer')
    # max_leaves, leaves_taken and virtual_remaining_leaves are for display purpose only
    # Do not use them for computation, use the result of _process_accrual_plans instead !
    max_leaves = fields.Float(compute='_compute_leaves')
    leaves_taken = fields.Float(compute='_compute_leaves', string='Time off Taken')
    virtual_remaining_leaves = fields.Float(compute='_compute_leaves', string='Available Time Off')

    # ============================== Accrual type allocation fields ==============================
    accrual_plan_id = fields.Many2one('hr.leave.accrual.plan', index='btree_not_null', tracking=True)
    hide_accrual_plan_id = fields.Boolean(compute='_compute_hide_accrual_plan_id')
    # `last_accrual`, `lastcall` and `nextcall` will be assigned a value when:
    # `date_from <= first_level_start <= today` AND `_process_accrual_plans` has been called
    last_accrual = fields.Date("Date of the last accrual allocation", export_string_translation=False)
    lastcall = fields.Date('Date of the last executed accrual event (accrual, carryover date, expiring carriedover days, ...)', export_string_translation=False)
    nextcall = fields.Date('Date of the closest next accrual event (accrual, carryover date, expiring carriedover days, ...)', export_string_translation=False)
    yearly_accrued_days = fields.Float('Number of accrued days since the last carryover', export_string_translation=False)
    previous_carryover_number_of_days = fields.Float('The number of days on previous carryover date', export_string_translation=False)
    carried_over_days_expiration_date = fields.Date('Carried over days expiration date', export_string_translation=False)

    @api.constrains('date_from', 'date_to')
    def _check_date_from_date_to(self):
        if any(allocation.date_to and allocation.date_from > allocation.date_to for allocation in self):
            raise UserError(_("The Start Date of the Validity Period must be anterior to the End Date."))

    @api.constrains('accrual_plan_id')
    def _check_accrual_plan_id(self):
        if any(allocation.accrual_plan_id and not allocation.accrual_plan_id.work_entry_type_id for allocation in self):
            raise UserError(_("The selected accrual plan has no time type set. Please set a time type on the accrual plan."))

    @api.constrains('accrual_plan_id', 'work_entry_type_id')
    def _check_accrual_plan_work_entry_type(self):
        if any(allocation.accrual_plan_id and allocation.accrual_plan_id.work_entry_type_id != allocation.work_entry_type_id for allocation in self):
            raise UserError(_("Selected Time Type must be the same one set on accrual plan"))

    # The compute does not get triggered without a depends on record creation
    # aka keep the 'useless' depends
    @api.depends_context('uid')
    @api.depends('accrual_plan_id')
    def _compute_is_officer(self):
        self.is_officer = self.env.user.has_group("hr_holidays.group_hr_holidays_user")

    def _get_employee_hours_per_day(self, allocation_data={}):
        """Return the hours per day of the employee, to convert days into hours.

        Possibly accrual inconsistent. The schedule is the one at the accrual's ``nextcall``
        (accrual allocations) or at ``date_from``; 24 for fully flexible employees.

        :param dict allocation_data: accrual data, see :meth:`_process_accrual_plans`
        :rtype: float
        """
        self.ensure_one()
        date_from = allocation_data.get('nextcall', self.nextcall) or self.date_from \
            if self.accrual_plan_id else self.date_from
        return self.employee_id._get_hours_per_day(date_from)

    def _get_title(self):
        self.ensure_one()
        if not self.work_entry_type_id:
            return _("Allocation Request")
        if self.type_request_unit == 'hour':
            return _(
                '%(name)s (%(duration)s hour(s))',
                name=self.work_entry_type_id.name,
                duration=float_round(self.number_of_hours, precision_digits=2),
            )
        return _(
            '%(name)s (%(duration)s day(s))',
            name=self.work_entry_type_id.name,
            duration=float_round(self.number_of_days_display, precision_digits=2),
        )

    @api.depends()  # on purpose: keep the value from before the duration changes
    def _compute_is_name_custom(self):
        for allocation in self:
            # also in the creator's language, e.g. for the accrual cron running in another one
            allocation.is_name_custom = bool(allocation.name) and allocation.name not in {
                allocation._get_title(),
                allocation.with_context(lang=allocation.create_uid.sudo().lang)._get_title(),
            }

    @api.onchange('name')
    def _onchange_name(self):
        if not self.name:
            self.is_name_custom = False
        elif self.name != self._get_title():
            self.is_name_custom = True

    @api.depends('work_entry_type_id', 'type_request_unit', 'number_of_days_display', 'number_of_hours')
    def _compute_description(self):
        for allocation in self:
            if not allocation.is_name_custom:
                allocation.name = allocation._get_title()

    @api.depends('name', 'date_from', 'date_to')
    def _compute_description_validity(self):
        for allocation in self:
            allocation_date_from = fields.Datetime.to_datetime(allocation.date_from or fields.Date.context_today(allocation))
            allocation_date_to = fields.Datetime.to_datetime(allocation.date_to)

            if allocation.date_to:
                name_validity = self.env._(
                    "%(allocation_name)s (from %(date_from)s to %(date_to)s)",
                    allocation_name=allocation.name,
                    date_from=format_date(allocation.env,
                        fields.Date.context_today(allocation, allocation_date_from),
                    ),
                    date_to=format_date(allocation.env,
                        fields.Date.context_today(allocation, allocation_date_to),
                    ),
                )
            else:
                name_validity = self.env._(
                    "%(allocation_name)s (from %(date_from)s to No Limit)",
                    allocation_name=allocation.name,
                    date_from=format_date(allocation.env,
                        fields.Date.context_today(allocation, allocation_date_from),
                    ),
                )
            allocation.name_validity = name_validity

    @api.depends('employee_id', 'work_entry_type_id', 'nextcall')
    def _compute_leaves(self):
        date_from = fields.Date.context_today(self)
        employee_days_per_allocation = self.employee_id._get_consumed_leaves(self.work_entry_type_id, date_from)[0]
        self._set_leaves_from_consumption_data(employee_days_per_allocation)

    def _set_leaves_from_consumption_data(self, employee_days_per_allocation):
        """Set ``max_leaves``, ``leaves_taken`` and ``virtual_remaining_leaves``.

        Lets extensions reuse an already fetched result (e.g. ``l10n_be_hr_payroll``).

        :param dict employee_days_per_allocation: first element of the result of
            :meth:`~odoo.addons.hr_holidays.models.hr_employee.HrEmployee._get_consumed_leaves`
        """
        for allocation in self:
            origin = allocation._origin
            virtual_leave = employee_days_per_allocation[origin.employee_id][origin.work_entry_type_id][origin]
            primary_unit = 'hours' if origin.work_entry_type_id.unit_of_measure == 'hour' else 'days'
            allocation.max_leaves = virtual_leave[f'{primary_unit}_max_leaves']
            allocation.leaves_taken = virtual_leave[f'{primary_unit}_leaves_taken']
            allocation.virtual_remaining_leaves = virtual_leave[f'{primary_unit}_virtual_remaining_leaves']

    @api.depends('number_of_days')
    def _compute_number_of_days_display(self):
        for allocation in self:
            allocation.number_of_days_display = allocation.number_of_days

    @api.depends('number_of_days', 'employee_id')
    def _compute_number_of_hours(self):
        for allocation in self:
            if not allocation.employee_id:
                continue
            allocation.number_of_hours = (allocation.number_of_days * allocation._get_employee_hours_per_day())

    @api.depends('number_of_hours', 'number_of_days_display')
    def _compute_duration_display(self):
        for allocation in self:
            allocation.duration_display = '%g %s' % (
                (float_round(allocation.number_of_hours, precision_digits=2)
                if allocation.type_request_unit == 'hour'
                else float_round(allocation.number_of_days_display, precision_digits=2)),
                _('hours') if allocation.type_request_unit == 'hour' else _('days'))

    @api.depends_context('uid')
    @api.depends('state', 'employee_id')
    def _compute_can_approve(self):
        for allocation in self:
            allocation.can_approve = allocation._check_approval_update('validate1', raise_if_not_possible=False)

    @api.depends_context('uid')
    @api.depends('state', 'employee_id')
    def _compute_can_validate(self):
        for allocation in self:
            allocation.can_validate = allocation._check_approval_update('validate', raise_if_not_possible=False)

    @api.depends_context('uid')
    @api.depends('state', 'employee_id')
    def _compute_can_refuse(self):
        for allocation in self:
            allocation.can_refuse = allocation._check_approval_update('refuse', raise_if_not_possible=False)

    @api.depends('employee_id')
    def _compute_department_id(self):
        for allocation in self:
            allocation.department_id = allocation.employee_id.department_id

    @api.depends('employee_id')
    def _compute_manager_id(self):
        for allocation in self:
            allocation.manager_id = allocation.employee_id and allocation.employee_id.parent_id

    @api.depends('employee_company_id')
    def _compute_allowed_work_entry_type_ids(self):
        for allocation in self:
            country = allocation.employee_company_id.country_id or self.env.company.country_id
            if not country or not self.env['hr.work.entry.type'].search_count([('country_id', '=', country.id)], limit=1):
                domain = [('country_id', '=', False)]
            else:
                domain = [('country_id', '=', country.id)]
            domain = Domain.AND([allocation._domain_work_entry_type_id(), domain])
            allocation.allowed_work_entry_type_ids = self.env['hr.work.entry.type'].search(domain)

    @api.depends('accrual_plan_id')
    def _compute_work_entry_type_id(self):
        default_work_entry_type_id = None
        for allocation in self:
            if not allocation.work_entry_type_id:
                if not default_work_entry_type_id:  # fetch when we need it
                    default_work_entry_type_id = self._default_work_entry_type_id()
                allocation.work_entry_type_id = default_work_entry_type_id

                if allocation.accrual_plan_id and allocation.work_entry_type_id != allocation.accrual_plan_id.work_entry_type_id:
                    allocation.work_entry_type_id = allocation.accrual_plan_id.work_entry_type_id

    @api.onchange('work_entry_type_id')
    def _onchange_work_entry_type_id(self):
        for allocation in self:
            if allocation.accrual_plan_id and allocation.work_entry_type_id != allocation.accrual_plan_id.work_entry_type_id:
                allocation.accrual_plan_id = False

    def _inverse_number_of_days_display(self):
        for allocation in self:
            allocation.number_of_days = allocation.number_of_days_display

    @api.onchange('employee_id')
    def _inverse_number_of_hours(self):
        for allocation in self.filtered('employee_id'):
            hours_per_day = allocation._get_employee_hours_per_day()
            allocation.number_of_days = allocation.number_of_hours / hours_per_day if hours_per_day else 0

    @api.constrains('number_of_days', 'work_entry_type_id', 'employee_id')
    def _check_negative_allocation(self):
        """Allow negative allocations only for types allowing a negative balance, within their cap.

        The negative allocations of the employee and type overlapping the validity period may
        not exceed ``max_allowed_negative`` in total.
        """
        if self.env.context.get('time_rule_deduction'):
            return
        for allocation in self.filtered(lambda allocation: allocation.number_of_days < 0):
            if not allocation.work_entry_type_id.allows_negative:
                raise ValidationError(self.env._("Negative allocations are not allowed for this time type."))
            domain = [
                ('id', '!=', allocation.id),
                ('employee_id', '=', allocation.employee_id.id),
                ('work_entry_type_id', '=', allocation.work_entry_type_id.id),
                ('state', 'in', ('confirm', 'validate', 'validate1')),
                ('number_of_days', '<', 0),
            ]
            if allocation.date_to:
                domain += [('date_from', '<=', allocation.date_to)]
            domain += [
                '|',
                ('date_to', '=', False),
                ('date_to', '>=', allocation.date_from),
            ]
            is_hour_allocation = allocation.type_request_unit == 'hour'
            aggregate_field = 'number_of_hours' if is_hour_allocation else 'number_of_days'
            current_amount = allocation.number_of_hours if is_hour_allocation else allocation.number_of_days
            negative_total, = self.env['hr.leave.allocation']._read_group(domain, aggregates=[f'{aggregate_field}:sum'])[0]
            total_negative = -(current_amount + (negative_total or 0))
            max_negative = allocation.work_entry_type_id.max_allowed_negative

            if total_negative > max_negative:
                raise ValidationError(self.env._(
                    "The total negative allocation within this validity period "
                    "cannot exceed %(max)s %(unit)s.",
                    max=max_negative,
                    unit='hours' if is_hour_allocation else 'days',
                ))

    def _get_request_unit(self):
        """Return the unit the allocation is computed in (``type_request_unit``).

        The ``added_value_type`` of the accrual plan, else the ``unit_of_measure`` of the type.

        :return: ``'day'`` or ``'hour'``
        :rtype: str
        """
        self.ensure_one()
        if self.accrual_plan_id:
            return self.accrual_plan_id.sudo().added_value_type
        return self.work_entry_type_id.unit_of_measure or "day"

    @api.depends("work_entry_type_id", "accrual_plan_id")
    def _compute_type_request_unit(self):
        for allocation in self:
            allocation.type_request_unit = allocation._get_request_unit()

    @api.depends("work_entry_type_id")
    def _compute_hide_accrual_plan_id(self):
        for allocation in self:
            allocation.hide_accrual_plan_id = allocation.work_entry_type_id and not self.env['hr.leave.accrual.plan'].sudo().search_count([('work_entry_type_id', '=', allocation.work_entry_type_id.id)])

    def _get_next_carryover_date(self, date_from, date_from_included=True):
        """Return the next carry-over date of the accrual plan from ``date_from``.

        :param datetime.date date_from: reference date
        :param bool date_from_included: return ``date_from`` if it is a carry-over date
        :rtype: datetime.date
        """
        self.ensure_one()
        carryover_time = self.accrual_plan_id.carryover_date
        accrual_plan = self.accrual_plan_id
        carryover_date = False
        if carryover_time == 'year_start':
            carryover_date = date(date_from.year, 1, 1)
        elif carryover_time == 'allocation':
            carryover_date = self.date_from + relativedelta(year=date_from.year)
        else:
            month = int(accrual_plan.carryover_month)
            # 2020/2/31 will be changed to 2020/2/29
            day = min(monthrange(date_from.year, month)[1], int(accrual_plan.carryover_day))
            carryover_date = date(date_from.year, month, day)

        if date_from > carryover_date or (not date_from_included and carryover_date == date_from):
            carryover_date += relativedelta(years=1)
        return carryover_date

    def _convert_to_type_request_unit(self, duration, duration_unit, allocation_data={}):
        """Convert a duration into the allocation's unit (``type_request_unit``).

        Possibly accrual inconsistent, see :meth:`_convert_duration`.

        :param float duration: duration to convert
        :param str duration_unit: ``'day'``, ``'half_day'`` or ``'hour'``
        :rtype: float
        """
        self.ensure_one()
        return self._convert_duration(duration, duration_unit, self.type_request_unit, allocation_data)

    def _convert_from_type_request_unit(self, duration, duration_unit, allocation_data={}):
        """Convert a duration expressed in the allocation's unit into ``duration_unit``.

        Possibly accrual inconsistent, see :meth:`_convert_duration`.

        :param float duration: duration in ``type_request_unit``
        :param str duration_unit: ``'day'``, ``'half_day'`` or ``'hour'``
        :rtype: float
        """
        self.ensure_one()
        return self._convert_duration(duration, self.type_request_unit, duration_unit, allocation_data)

    def _convert_duration(self, duration, src_unit, dst_unit, allocation_data={}):
        """Convert a duration between days and hours with the employee's hours per day.

        Possibly accrual inconsistent, see :meth:`_get_employee_hours_per_day`.

        :param float duration: duration to convert
        :param str src_unit: ``'day'``, ``'half_day'`` or ``'hour'``
        :param str dst_unit: ``'day'``, ``'half_day'`` or ``'hour'``
        :param dict allocation_data: accrual data, see :meth:`_process_accrual_plans`
        :rtype: float
        """
        self.ensure_one()
        assert all(unit in ('hour', 'half_day', 'day') for unit in (src_unit, dst_unit))
        if dst_unit == 'hour' and src_unit in ('day', 'half_day'):
            return duration * self._get_employee_hours_per_day(allocation_data)
        if dst_unit in ('day', 'half_day') and src_unit == 'hour':
            hours_per_day = self._get_employee_hours_per_day(allocation_data)
            return duration / hours_per_day if hours_per_day else 0
        return duration

    def _add_days_to_allocation(self, allocation_data, current_level, period_start, period_end, start_date, end_date):
        """Add the gain of an accrual period to ``allocation_data``.

        Accrual inconsistent. The gain (:meth:`_get_period_added_duration`) is capped by the
        yearly cap of the level and by its balance cap (``maximum_leave``, on the balance
        ``allocated_duration - leaves_taken``). Updates ``allocated_duration``,
        ``yearly_accrued_duration`` and ``last_accrual``.

        :param dict allocation_data: accrual data, see :meth:`_process_accrual_plans`
        :param current_level: ``hr.leave.accrual.level`` accruing
        :param datetime.date period_start: start of the full accrual period
        :param datetime.date period_end: end of the full accrual period
        :param datetime.date start_date: start of the accrued part of the period
        :param datetime.date end_date: end of the accrued part of the period
        """
        self.ensure_one()
        added_duration = self._get_period_added_duration(
            allocation_data, current_level, period_start, start_date, period_end, end_date)
        if current_level.cap_accrued_time_yearly:
            maximum_leave_yearly = self._convert_to_type_request_unit(
                current_level.maximum_leave_yearly, current_level.added_value_type, allocation_data)
            yearly_remaining_duration = max(0, maximum_leave_yearly - allocation_data['yearly_accrued_duration'])
            added_duration = min(added_duration, yearly_remaining_duration)
        if current_level.cap_accrued_time:
            lvl_max_leave_duration = self._convert_to_type_request_unit(
                current_level.maximum_leave, current_level.added_value_type, allocation_data)
            capped_total_balance = allocation_data['leaves_taken'] + lvl_max_leave_duration
            added_duration = min(added_duration, capped_total_balance - allocation_data['allocated_duration'])
        allocation_data['allocated_duration'] += added_duration
        allocation_data['yearly_accrued_duration'] += added_duration
        allocation_data['last_accrual'] = allocation_data['nextcall']

    def _get_current_accrual_plan_levels(self, target_date) -> dict[str, tuple] | None:
        """Return the level(s) of the accrual plan in effect on ``target_date``.

        On a level transition, both levels are returned. ``None`` before the first level starts,
        after ``date_to``, or without levels.

        :param datetime.date target_date: reference date
        :return: ``{'current_level': (level, index)}``, plus ``'previous_level': (level, index)``
            on a transition
        :rtype: dict[str, tuple] | None
        """
        self.ensure_one()
        if not self.accrual_plan_id or not self.accrual_plan_id.level_ids or (self.date_to and target_date > self.date_to):
            return None
        lvls_boundaries = self._get_lvls_boundaries()
        if target_date < lvls_boundaries[0]:
            return None

        sorted_levels = self.accrual_plan_id.level_ids
        current_lvl_start = False
        current_lvl_idx = False
        for lvl_idx, lvl_start in enumerate(lvls_boundaries):
            if target_date >= lvl_start:
                current_lvl_idx = lvl_idx
                current_lvl_start = lvl_start

        # if `target_date` is a level transition
        if current_lvl_idx > 0 and target_date == current_lvl_start:
            return {
                "previous_level": (sorted_levels[current_lvl_idx - 1], current_lvl_idx - 1),
                "current_level": (sorted_levels[current_lvl_idx], current_lvl_idx),
            }

        return {"current_level": (sorted_levels[current_lvl_idx], current_lvl_idx)}

    def _get_current_accrual_plan_level_idx(self, date):
        """Return the level in effect on ``date``; on a transition, the level that starts.

        :return: ``(level, index)``, ``(None, None)`` when no level applies
        :rtype: tuple
        """
        self.ensure_one()
        current_levels = self._get_current_accrual_plan_level_idx_for_accrual(date)
        return current_levels['current_level'] if current_levels else (None, None)

    def _get_current_accrual_plan_level_idx_for_accrual(self, target_date):
        """Return the level in effect and the level accruing on ``target_date``.

        They differ on a level transition when the plan accrues at the end of the period
        (``accrued_gain_time = 'end'``): the period that ends is accrued with the policy of the
        previous level.

        :return: ``{'current_level': (level, index), 'accrual_level': (level, index)}``, or
            ``None`` when no level applies
        :rtype: dict or None
        """
        self.ensure_one()
        plan_levels = self._get_current_accrual_plan_levels(target_date)
        if not plan_levels:
            return None
        accrual_level = plan_levels['previous_level'] if 'previous_level' in plan_levels\
            and self.accrual_plan_id.accrued_gain_time == 'end' else plan_levels['current_level']
        return {'current_level': plan_levels['current_level'], 'accrual_level': accrual_level}

    def _get_accrual_plan_level_work_entry_prorata(self, level, start_period, start_date, end_period, end_date):
        """Return the factor applied to the ``added_value`` of the level for a period.

        Possibly accrual inconsistent. ``1`` unless the plan is based on worked time or the
        frequency is hourly. For hourly frequencies, the number of hours of the period: worked
        hours plus absences eligible for accrual (plus the other absences when the plan is not
        based on worked time). Otherwise the ratio of those hours to all the planned hours.

        :param level: ``hr.leave.accrual.level``
        :param datetime.date start_period: start of the full period
        :param datetime.date start_date: start of the accrued part
        :param datetime.date end_period: end of the full period
        :param datetime.date end_date: end of the accrued part
        :rtype: float
        """
        self.ensure_one()
        if level.frequency not in level._get_hourly_frequencies() and not level.accrual_plan_id.is_based_on_worked_time:
            return 1

        version = self.employee_id._get_version(start_date)
        resource_tz = ZoneInfo(version._get_tz() or 'UTC')
        start_dt = datetime.combine(start_date, time.min, tzinfo=resource_tz)
        end_dt = datetime.combine(end_date, time.min, tzinfo=resource_tz)
        calendar = self.employee_id._get_calendars(start_dt)[self.employee_id.id]
        worked_hours = self.employee_id._get_work_days_data_batch(start_dt, end_dt, calendar=calendar)[self.employee_id.id]['hours']
        worked_hours += self.employee_id.sudo()._get_leave_days_data_batch(start_dt, end_dt, calendar=calendar,
            domain=[('count_as', '=', 'absence'), ('elligible_for_accrual_rate', '=', True)])[self.employee_id.id]['hours']
        if start_period != start_date or end_period != end_date:
            version = self.employee_id._get_version(start_period)
            resource_tz = ZoneInfo(version._get_tz() or 'UTC')
            start_dt = datetime.combine(start_period, time.min, tzinfo=resource_tz)
            end_dt = datetime.combine(end_period, time.min, tzinfo=resource_tz)
            period_worked_hours = self.employee_id._get_work_days_data_batch(start_dt, end_dt, calendar=calendar)[self.employee_id.id]['hours']
            period_worked_hours += self.employee_id.sudo()._get_leave_days_data_batch(start_dt, end_dt, calendar=calendar,
                domain=[('count_as', '=', 'absence'), ('elligible_for_accrual_rate', '=', True)])[self.employee_id.id]['hours']
        else:
            period_worked_hours = worked_hours

        left = self.employee_id.sudo()._get_leave_days_data_batch(start_dt, end_dt, calendar=calendar,
            domain=[('count_as', '=', 'absence'), ('elligible_for_accrual_rate', '=', False)])[self.employee_id.id]['hours']
        if level.frequency in level._get_hourly_frequencies():
            return period_worked_hours if level.accrual_plan_id.is_based_on_worked_time \
                else period_worked_hours + left
        return worked_hours / (left + period_worked_hours) if (left + period_worked_hours) else 0

    def _get_period_added_duration(self, allocation_data, level, period_start, start_date, period_end, end_date):
        """Return the duration earned over an accrual period, in ``type_request_unit``.

        Accrual inconsistent. ``added_value`` times the prorata of
        :meth:`_get_accrual_plan_level_work_entry_prorata`; a partial period (e.g. the first one)
        is prorated on its number of days, unless the plan is based on worked time.

        :rtype: float
        """
        self.ensure_one()
        work_entry_prorata = self._get_accrual_plan_level_work_entry_prorata(level, period_start, start_date, period_end, end_date)
        added_value = work_entry_prorata * level.added_value
        added_duration = self._convert_to_type_request_unit(added_value, level.added_value_type, allocation_data)
        period_prorata = 1
<<<<<<< b9591aefb6a6146617599b9aba8a5db39168db8f
        if (period_start != start_date or period_end != end_date) and not level.accrual_plan_id.is_based_on_worked_time:
            period_days = period_end - period_start + timedelta(days=1)
            days = end_date - start_date + timedelta(days=1)
            period_prorata = min(1, days / period_days) if period_days else 1
        return added_duration * period_prorata
||||||| a4b6d17d39da05b56e8fbbaf2a9dfb2c9f42fd42
        if (start_period != start_date or end_period != end_date) and not level.accrual_plan_id.is_based_on_worked_time:
            period_days = (end_period - start_period)
            call_days = (end_date - start_date)
            period_prorata = min(1, call_days / period_days) if period_days else 1
        return added_value * period_prorata

    def _process_accrual_plans(self, date_to=False, force_period=False, log=True):
        """
        This method is part of the cron's process.
        The goal of this method is to retroactively apply accrual plan levels and progress from nextcall to date_to or today.
        If force_period is set, the accrual will run until date_to in a prorated way (used for end of year accrual actions).
        """
        def _get_leaves_taken(allocation):
            precomputed_allocations = allocation
            if context_precomputed := self.env.context.get('precomputed_allocations'):
                precomputed_allocations |= context_precomputed
            # By setting `precomputed_allocations`, avoid infinite loop (otherwise _get_consumed_leaves -> _get_future_leaves_on -> _process_accrual_plans -> ...)
            employee_days_per_allocation = allocation.employee_id.with_context(precomputed_allocations=precomputed_allocations)._get_consumed_leaves(
                allocation.work_entry_type_id, allocation.nextcall, ignore_future=True)[0]
            origin = allocation._origin
            leaves_taken = employee_days_per_allocation[origin.employee_id][origin.work_entry_type_id][origin]['leaves_taken']
            return leaves_taken

        def _get_period_start_date(allocation, period_start, current_level, current_level_idx, level_ids, first_level_start_date):
            start_date = period_start
            if current_level_idx > 0:
                prev_level_end = current_level._get_level_transition_date(allocation.date_from)
                if allocation.accrual_plan_id.transition_mode == 'end_of_accrual':
                    prev_level = level_ids[current_level_idx - 1]
                    # If period doesn't end on level transition then get next period end
                    if prev_level._get_previous_date(prev_level_end) != prev_level_end:
                        prev_level_end = level_ids[current_level_idx - 1]._get_next_date(prev_level_end)
                start_date = max(start_date, prev_level_end)
            else:
                start_date = max(start_date, first_level_start_date)

        date_to = date_to or fields.Date.context_today(self)
        already_accrued = {allocation.id: allocation.already_accrued or (allocation.number_of_days != 0 and allocation.accrual_plan_id.accrued_gain_time == 'start') for allocation in self}
        first_allocation = _("""This allocation have already ran once, any modification won't be effective to the days allocated to the employee. If you need to change the configuration of the allocation, delete and create a new one.""")
        for allocation in self:
            expiration_date = False
            if not allocation.accrual_plan_id:
                continue
            level_ids = allocation.accrual_plan_id.level_ids.sorted('sequence')
            if not level_ids:
                continue
            # "cache" leaves taken, as it gets recomputed every time allocation.number_of_days is assigned to. Without this,
            # every loop will take 1+ second. It can be removed if computes don't chain in a way to always reassign accrual plan
            # even if the value doesn't change. This is the best performance atm.
            first_level = level_ids[0]
            first_level_start_date = allocation.date_from + get_timedelta(first_level.start_count, first_level.start_type)
            allocation.already_accrued = already_accrued[allocation.id]
            # first time the plan is run, initialize nextcall and take carryover / level transition into account
            if not allocation.nextcall:
                # Accrual plan is not configured properly or has not started
                if date_to < first_level_start_date:
                    continue
                allocation.lastcall = max(allocation.lastcall, first_level_start_date) if allocation.lastcall else first_level_start_date
                allocation.actual_lastcall = allocation.lastcall
                allocation.nextcall = first_level._get_next_date(allocation.lastcall)
                # adjust nextcall for carryover
                carryover_date = allocation._get_carryover_date(allocation.nextcall)
                allocation.nextcall = min(carryover_date, allocation.nextcall)
                # adjust nextcall for level_transition
                if len(level_ids) > 1:
                    second_level_start_date = allocation.date_from + get_timedelta(level_ids[1].start_count, level_ids[1].start_type)
                    allocation.nextcall = min(second_level_start_date, allocation.nextcall)
                if log:
                    allocation._message_log(body=first_allocation)
            (current_level, current_level_idx) = (False, 0)
            current_level_maximum_leave = 0.0
            # all subsequent runs, at every loop:
            # get current level and normal period boundaries, then set nextcall, adjusted for level transition and carryover
            # add days, trimmed if there is a maximum_leave
            while allocation.nextcall <= date_to:
                if allocation.work_entry_type_id.unit_of_measure == 'day':
                    leaves_taken = _get_leaves_taken(allocation)
                else:
                    leaves_taken = _get_leaves_taken(allocation) / allocation.employee_id._get_hours_per_day(allocation.nextcall or allocation.date_from)
                (current_level, current_level_idx) = allocation._get_current_accrual_plan_level_id(allocation.nextcall)
                if not current_level:
                    break
                if current_level.cap_accrued_time:
                    if current_level.added_value_type == "day":
                        current_level_maximum_leave = current_level.maximum_leave
                    else:
                        current_level_maximum_leave = current_level.maximum_leave / allocation.employee_id._get_hours_per_day(allocation.nextcall or allocation.date_from)
                nextcall = current_level._get_next_date(allocation.nextcall)
                # print(f'nextcall: {nextcall}')
                period_start = current_level._get_previous_date(allocation.lastcall)
                period_end = current_level._get_next_date(allocation.lastcall)
                # There are 3 cases where nextcall could be closer than the normal period:
                # 1. Passing from one level to another, if mode is set to 'immediately'
                current_level_last_date = False
                on_level_transition = False
                if current_level_idx < (len(level_ids) - 1) and allocation.accrual_plan_id.transition_mode == 'immediately':
                    next_level = level_ids[current_level_idx + 1]
                    current_level_last_date = allocation.date_from + get_timedelta(next_level.start_count, next_level.start_type)
                    if allocation.nextcall != current_level_last_date:
                        nextcall = min(nextcall, current_level_last_date)
                    else:
                        on_level_transition = True
                # 2. On carry-over date
                carryover_date = allocation._get_carryover_date(allocation.nextcall)
                if allocation.nextcall < carryover_date < nextcall:
                    nextcall = min(nextcall, carryover_date)

                if current_level.accrual_validity:
                    # 3. On carried over days expiration date
                    expiration_date = allocation.carried_over_days_expiration_date
                    # - not expiration_date -> expiration_date needs to be initialized.
                    # - allocation.nextcall > expiration_date -> the expiration date has passed and the new one should be computed.
                    # - allocation.expiring_carryover_days == 0 -> If the carryover date of the accrual plan was changed or if a level
                    #   transition occurred, then the expiration date needs to be updated. However, if allocation.expiring_carryover_days != 0,
                    #   then this means that some days will expire on expiration_date and that expiration date should be respected and
                    #   Expiration date will be updated correctly when allocation.nextcall is greater than expiration_date.
                    if not expiration_date or allocation.nextcall > expiration_date or allocation.expiring_carryover_days == 0:
                        expiration_date = carryover_date + relativedelta(**{current_level.accrual_validity_type + 's': current_level.accrual_validity_count})
                        allocation.carried_over_days_expiration_date = expiration_date
                    if allocation.nextcall < expiration_date < nextcall:
                        nextcall = expiration_date
                    if allocation.nextcall == expiration_date:
                        # Given that allocation.number_of_days = employee time off balance + leaves_taken. So,
                        # the leaves_taken are included in allocation.number_of_days.
                        # Also, allocation.expiring_carryover_days includes the leaves_taken before the carryover date
                        # and allocation.leaves_taken includes all the leaves_taken before the carryover date + all the leaves_taken
                        # between the carryover date and the expiration_date. So, the number of expiring days will be
                        # allocation.expiring_carryover_days - allocation.leaves_taken or 0 if all the expiring days were used
                        # to take time off.
                        # This ensures that only the days that weren't used to take time off will expire.
                        expiring_days = max(0, allocation.expiring_carryover_days - leaves_taken)
                        allocation.number_of_days = max(0, allocation.number_of_days - expiring_days)
                        allocation.expiring_carryover_days = 0

                is_accrual_date = allocation.nextcall == period_end or allocation.nextcall == current_level_last_date
                if not allocation.already_accrued and (is_accrual_date or on_level_transition) and \
                        allocation.accrual_plan_id.accrued_gain_time == 'start':
                    start_date = _get_period_start_date(allocation, period_start, current_level, current_level_idx, level_ids, first_level_start_date)
                    allocation.with_context({'start_date': start_date})._add_days_to_allocation(
                        current_level, current_level_maximum_leave, leaves_taken, period_start, period_end)

                if allocation.nextcall == carryover_date:
                    allocation.last_executed_carryover_date = carryover_date
                    if current_level.action_with_unused_accruals == 'lost' or current_level.carryover_options == 'limited':
                        allocated_days_left = allocation.number_of_days - leaves_taken
                        allocation_max_days = 0 # default if unused_accrual are lost
                        if current_level.carryover_options == 'limited':
                            if current_level.added_value_type == 'day':
                                postpone_max_days = current_level.postpone_max_days
                            else:
                                postpone_max_days = current_level.postpone_max_days / allocation.employee_id._get_hours_per_day(allocation.date_from)
                            allocation_max_days = min(postpone_max_days, allocated_days_left)
                        allocation.number_of_days = min(allocation.number_of_days, allocation_max_days) + leaves_taken
                    allocation.expiring_carryover_days = allocation.number_of_days
                    # print(f'Applied carryover for {allocation.nextcall} - {allocation.number_of_days}')

                if not allocation.already_accrued and (is_accrual_date or on_level_transition)\
                        and allocation.accrual_plan_id.accrued_gain_time == 'end':
                    start_date = _get_period_start_date(allocation, period_start, current_level, current_level_idx, level_ids, first_level_start_date)
                    allocation.with_context({'start_date': start_date})._add_days_to_allocation(
                        current_level, current_level_maximum_leave, leaves_taken, period_start, period_end)

                if allocation.nextcall == carryover_date:
                    allocation.yearly_accrued_amount = 0

                # 1. When accrued_gain_time == 'start', all the days are accrued on the start of the accrual period. For example, if the accrual period
                #    is from 01/01/2023 to 01/01/2024, then the days will be accrued on 01/01/2023. Given that the carryover date will be >= the start of the accrual period
                #    (01/01/2023 in the example) the carryover policy should apply to any day accrued during the period from 01/01/2023 to 01/01/2024.
                # 2.However, if a level transistion occurred, the carryover policy should apply to the days that were accrued during the carryover level only.
                #   Any days accrued after the carryover level should be excluded.
                #   So, if carryover date was 01/06/2023, it should be applied to any day accrued between 01/01/2023 and 01/01/2024. If a level transition
                #   occurred on 01/09/2023 for example, then the carryover should be applied to any day accrued between 01/01/2023 and 01/09/2023.
                # 3. The following if block will handle the carryover for days accrued after carryover_date until carryover_period_end. Carryover period end is
                #    adjusted if a level transition occurred. The carryover for days accrued before carryover_date is handled above.
                if allocation.accrual_plan_id.accrued_gain_time == 'start' and allocation.last_executed_carryover_date:
                    last_carryover_date = allocation.last_executed_carryover_date
                    carryover_level, carryover_level_idx = allocation._get_current_accrual_plan_level_id(last_carryover_date)
                    carryover_period_start = carryover_level._get_previous_date(last_carryover_date)
                    carryover_period_end = carryover_level._get_next_date(last_carryover_date)
                    # Adjust carryover_period_end based on level_transition.
                    if carryover_level_idx < (len(level_ids) - 1) and allocation.accrual_plan_id.transition_mode == 'immediately':
                        next_level = level_ids[carryover_level_idx + 1]
                        carryover_level_last_date = allocation.date_from + get_timedelta(next_level.start_count, next_level.start_type)
                        carryover_period_end = min(carryover_period_end, carryover_level_last_date)
                    # Handle the special case for hourly/daily accruals. Carryover_period_end should be equal to last_carryover_date
                    # because the carryover period is just 1 day.
                    if carryover_level.frequency in carryover_level._get_hourly_frequencies() + ['daily']:
                        carryover_period_end = last_carryover_date
                    # Carryover policy should be only applied to the days accrued on period_end.
                    # Days accrued on level transition date aren't subject to the carryover policy.
                    # That is why (allocation.nextcall == period_end) is used instead of (is_accrual_date)
                    accrued = not allocation.already_accrued and allocation.nextcall == period_end
                    # If the days were accrued on the carryover period, then apply the carryover policy
                    # If allocation.actual_lastcall == carryover_period_start, it means this loop has already been run once (skip to avoid applying the carryover twice)
                    if accrued and last_carryover_date <= allocation.nextcall <= carryover_period_end and allocation.actual_lastcall != carryover_period_start:
                        if carryover_level.action_with_unused_accruals == 'lost' or carryover_level.carryover_options == 'limited':
                            allocation.last_executed_carryover_date = carryover_date
                            allocated_days_left = allocation.number_of_days - leaves_taken
                            postpone_max_days = current_level.postpone_max_days if current_level.added_value_type == 'day' \
                                else current_level.postpone_max_days / allocation.employee_id._get_hours_per_day(allocation.date_from)
                            allocated_days_left = allocation.number_of_days - leaves_taken
                            allocation_max_days = 0 # default if unused_accrual are lost
                            if current_level.carryover_options == 'limited':
                                postpone_max_days = current_level.postpone_max_days
                                allocation_max_days = min(postpone_max_days, allocated_days_left)
                            allocation.number_of_days = min(allocation.number_of_days, allocation_max_days) + leaves_taken

                if is_accrual_date:
                    allocation.lastcall = allocation.nextcall
                allocation.actual_lastcall = allocation.nextcall
                allocation.nextcall = nextcall
                allocation.already_accrued = False
                if force_period and allocation.nextcall > date_to:
                    allocation.nextcall = date_to
                    force_period = False

            # if plan.accrued_gain_time == 'start', process next period and set flag 'already_accrued', this will skip adding days
            # once, preventing double allocation.
            if allocation.accrual_plan_id.accrued_gain_time == 'start':
                # check that we are at the start of a period, not on a carry-over or level transition date
                levels = allocation.accrual_plan_id.level_ids
                level_starts = {level._get_level_transition_date(allocation.date_from): (i, level) for i, level in enumerate(levels)}
                current_level = level_starts.get(allocation.actual_lastcall, (None, None))[1] or current_level\
                    or allocation.accrual_plan_id.level_ids[0]
                period_start = current_level._get_previous_date(allocation.actual_lastcall)
                if allocation.actual_lastcall in {period_start, allocation.date_from} | set(level_starts.keys())\
                        or (allocation.actual_lastcall - get_timedelta(current_level.accrual_validity_count, current_level.accrual_validity_type)
                        in {period_start, allocation.date_from} | set(level_starts.keys())):
                    period_end = current_level._get_next_date(allocation.lastcall)
                    # Take level transition into account for the end_date
                    end_date = None
                    if allocation.accrual_plan_id.transition_mode == 'immediately':
                        for level_idx, level in enumerate(levels):
                            if level == current_level:
                                if level_idx < len(levels) - 1:
                                    end_date = min(period_end, levels[level_idx + 1]._get_level_transition_date(allocation.date_from))
                                break
                    if current_level.cap_accrued_time:
                        if current_level.added_value_type == "day":
                            current_level_maximum_leave = current_level.maximum_leave
                        else:
                            current_level_maximum_leave = current_level.maximum_leave / allocation.employee_id._get_hours_per_day(allocation.date_from)
                    leaves_taken = _get_leaves_taken(allocation)
                    ctx_allocation = allocation.with_context({'start_date': allocation.lastcall, 'end_date': end_date or period_end})
                    ctx_allocation._add_days_to_allocation(current_level, current_level_maximum_leave, leaves_taken, period_start, period_end)
                    allocation.already_accrued = True
=======
        if (start_period != start_date or end_period != end_date) and not level.accrual_plan_id.is_based_on_worked_time:
            period_days = (end_period - start_period)
            call_days = (end_date - start_date)
            period_prorata = min(1, call_days / period_days) if period_days else 1
        return added_value * period_prorata

    def _process_accrual_plans(self, date_to=False, force_period=False, log=True):
        """
        This method is part of the cron's process.
        The goal of this method is to retroactively apply accrual plan levels and progress from nextcall to date_to or today.
        If force_period is set, the accrual will run until date_to in a prorated way (used for end of year accrual actions).
        """
        def _get_leaves_taken(allocation):
            precomputed_allocations = allocation
            if context_precomputed := self.env.context.get('precomputed_allocations'):
                precomputed_allocations |= context_precomputed
            # By setting `precomputed_allocations`, avoid infinite loop (otherwise _get_consumed_leaves -> _get_future_leaves_on -> _process_accrual_plans -> ...)
            employee_days_per_allocation = allocation.employee_id.with_context(precomputed_allocations=precomputed_allocations)._get_consumed_leaves(
                allocation.work_entry_type_id, allocation.nextcall, ignore_future=True)[0]
            origin = allocation._origin
            leaves_taken = employee_days_per_allocation[origin.employee_id][origin.work_entry_type_id][origin]['leaves_taken']
            return leaves_taken

        def _get_period_start_date(allocation, period_start, current_level, current_level_idx, level_ids, first_level_start_date):
            start_date = period_start
            if current_level_idx > 0:
                prev_level_end = current_level._get_level_transition_date(allocation.date_from)
                if allocation.accrual_plan_id.transition_mode == 'end_of_accrual':
                    prev_level = level_ids[current_level_idx - 1]
                    # If period doesn't end on level transition then get next period end
                    if prev_level._get_previous_date(prev_level_end) != prev_level_end:
                        prev_level_end = level_ids[current_level_idx - 1]._get_next_date(prev_level_end)
                start_date = max(start_date, prev_level_end)
            else:
                start_date = max(start_date, first_level_start_date)

        date_to = date_to or fields.Date.context_today(self)
        already_accrued = {allocation.id: allocation.already_accrued or (allocation.number_of_days != 0 and allocation.accrual_plan_id.accrued_gain_time == 'start') for allocation in self}
        first_allocation = _("""This allocation have already ran once, any modification won't be effective to the days allocated to the employee. If you need to change the configuration of the allocation, delete and create a new one.""")
        for allocation in self:
            expiration_date = False
            if not allocation.accrual_plan_id:
                continue
            level_ids = allocation.accrual_plan_id.level_ids.sorted('sequence')
            if not level_ids:
                continue
            # "cache" leaves taken, as it gets recomputed every time allocation.number_of_days is assigned to. Without this,
            # every loop will take 1+ second. It can be removed if computes don't chain in a way to always reassign accrual plan
            # even if the value doesn't change. This is the best performance atm.
            first_level = level_ids[0]
            first_level_start_date = allocation.date_from + get_timedelta(first_level.start_count, first_level.start_type)
            allocation.already_accrued = already_accrued[allocation.id]
            # first time the plan is run, initialize nextcall and take carryover / level transition into account
            if not allocation.nextcall:
                # Accrual plan is not configured properly or has not started
                if date_to < first_level_start_date:
                    continue
                allocation.lastcall = max(allocation.lastcall, first_level_start_date) if allocation.lastcall else first_level_start_date
                allocation.actual_lastcall = allocation.lastcall
                allocation.nextcall = first_level._get_next_date(allocation.lastcall)
                # adjust nextcall for carryover
                carryover_date = allocation._get_carryover_date(allocation.nextcall)
                allocation.nextcall = min(carryover_date, allocation.nextcall)
                # adjust nextcall for level_transition
                if len(level_ids) > 1:
                    second_level_start_date = allocation.date_from + get_timedelta(level_ids[1].start_count, level_ids[1].start_type)
                    allocation.nextcall = min(second_level_start_date, allocation.nextcall)
                if log:
                    allocation._message_log(body=first_allocation)
            (current_level, current_level_idx) = (False, 0)
            current_level_maximum_leave = 0.0
            # all subsequent runs, at every loop:
            # get current level and normal period boundaries, then set nextcall, adjusted for level transition and carryover
            # add days, trimmed if there is a maximum_leave
            while allocation.nextcall <= date_to:
                if allocation.work_entry_type_id.unit_of_measure == 'day':
                    leaves_taken = _get_leaves_taken(allocation)
                else:
                    leaves_taken = _get_leaves_taken(allocation) / allocation.employee_id._get_hours_per_day(allocation.nextcall or allocation.date_from)
                (current_level, current_level_idx) = allocation._get_current_accrual_plan_level_id(allocation.nextcall)
                if not current_level:
                    break
                if current_level.cap_accrued_time:
                    if current_level.added_value_type == "day":
                        current_level_maximum_leave = current_level.maximum_leave
                    else:
                        current_level_maximum_leave = current_level.maximum_leave / allocation.employee_id._get_hours_per_day(allocation.nextcall or allocation.date_from)
                nextcall = current_level._get_next_date(allocation.nextcall)
                # print(f'nextcall: {nextcall}')
                period_start = current_level._get_previous_date(allocation.lastcall)
                period_end = current_level._get_next_date(allocation.lastcall)
                # There are 3 cases where nextcall could be closer than the normal period:
                # 1. Passing from one level to another, if mode is set to 'immediately'
                current_level_last_date = False
                on_level_transition = False
                if current_level_idx < (len(level_ids) - 1) and allocation.accrual_plan_id.transition_mode == 'immediately':
                    next_level = level_ids[current_level_idx + 1]
                    current_level_last_date = allocation.date_from + get_timedelta(next_level.start_count, next_level.start_type)
                    if allocation.nextcall != current_level_last_date:
                        nextcall = min(nextcall, current_level_last_date)
                    else:
                        on_level_transition = True
                # 2. On carry-over date
                carryover_date = allocation._get_carryover_date(allocation.nextcall)
                if allocation.nextcall < carryover_date < nextcall:
                    nextcall = min(nextcall, carryover_date)

                if current_level.accrual_validity:
                    # 3. On carried over days expiration date
                    expiration_date = allocation.carried_over_days_expiration_date
                    # - not expiration_date -> expiration_date needs to be initialized.
                    # - allocation.nextcall > expiration_date -> the expiration date has passed and the new one should be computed.
                    # - allocation.expiring_carryover_days == 0 -> If the carryover date of the accrual plan was changed or if a level
                    #   transition occurred, then the expiration date needs to be updated. However, if allocation.expiring_carryover_days != 0,
                    #   then this means that some days will expire on expiration_date and that expiration date should be respected and
                    #   Expiration date will be updated correctly when allocation.nextcall is greater than expiration_date.
                    if not expiration_date or allocation.nextcall > expiration_date or allocation.expiring_carryover_days == 0:
                        expiration_date = carryover_date + relativedelta(**{current_level.accrual_validity_type + 's': current_level.accrual_validity_count})
                        allocation.carried_over_days_expiration_date = expiration_date
                    if allocation.nextcall < expiration_date < nextcall:
                        nextcall = expiration_date
                    if allocation.nextcall == expiration_date:
                        # Given that allocation.number_of_days = employee time off balance + leaves_taken. So,
                        # the leaves_taken are included in allocation.number_of_days.
                        # Also, allocation.expiring_carryover_days includes the leaves_taken before the carryover date
                        # and allocation.leaves_taken includes all the leaves_taken before the carryover date + all the leaves_taken
                        # between the carryover date and the expiration_date. So, the number of expiring days will be
                        # allocation.expiring_carryover_days - allocation.leaves_taken or 0 if all the expiring days were used
                        # to take time off.
                        # This ensures that only the days that weren't used to take time off will expire.
                        expiring_days = max(0, allocation.expiring_carryover_days - leaves_taken)
                        allocation.number_of_days = max(0, allocation.number_of_days - expiring_days)
                        allocation.expiring_carryover_days = 0

                is_accrual_date = allocation.nextcall == period_end or allocation.nextcall == current_level_last_date
                if not allocation.already_accrued and (is_accrual_date or on_level_transition) and \
                        allocation.accrual_plan_id.accrued_gain_time == 'start':
                    start_date = _get_period_start_date(allocation, period_start, current_level, current_level_idx, level_ids, first_level_start_date)
                    allocation.with_context({'start_date': start_date})._add_days_to_allocation(
                        current_level, current_level_maximum_leave, leaves_taken, period_start, period_end)

                if allocation.nextcall == carryover_date:
                    allocation.last_executed_carryover_date = carryover_date
                    if current_level.action_with_unused_accruals == 'lost' or current_level.carryover_options == 'limited':
                        allocated_days_left = allocation.number_of_days - leaves_taken
                        allocation_max_days = 0 # default if unused_accrual are lost
                        if current_level.carryover_options == 'limited':
                            if current_level.added_value_type == 'day':
                                postpone_max_days = current_level.postpone_max_days
                            else:
                                postpone_max_days = current_level.postpone_max_days / allocation.employee_id._get_hours_per_day(allocation.date_from)
                            allocation_max_days = min(postpone_max_days, allocated_days_left)
                        allocation.number_of_days = min(allocation.number_of_days, allocation_max_days) + leaves_taken
                    allocation.expiring_carryover_days = allocation.number_of_days
                    # print(f'Applied carryover for {allocation.nextcall} - {allocation.number_of_days}')

                if not allocation.already_accrued and (is_accrual_date or on_level_transition)\
                        and allocation.accrual_plan_id.accrued_gain_time == 'end':
                    start_date = _get_period_start_date(allocation, period_start, current_level, current_level_idx, level_ids, first_level_start_date)
                    allocation.with_context({'start_date': start_date})._add_days_to_allocation(
                        current_level, current_level_maximum_leave, leaves_taken, period_start, period_end)

                if allocation.nextcall == carryover_date:
                    allocation.yearly_accrued_amount = 0

                # 1. When accrued_gain_time == 'start', all the days are accrued on the start of the accrual period. For example, if the accrual period
                #    is from 01/01/2023 to 01/01/2024, then the days will be accrued on 01/01/2023. Given that the carryover date will be >= the start of the accrual period
                #    (01/01/2023 in the example) the carryover policy should apply to any day accrued during the period from 01/01/2023 to 01/01/2024.
                # 2.However, if a level transistion occurred, the carryover policy should apply to the days that were accrued during the carryover level only.
                #   Any days accrued after the carryover level should be excluded.
                #   So, if carryover date was 01/06/2023, it should be applied to any day accrued between 01/01/2023 and 01/01/2024. If a level transition
                #   occurred on 01/09/2023 for example, then the carryover should be applied to any day accrued between 01/01/2023 and 01/09/2023.
                # 3. The following if block will handle the carryover for days accrued after carryover_date until carryover_period_end. Carryover period end is
                #    adjusted if a level transition occurred. The carryover for days accrued before carryover_date is handled above.
                if allocation.accrual_plan_id.accrued_gain_time == 'start' and allocation.last_executed_carryover_date:
                    last_carryover_date = allocation.last_executed_carryover_date
                    carryover_level, carryover_level_idx = allocation._get_current_accrual_plan_level_id(last_carryover_date)
                    carryover_period_start = carryover_level._get_previous_date(last_carryover_date)
                    carryover_period_end = carryover_level._get_next_date(last_carryover_date)
                    # Adjust carryover_period_end based on level_transition.
                    if carryover_level_idx < (len(level_ids) - 1) and allocation.accrual_plan_id.transition_mode == 'immediately':
                        next_level = level_ids[carryover_level_idx + 1]
                        carryover_level_last_date = allocation.date_from + get_timedelta(next_level.start_count, next_level.start_type)
                        carryover_period_end = min(carryover_period_end, carryover_level_last_date)
                    # Handle the special case for hourly/daily accruals. Carryover_period_end should be equal to last_carryover_date
                    # because the carryover period is just 1 day.
                    if carryover_level.frequency in carryover_level._get_hourly_frequencies() + ['daily']:
                        carryover_period_end = last_carryover_date
                    # Carryover policy should be only applied to the days accrued on period_end.
                    # Days accrued on level transition date aren't subject to the carryover policy.
                    # That is why (allocation.nextcall == period_end) is used instead of (is_accrual_date)
                    accrued = not allocation.already_accrued and allocation.nextcall == period_end
                    # If the days were accrued on the carryover period, then apply the carryover policy
                    # If allocation.actual_lastcall == carryover_period_start, it means this loop has already been run once (skip to avoid applying the carryover twice)
                    if accrued and last_carryover_date <= allocation.nextcall <= carryover_period_end and allocation.actual_lastcall != carryover_period_start:
                        if carryover_level.action_with_unused_accruals == 'lost' or carryover_level.carryover_options == 'limited':
                            allocation.last_executed_carryover_date = carryover_date
                            allocated_days_left = allocation.number_of_days - leaves_taken
                            postpone_max_days = current_level.postpone_max_days if current_level.added_value_type == 'day' \
                                else current_level.postpone_max_days / allocation.employee_id._get_hours_per_day(allocation.date_from)
                            allocated_days_left = allocation.number_of_days - leaves_taken
                            allocation_max_days = 0 # default if unused_accrual are lost
                            if current_level.carryover_options == 'limited':
                                postpone_max_days = current_level.postpone_max_days
                                allocation_max_days = min(postpone_max_days, allocated_days_left)
                            allocation.number_of_days = min(allocation.number_of_days, allocation_max_days) + leaves_taken

                if is_accrual_date:
                    allocation.lastcall = allocation.nextcall
                allocation.actual_lastcall = allocation.nextcall
                allocation.nextcall = nextcall
                allocation.already_accrued = False
                if force_period and allocation.nextcall > date_to:
                    allocation.nextcall = date_to
                    force_period = False

            # if plan.accrued_gain_time == 'start', process next period and set flag 'already_accrued', this will skip adding days
            # once, preventing double allocation.
            if allocation.accrual_plan_id.accrued_gain_time == 'start' and not allocation.already_accrued:
                # check that we are at the start of a period, not on a carry-over or level transition date
                levels = allocation.accrual_plan_id.level_ids
                level_starts = {level._get_level_transition_date(allocation.date_from): (i, level) for i, level in enumerate(levels)}
                current_level = level_starts.get(allocation.actual_lastcall, (None, None))[1] or current_level\
                    or allocation.accrual_plan_id.level_ids[0]
                period_start = current_level._get_previous_date(allocation.actual_lastcall)
                if allocation.actual_lastcall in {period_start, allocation.date_from} | set(level_starts.keys())\
                        or (allocation.actual_lastcall - get_timedelta(current_level.accrual_validity_count, current_level.accrual_validity_type)
                        in {period_start, allocation.date_from} | set(level_starts.keys())):
                    period_end = current_level._get_next_date(allocation.lastcall)
                    # Take level transition into account for the end_date
                    end_date = None
                    if allocation.accrual_plan_id.transition_mode == 'immediately':
                        for level_idx, level in enumerate(levels):
                            if level == current_level:
                                if level_idx < len(levels) - 1:
                                    end_date = min(period_end, levels[level_idx + 1]._get_level_transition_date(allocation.date_from))
                                break
                    if current_level.cap_accrued_time:
                        if current_level.added_value_type == "day":
                            current_level_maximum_leave = current_level.maximum_leave
                        else:
                            current_level_maximum_leave = current_level.maximum_leave / allocation.employee_id._get_hours_per_day(allocation.date_from)
                    leaves_taken = _get_leaves_taken(allocation)
                    ctx_allocation = allocation.with_context({'start_date': allocation.lastcall, 'end_date': end_date or period_end})
                    ctx_allocation._add_days_to_allocation(current_level, current_level_maximum_leave, leaves_taken, period_start, period_end)
                    allocation.already_accrued = True
>>>>>>> 522bc6b84e84733068f2ef941d7c354a48ea500a

    @api.model
    def _get_days_after_expiration(self, allocation_data):
        """Return ``allocated_duration`` once the carried over time not taken has expired.

        Accrual inconsistent.

        :param dict allocation_data: accrual data, see :meth:`_process_accrual_plans`
        :rtype: float
        """
        expiring_days = allocation_data['previous_carryover_allocated_duration'] - allocation_data['leaves_taken']
        return max(allocation_data['allocated_duration'] - expiring_days, allocation_data['leaves_taken'])

    def _process_carryover_date(self, allocation_data, current_level, carryover_date):
        """Apply the carry-over policy of the level on its carry-over date.

        Accrual inconsistent. Unused time is lost (``action_with_unused_accruals = 'lost'``),
        kept, or kept up to ``max_carriedover_duration``; with ``accrual_validity``, the time
        carried over expires after the validity period (``carried_over_days_expiration_date``).

        :param dict allocation_data: accrual data, see :meth:`_process_accrual_plans`
        :param current_level: ``hr.leave.accrual.level`` in effect
        :param datetime.date carryover_date: the carry-over date
        """
        self.ensure_one()
        if current_level.action_with_unused_accruals == 'lost' or not self.accrual_plan_id.can_be_carryover:
            allocation_data['allocated_duration'] = allocation_data['leaves_taken']
        else:
            if current_level.accrual_validity:
                allocation_data['carried_over_days_expiration_date'] = carryover_date + relativedelta(
                    **{current_level.accrual_validity_type + 's': current_level.accrual_validity_count})

            if current_level.carryover_options == 'limited':
                left_allocated_duration = allocation_data['allocated_duration'] - allocation_data['leaves_taken']
                max_carriedover_duration = self._convert_to_type_request_unit(
                    current_level.max_carriedover_duration, current_level.added_value_type, allocation_data)
                carriedover_duration = min(max_carriedover_duration, left_allocated_duration)
                allocation_data['allocated_duration'] = carriedover_duration + allocation_data['leaves_taken']
        allocation_data['previous_carryover_allocated_duration'] = allocation_data['allocated_duration']

    def _process_accrual_start(self, allocation_data, current_level, next_accrual):
        """Accrue the period starting on ``allocation_data['nextcall']``, if it is an accrual date.

        Accrual inconsistent. For plans accruing at the start of the period
        (``accrued_gain_time = 'start'``).

        :param dict allocation_data: accrual data, see :meth:`_process_accrual_plans`
        :param current_level: ``hr.leave.accrual.level`` accruing
        :param datetime.date next_accrual: next accrual date
        """
        self.ensure_one()
        period_start = current_level._get_previous_date(allocation_data['nextcall'])
        current_lvl_start_date = current_level._get_start_date(self.date_from)
        if allocation_data['nextcall'] == period_start or allocation_data['nextcall'] == current_lvl_start_date:
            accrual_start_date = allocation_data['nextcall']
            accrual_end_date = next_accrual
            period_end = current_level._get_next_date(allocation_data['nextcall'])
            if current_level.frequency not in current_level._get_hourly_frequencies() + ['daily']:
                accrual_end_date -= relativedelta(days=1)
                period_end -= relativedelta(days=1)
            self._add_days_to_allocation(allocation_data, current_level, period_start, period_end, accrual_start_date, accrual_end_date)

    def _process_accrual_end(self, allocation_data, current_level, current_level_idx, first_level_start_date):
        """Accrue the period ending on ``allocation_data['nextcall']``, if it is an accrual date.

        Accrual inconsistent. For plans accruing at the end of the period
        (``accrued_gain_time = 'end'``).

        :param dict allocation_data: accrual data, see :meth:`_process_accrual_plans`
        :param current_level: ``hr.leave.accrual.level`` accruing
        :param int current_level_idx: index of the level
        :param datetime.date first_level_start_date: start of the first level
        """
        self.ensure_one()
        next_date = current_level._get_next_date(allocation_data['lastcall'])
        current_level_last_date = self._get_next_lvl_start(current_level_idx)
        if allocation_data['nextcall'] == next_date or allocation_data['nextcall'] == current_level_last_date:
            accrual_start_date = allocation_data['last_accrual'] or first_level_start_date
            accrual_end_date = allocation_data['nextcall']
            period_start = current_level._get_previous_date(allocation_data['lastcall'])
            period_end = next_date
            if current_level.frequency not in current_level._get_hourly_frequencies() + ['daily']:
                accrual_end_date -= relativedelta(days=1)
                period_end -= relativedelta(days=1)
            self._add_days_to_allocation(allocation_data, current_level, period_start, period_end, accrual_start_date, accrual_end_date)

    def _has_expiring_days(self, allocation_data):
        """Tell whether carried over time is still to expire after ``nextcall``.

        Accrual inconsistent.

        :rtype: bool
        """
        self.ensure_one()
        expiration_date = allocation_data['carried_over_days_expiration_date']
        return allocation_data['nextcall'] and expiration_date and allocation_data['nextcall'] <= expiration_date

    def _init_accrual_calls(self, allocation_data):
        """Initialize ``last_accrual``, ``lastcall`` and ``nextcall`` for a first accrual run.

        Accrual inconsistent. ``lastcall`` is the start of the first level; ``nextcall`` is the
        same date when accruing at the start of the period, else the first accrual, carry-over
        or level transition date.

        :param dict allocation_data: accrual data, updated in place
        """
        self.ensure_one()
        first_level = self.accrual_plan_id.level_ids[0]
        lastcall = first_level._get_start_date(self.date_from)
        if self.accrual_plan_id.accrued_gain_time == 'start':
            nextcall = lastcall
        else:
            nextcall = first_level._get_next_date(lastcall)
            if self.accrual_plan_id.can_be_carryover:
                carryover_date = self._get_next_carryover_date(lastcall)
                nextcall = min(carryover_date, nextcall)
            if len(self.accrual_plan_id.level_ids) > 1:
                second_level_start_date = self._get_next_lvl_start(level_idx=0)
                nextcall = min(second_level_start_date, nextcall)
        allocation_data['last_accrual'] = None
        allocation_data['lastcall'] = lastcall
        allocation_data['nextcall'] = nextcall

    def _get_lvls_boundaries(self) -> list[date] | None:
        """Return the start date of each level of the accrual plan for this allocation.

        A level starts ``start_count`` ``start_type`` after ``date_from``; with the transition
        mode ``'end_of_accrual'``, the levels after the first one start on their first accrual
        date on or after that date.

        :return: one date per level, in order
        :rtype: list[datetime.date] | None
        """
        self.ensure_one()
        if self.accrual_plan_id.transition_mode == 'immediately':
            return self.accrual_plan_id.level_ids.mapped(lambda lvl: lvl._get_start_date(self.date_from))

        boundaries = [self.accrual_plan_id.level_ids[0]._get_start_date(self.date_from)]
        for level in self.accrual_plan_id.level_ids[1:]:
            expected_lvl_start = level._get_start_date(self.date_from)
            lvl_start = level._get_next_date(expected_lvl_start + relativedelta(days=-1))
            boundaries.append(lvl_start)
        return boundaries

    def _get_next_lvl_start(self, level_idx):
        """Return the start date of the level following ``level_idx``, ``None`` for the last one.

        :rtype: datetime.date or None
        """
        self.ensure_one()
        lvls_boundaries = self._get_lvls_boundaries()
        if level_idx == len(lvls_boundaries) - 1:
            return None
        return lvls_boundaries[level_idx + 1]

    def _process_accrual_plans(self, date_to=None, precomputed_allocations={}):
        """Compute the accrual of the allocations up to ``date_to``, without writing.

        Runs every accrual event (accrual dates, level transitions, carry-over dates, expiration
        of the carried over time) from ``nextcall`` up to ``date_to`` (today by default), from
        the values stored on the allocation or from ``precomputed_allocations``. Allocations
        without accrual plan are left out.

        :param datetime.date date_to: last day to process
        :param dict precomputed_allocations: ``{allocation: allocation_data}`` to start from,
            instead of the stored values
        :return: ``{allocation: allocation_data}`` where ``allocation_data`` holds
            ``last_accrual``, ``lastcall``, ``nextcall``, ``carried_over_days_expiration_date``
            (dates), ``allocated_duration``, ``yearly_accrued_duration``,
            ``previous_carryover_allocated_duration`` and ``leaves_taken`` (floats in
            ``type_request_unit``)
        :rtype: dict
        """
        def _get_leaves_taken(allocation, allocation_data):
            if len(precomputed_allocations):
                allocations = dict(precomputed_allocations)
                allocations[allocation] = allocation_data
            else:
                allocations = {allocation: allocation_data}
            # By setting `precomputed_allocations`, avoid infinite loop (otherwise _get_consumed_leaves -> _get_additionnal_future_leaves_on -> _process_accrual_plans -> ...)
            employee_days_per_allocation = allocation.employee_id._get_consumed_leaves(
                allocation.work_entry_type_id, allocation_data['nextcall'], ignore_future=True,
                precomputed_allocations=allocations)[0]
            primary_unit = 'hours' if allocation.work_entry_type_id.unit_of_measure == 'hour' else 'days'
            leaves_taken = employee_days_per_allocation[allocation.employee_id][allocation.work_entry_type_id][allocation][f'{primary_unit}_leaves_taken']
            return allocation._convert_to_type_request_unit(
                leaves_taken, allocation.work_entry_type_id.unit_of_measure or 'day', allocation_data)

        accrual_allocations = self.filtered('accrual_plan_id')
        precomputed_alloc_recordset = accrual_allocations.filtered(lambda alloc: alloc in precomputed_allocations)
        allocations_data = (accrual_allocations - precomputed_alloc_recordset)._get_accrual_allocation_data()
        allocations_data.update({allocation: dict(precomputed_allocations[allocation]) for allocation in precomputed_allocations})
        accrual_plan_with_levels = accrual_allocations.filtered('accrual_plan_id.level_ids')
        for allocation in accrual_plan_with_levels:
            allocation_data = allocations_data[allocation]
            level_ids = allocation.accrual_plan_id.level_ids
            first_level = level_ids[0]
            first_level_start_date = first_level._get_start_date(allocation.date_from)
            date_to = date_to or date.today()
            if date_to < first_level_start_date:
                allocation_data['leaves_taken'] = 0
                continue

            if not allocation_data['nextcall']:
                # First time the plan is run for this allocation
                allocation._init_accrual_calls(allocation_data)

            while allocation_data['nextcall'] <= date_to:
                allocation_data['leaves_taken'] = _get_leaves_taken(allocation, allocation_data)
                plan_levels = allocation._get_current_accrual_plan_level_idx_for_accrual(allocation_data['nextcall'])
                (current_level, current_level_idx), (accrual_level, accrual_level_idx) = plan_levels["current_level"], plan_levels["accrual_level"]
                nextcall = current_level._get_next_date(allocation_data['nextcall'])

                # There are 3 more accrual "events" (added to the start-end of each period of each level):
                # Level transition, carryover date and carriedover expiring days date
                # 1. Take level transition into account
                current_level_last_date = allocation._get_next_lvl_start(current_level_idx)
                if current_level_last_date and allocation_data['nextcall'] < current_level_last_date:
                    nextcall = min(nextcall, current_level_last_date)

                next_accrual = nextcall
                carryover_date = allocation._get_next_carryover_date(allocation_data['nextcall'])
                # 2. Take carryover date into account
                if allocation_data['nextcall'] == carryover_date and allocation_data['nextcall'] != allocation.date_from \
                        and allocation_data['nextcall'] != first_level_start_date:
                    allocation._process_carryover_date(allocation_data, current_level, carryover_date)
                elif allocation_data['nextcall'] != carryover_date:
                    nextcall = min(nextcall, carryover_date)

                if allocation._has_expiring_days(allocation_data) and allocation_data['carried_over_days_expiration_date'] > allocation_data['nextcall']:
                    nextcall = min(allocation_data['carried_over_days_expiration_date'], nextcall)

                if current_level.accrual_validity or allocation._has_expiring_days(allocation_data):
                    # 3. Take expiring days into account
                    if allocation_data['nextcall'] == allocation_data['carried_over_days_expiration_date']:
                        allocation_data['allocated_duration'] = allocation._get_days_after_expiration(allocation_data)

                if allocation.accrual_plan_id.accrued_gain_time == 'start':
                    if allocation_data['nextcall'] == carryover_date:
                        allocation_data['yearly_accrued_duration'] = 0
                    allocation._process_accrual_start(allocation_data, accrual_level, next_accrual)
                else:
                    allocation._process_accrual_end(
                        allocation_data, accrual_level, accrual_level_idx, first_level_start_date)
                    if allocation_data['nextcall'] == carryover_date:
                        allocation_data['yearly_accrued_duration'] = 0

                allocation_data['lastcall'] = allocation_data['nextcall']
                allocation_data['nextcall'] = nextcall

            if allocation_data['leaves_taken'] is None:
                allocation_data['leaves_taken'] = _get_leaves_taken(allocation, allocation_data)

        for allocation in (accrual_allocations - accrual_plan_with_levels):
            allocations_data[allocation]['leaves_taken'] = _get_leaves_taken(allocation, allocations_data[allocation])

        return allocations_data

    def _get_accrual_allocation_data(self):
        """Return the accrual data of the allocations, read from their fields.

        :return: ``{allocation: allocation_data}``, see :meth:`_process_accrual_plans`;
            ``leaves_taken`` is ``None``
        :rtype: dict
        """
        allocation_data = {}
        for allocation in self:
            allocation_data[allocation] = {
                'last_accrual': allocation.last_accrual,
                'lastcall': allocation.lastcall,
                'nextcall': allocation.nextcall,
                'allocated_duration': allocation._convert_to_type_request_unit(allocation.number_of_days, 'day'),
                'yearly_accrued_duration': allocation._convert_to_type_request_unit(allocation.yearly_accrued_days, 'day'),
                'carried_over_days_expiration_date': allocation.carried_over_days_expiration_date,
                'previous_carryover_allocated_duration':
                    allocation._convert_to_type_request_unit(allocation.previous_carryover_number_of_days, 'day'),
                # -------- Fields that won't be written on the allocation (see _update_accrual)
                'leaves_taken': None,
            }
        return allocation_data

    def _update_accrual(self, date_to=None):
        """Run the accrual plans of the allocations up to ``date_to`` and write the result.

        Writes ``number_of_days`` (the credit of the allocation) and the accrual fields
        (``last_accrual``, ``lastcall``, ``nextcall``, ``yearly_accrued_days``,
        ``previous_carryover_number_of_days``, ``carried_over_days_expiration_date``) computed
        by :meth:`_process_accrual_plans`. Called daily by the cron on
        :meth:`_get_to_update_accrual_allocations`.

        :param datetime.date date_to: last day to process, today by default
        """
        allocations_data = self._process_accrual_plans(date_to)
        to_update_fields = ('last_accrual', 'lastcall', 'nextcall', 'carried_over_days_expiration_date')
        for allocation in self:
            values = allocations_data[allocation]
            to_update_values = {field: values[field] for field in to_update_fields}
            to_update_values.update({
                'yearly_accrued_days':
                    allocation._convert_from_type_request_unit(values['yearly_accrued_duration'], 'day', values),
                'previous_carryover_number_of_days':
                    allocation._convert_from_type_request_unit(values['previous_carryover_allocated_duration'], 'day', values),
            })
            to_update_values['number_of_days'] = allocation._convert_from_type_request_unit(values['allocated_duration'], 'day', values)
            allocation.write(to_update_values)

    @api.model
    def _get_to_update_accrual_allocations(self):
        """Return the allocations the accrual cron must update.

        Validated accrual allocations valid today, whose ``nextcall`` is not set or is due.

        :rtype: hr.leave.allocation
        """
        today = fields.Date.context_today(self)
        return self.search([
            ('state', '=', 'validate'),
            ('accrual_plan_id', '!=', False),
            ('date_from', '<=', today),
            '|', ('date_to', '=', False), ('date_to', '>=', today),
            '|', ('nextcall', '=', False), ('nextcall', '<=', today),
        ])

    def _get_additionnal_future_leaves_on(self, accrual_date, allocations_data={}):
        """Return the time the accrual will add between now and ``accrual_date``.

        Possibly accrual inconsistent. ``0`` for past dates, non accrual or non validated
        allocations, and allocations expired on ``accrual_date``.

        :param datetime.date accrual_date: future date
        :param dict allocations_data: ``{allocation: allocation_data}``; when the allocation is
            in it, the gain is computed from these data instead of the stored values
        :return: added duration, in the ``unit_of_measure`` of the type
        :rtype: float
        """
        self.ensure_one()
        if not accrual_date or accrual_date <= date.today():
            return 0

        if self in allocations_data:
            allocation_data = allocations_data[self]
            nextcall = allocation_data['nextcall']
        else:
            allocation_data = {}
            nextcall = self.nextcall
        if not (self.accrual_plan_id
                and self.state == 'validate'
                and (not self.date_to or self.date_to > accrual_date)
                and (not nextcall or nextcall <= accrual_date)):
            return 0

        future_alloc_data = self.sudo()._process_accrual_plans(accrual_date, precomputed_allocations=allocations_data)[self]
        if 'allocated_duration' in allocation_data:
            current_allocated_duration = self._convert_from_type_request_unit(
                allocation_data['allocated_duration'], self.work_entry_type_id.unit_of_measure, allocation_data)
        else:
            current_allocated_duration = self._convert_duration(self.number_of_days, 'day', self.work_entry_type_id.unit_of_measure)
        future_allocated_duration = self._convert_from_type_request_unit(
            future_alloc_data['allocated_duration'], self.work_entry_type_id.unit_of_measure, allocation_data)
        return float_round(future_allocated_duration - current_allocated_duration, precision_digits=2)

    def _get_next_states_by_state(self):
        """Return the states the current user can move the allocation to, from each state.

        Same rules as for time off; types without validation can always be approved.

        :return: ``{state: set(next_states)}``
        :rtype: dict
        """
        self.ensure_one()
        state_result = {
            'confirm': set(),
            'validate1': set(),
            'validate': set(),
            'refuse': set(),
        }
        validation_type = self.validation_type

        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user')
        is_time_off_manager = self.employee_id.leave_manager_id == self.env.user

        if is_officer:
            if validation_type == 'both':
                state_result['confirm'].add('validate1')
                state_result['refuse'].add('validate1')
            state_result['validate1'].update({'confirm', 'validate', 'refuse'})
            state_result['confirm'].update({'validate', 'refuse'})
            state_result['validate'].update({'confirm', 'refuse'})
            state_result['refuse'].update({'confirm', 'validate'})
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

        if validation_type == 'no_validation':
            state_result['confirm'].add('validate')
        return state_result

    ####################################################
    # ORM Overrides methods
    ####################################################

    def onchange(self, values, field_names, fields_spec):
        # Try to force the work_entry_type display_name when creating new records
        # This is called right after pressing create and returns the display_name for
        # most fields in the view.
        if values and 'employee_id' in fields_spec and 'employee_id' not in self.env.context:
            employee_id = get_employee_from_context(values, self.env.context, self.env.user.employee_id.id)
            self = self.with_context(employee_id=employee_id)
        return super().onchange(values, field_names, fields_spec)

    @api.depends('employee_id', 'work_entry_type_id', 'type_request_unit', 'number_of_days')
    def _compute_display_name(self):
        for allocation in self:
            allocation.display_name = _("Allocation of %(work_entry_type)s: %(amount).2f %(unit)s to %(target)s",
                work_entry_type=allocation.work_entry_type_id.sudo().name,
                amount=allocation.number_of_hours if allocation.type_request_unit == 'hour' else allocation.number_of_days,
                unit=_('hours') if allocation.type_request_unit == 'hour' else _('days'),
                target=allocation.employee_id.name,
            )

    def add_follower(self, employee_id):
        employee = self.env['hr.employee'].browse(employee_id)
        if employee.user_id:
            self.message_subscribe(partner_ids=employee.user_id.partner_id.ids)

    @api.model_create_multi
    def create(self, vals_list):
        """Create allocations in ``'confirm'`` and start their approval.

        Types without validation are approved at once.

        :raise UserError: when another state is given
        """
        for values in vals_list:
            if 'state' in values and values['state'] != 'confirm':
                raise UserError(_('Incorrect state for new allocation'))
            employee_id = values.get('employee_id', False)
            if not values.get('department_id'):
                values.update({'department_id': self.env['hr.employee'].sudo().browse(employee_id).department_id.id})
        allocations = super(HrLeaveAllocation, self.with_context(mail_create_nosubscribe=True)).create(vals_list)
        for allocation in allocations:
            partners_to_subscribe = set()
            if allocation.employee_id.user_id:
                partners_to_subscribe.add(allocation.employee_id.user_id.partner_id.id)
            if allocation.validation_type == 'hr':
                partners_to_subscribe.add(allocation.employee_id.sudo().parent_id.user_id.partner_id.id)
                partners_to_subscribe.add(allocation.employee_id.leave_manager_id.partner_id.id)
            allocation.message_subscribe(partner_ids=tuple(partners_to_subscribe))
            if not self.env.context.get('import_file'):
                allocation.activity_update()
            if allocation.validation_type == 'no_validation' and allocation.state == 'confirm':
                allocation.action_approve()
        return allocations

    def write(self, vals):
        """Write on allocations, checking the state transitions.

        :raise ValidationError: when the change reduces the balance below the time already
            taken (beyond the negative cap of the type)
        """
        if 'name' not in vals and any(fname in vals for fname in (
            'work_entry_type_id', 'accrual_plan_id', 'number_of_days', 'number_of_days_display', 'number_of_hours', 'employee_id',
        )):
            # evaluate is_name_custom while the name still matches the current values (once they change, a generated name no longer matches its title); reading the name first applies a pending recompute with the old flag
            self.mapped('name')
            self.invalidate_recordset(['is_name_custom'])
            self.mapped('is_name_custom')
        values = vals
        employee_id = values.get('employee_id', False)
        if values.get('state'):
            self._check_approval_update(values['state'])

        self.add_follower(employee_id)

        tracked_fields = {'number_of_days_display', 'number_of_hours', 'state', 'date_to'}
        tracked_updates = tracked_fields.intersection(values)
        if not tracked_updates or self.env.context.get('time_rule_deduction'):
            return super().write(values)

        def total_excess(extra_data):
            excess_days = extra_data.get('excess_days', {})
            total = sum(leave_date['amount'] for leave_date in excess_days.values())
            return total - min(extra_data.get('exceeding_duration', 0), 0)

        previous_consumed_leaves = self.employee_id._get_consumed_leaves(work_entry_types=self.work_entry_type_id)
        result = super().write(values)
        consumed_leaves = self.employee_id._get_consumed_leaves(work_entry_types=self.work_entry_type_id)

        for allocation in self:
            current_extra_data = dict(consumed_leaves[1]).get(allocation.employee_id, {}) \
                .get(allocation.work_entry_type_id, {})
            previous_extra_data = dict(previous_consumed_leaves[1]).get(allocation.employee_id, {}) \
                .get(allocation.work_entry_type_id, {})
            total_current_excess = total_excess(current_extra_data)
            total_previous_excess = total_excess(previous_extra_data)

            if total_current_excess <= total_previous_excess:
                continue
            lt = allocation.work_entry_type_id
            if lt.allows_negative and total_current_excess <= lt.max_allowed_negative:
                continue
            raise ValidationError(
                _('You cannot reduce the duration below the duration of leaves already taken by the employee.'))

        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_if_correct_states(self):
        if self.env.context.get('allocation_skip_state_check'):
            return
        state_description_values = {elem[0]: elem[1] for elem in self._fields['state']._description_selection(self.env)}
        for allocation in self.filtered(lambda allocation: allocation.state not in ['confirm', 'refuse']):
            raise UserError(_('You cannot delete an allocation request which is in %s state.', state_description_values.get(allocation.state)))

    @api.ondelete(at_uninstall=False)
    def _unlink_if_no_leaves(self):
        if any(allocation.work_entry_type_id.requires_allocation and allocation.leaves_taken > 0 for allocation in self):
            raise UserError(_('You cannot delete an allocation request which has some validated leaves.'))

    def copy(self, default=None):
        new_allocations = super().copy(default)
        new_allocations.state = 'confirm'
        return new_allocations

    ####################################################
    # Business methods
    ####################################################

    def action_approve(self):
        """Approve the allocations: validate them, or give the first approval (``'validate1'``).

        :raise UserError: when the user can neither validate nor approve an allocation
        """
        current_employee = self.env.user.employee_id
        allocation_to_approve = self.env['hr.leave.allocation']
        allocation_to_validate = self.env['hr.leave.allocation']
        for allocation in self:
            if allocation.can_validate:
                allocation_to_validate += allocation
            elif allocation.can_approve:
                allocation_to_approve += allocation
            else:
                raise UserError(_('Allocation must be "To Approve" in order to approve it.'))

        allocation_to_approve.write({'state': 'validate1', 'approver_id': current_employee.id})
        allocation_to_validate._action_validate()
        self.activity_update()
        return True

    def _action_validate(self):
        """Set the allocations to ``'validate'`` and record the approvers."""
        current_employee = self.env.user.employee_id

        allocation_both = self.filtered(lambda allocation: allocation.validation_type == 'both')
        allocation_first_approve = allocation_both.filtered(lambda allocation: not allocation.approver_id)
        allocation_first_approve.write(
            {'state': 'validate', 'approver_id': current_employee.id, 'second_approver_id': current_employee.id}
        )
        (allocation_both - allocation_first_approve).write(
            {'state': 'validate', 'second_approver_id': current_employee.id}
        )
        (self - allocation_both).write({'state': 'validate', 'approver_id': current_employee.id})

    def action_refuse(self):
        """Refuse the allocations.

        :raise UserError: when an allocation is not ``'confirm'``, ``'validate1'`` or
            ``'validate'``
        """
        current_employee = self.env.user.employee_id
        if any(allocation.state not in ['confirm', 'validate', 'validate1'] for allocation in self):
            raise UserError(_('Allocation request must be confirmed, second approval or validated in order to refuse it.'))

        self.write({'state': 'refuse', 'approver_id': current_employee.id})
        self.activity_update()
        return True

    def _check_approval_update(self, state, raise_if_not_possible=True):
        """Check that the current user can move the allocations to ``state``.

        Only time off administrators can approve their own allocations (unless the type needs no
        validation). The superuser can do everything.

        :param str state: target state
        :param bool raise_if_not_possible: raise instead of returning ``False``
        :rtype: bool
        :raise UserError: when not possible and ``raise_if_not_possible``
        """
        if self.env.is_superuser():
            return True
        current_employee = self.env.user.employee_id
        is_administrator = self.env.user.has_group('hr_holidays.group_hr_holidays_manager')
        for allocation in self:
            is_time_off_manager = allocation.employee_id.leave_manager_id == self.env.user
            error_message = ""
            dict_all_possible_state = allocation._get_next_states_by_state()
            if allocation.state == state:
                error_message = _('You can\'t do the same action twice.')
            elif allocation.employee_id == current_employee and \
                allocation.work_entry_type_id.allocation_validation_type != 'no_validation' and not is_administrator:
                error_message = _('Only a time off Administrator can approve/refuse their own requests.')
            elif state not in dict_all_possible_state.get(allocation.state, {}):
                if state == 'confirm':
                    error_message = _('You can\'t reset an allocation. Cancel/delete this one and create an other')
                elif state == 'validate1':
                    if not is_time_off_manager:
                        error_message = _('Only a Time Off Officer/Manager can approve an allocation.')
                    else:
                        error_message = _('You can\'t approve a validated allocation.')
                elif state == 'validate':
                    if not is_time_off_manager:
                        error_message = _('Only a Time Off Officer/Manager can validate an allocation.')
                    elif allocation.state == "refuse":
                        error_message = _('You can\'t approve this refused allocation.')
                    else:
                        error_message = _('You can only validate an allocation with validation by Time Off Manager.')
                elif state == "refuse":
                    if not is_time_off_manager:
                        error_message = _('Only a Time Off Officer/Manager can refuse an allocation.')
                    else:
                        error_message = _('You can\'t refuse an allocation with validation by Time Off Officer.')
            else:
                try:
                    allocation.check_access('write')
                except UserError as e:
                    if raise_if_not_possible:
                        raise UserError(e)
                    return False
            if error_message:
                if raise_if_not_possible:
                    raise UserError(error_message)
                return False
        return True

    def _get_init_accrual_plan_values(self):
        """Return the values resetting the accrual of an allocation.

        :rtype: dict
        """
        return {
            'last_accrual': False,
            'lastcall': False,
            'nextcall': False,
            'number_of_days': 0.0,
            'yearly_accrued_days': 0,
            'carried_over_days_expiration_date': False,
            'previous_carryover_number_of_days': 0,
        }

    @api.onchange('accrual_plan_id')
    def _onchange_accrual_plan_id(self):
        if self.accrual_plan_id:
            self.number_of_days = 0.0
        elif not self.number_of_days_display:
            self.number_of_days = 1.0

    # Allows user to simulate how many days an accrual plan would give from a certain start date.
    @api.onchange('date_from', 'accrual_plan_id', 'date_to', 'employee_id')
    def _onchange_process_accrual_plans(self):
        """Simulate in the form the time the accrual plan grants from ``date_from`` until today."""
        if not self.date_from or not self.accrual_plan_id or self.state == 'validate'\
           or not self.employee_id:
            return
        update_vals = self._get_init_accrual_plan_values()
        self.update(update_vals)
        date_to = min(self.date_to, date.today()) if self.date_to else False
        self._update_accrual(date_to)

    # ------------------------------------------------------------
    # Activity methods
    # ------------------------------------------------------------

    def _get_responsible_for_approval(self):
        """Return the user who must approve the allocation in its current state.

        Same rules as
        :meth:`~odoo.addons.hr_holidays.models.hr_leave.HrLeave._get_responsible_for_approval`.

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

    def activity_update(self):
        to_clean, to_do, to_second_do = self.env['hr.leave.allocation'], self.env['hr.leave.allocation'], self.env['hr.leave.allocation']
        activity_vals = []
        model_id = self.env['ir.model']._get_id('hr.leave.allocation')
        confirm_activity = self.env.ref('hr_holidays.mail_act_leave_allocation_approval')
        approval_activity = self.env.ref('hr_holidays.mail_act_leave_allocation_second_approval')
        for allocation in self:
            if allocation.state in ['confirm', 'validate1']:
                if allocation.work_entry_type_id.allocation_validation_type != 'no_validation':
                    if allocation.state == 'confirm':
                        activity_type = confirm_activity
                        note = _(
                            'New Allocation Request created by %(user)s: %(count)s Days of %(leave_type)s',
                            user=allocation.create_uid.name,
                            count=float_round(allocation.number_of_days, precision_digits=2),
                            leave_type=allocation.work_entry_type_id.name,
                        )
                    else:
                        activity_type = approval_activity
                        note = _(
                            'Second approval request for %(leave_type)s',
                            leave_type=allocation.work_entry_type_id.name,
                        )
                        to_second_do |= allocation
                    user_ids = allocation.sudo()._get_responsible_for_approval().ids
                    for user_id in user_ids:
                        activity_vals.append({
                            'activity_type_id': activity_type.id,
                            'automated': True,
                            'note': note,
                            'user_id': user_id,
                            'res_id': allocation.id,
                            'res_model_id': model_id,
                        })
            elif allocation.state == 'validate':
                to_do |= allocation

            elif allocation.state == 'refuse':
                to_clean |= allocation

        if to_clean:
            to_clean.activity_unlink(['hr_holidays.mail_act_leave_allocation_approval'])
        if to_do:
            to_do.activity_feedback(['hr_holidays.mail_act_leave_allocation_approval', 'hr_holidays.mail_act_leave_allocation_second_approval'])
        if to_second_do:
            to_second_do.activity_feedback(['hr_holidays.mail_act_leave_allocation_approval'])

        if activity_vals:
            self.env['mail.activity'].create(activity_vals)

    ####################################################
    # Messaging methods
    ####################################################

    def _track_template_parameters(self, tracked_fields):
        self.ensure_one()
        res = super()._track_template_parameters(tracked_fields)
        if 'state' in tracked_fields and self.state == 'validate':
            subtype = (
                self.work_entry_type_id.allocation_notif_subtype_id
                or self.env.ref('hr_holidays.mt_leave_allocation', raise_if_not_found=False)
            )
            if self.employee_id:
                partner = self.employee_id.work_contact_id or self.employee_id.user_id.partner_id
            res['state'] = (self.env.ref('hr_holidays.mail_template_allocation_confirmed'), {
                'auto_delete_keep_log': False,
                'subtype_id': subtype.id if subtype else False,
                'email_layout_xmlid': 'mail.mail_notification_layout',
                'partner_ids': partner.ids if partner else [],
            })
        return res

    def message_subscribe(self, partner_ids=None, subtype_ids=None):
        # due to record rule can not allow to add follower and mention on validated leave so subscribe through sudo
        if any(state in ['validate'] for state in self.mapped('state')):
            self.check_access('read')
            return super(HrLeaveAllocation, self.sudo()).message_subscribe(partner_ids=partner_ids, subtype_ids=subtype_ids)
        return super().message_subscribe(partner_ids=partner_ids, subtype_ids=subtype_ids)
