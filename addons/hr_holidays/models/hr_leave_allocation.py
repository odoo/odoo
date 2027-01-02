# Part of Odoo. See LICENSE file for full copyright and licensing details.

# Copyright (c) 2005-2006 Axelor SARL. (http://www.axelor.com)
from calendar import monthrange
from collections import defaultdict
from datetime import datetime, date, time, timedelta
from dateutil.relativedelta import relativedelta
from zoneinfo import ZoneInfo
from datetime import UTC

from odoo import api, fields, models, _
from odoo.tools import format_date
from odoo.fields import Domain
from odoo.addons.hr_holidays.models.hr_leave import get_employee_from_context
from odoo.exceptions import UserError, ValidationError
from odoo.tools.float_utils import float_round, float_compare
from odoo.addons.hr_holidays.tools.leave_consumption_utils import LEAVE_CONSUMPTION_PRECISION


class HrLeaveAllocation(models.Model):
    """Allocation of time off: credits an employee with days or hours of a time type.

    A regular allocation grants ``number_of_days`` (``number_of_hours`` for types allocated in
    hours); an accrual allocation (``accrual_plan_id`` set) earns it over time, see
    :meth:`_update_accrual`.

    Some accrual methods are tagged *Accrual inconsistent*: they must not read the
    allocation fields loaded by :meth:`_get_allocations_data` nor write any field, but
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
        if self.env.context.get('default_work_entry_type_id') or 'work_entry_type_id' not in fields:
            return defaults
        employee = defaults.get('employee_id')
        country = self.env['hr.employee'].browse(employee).company_id.country_id or self.env.company.country_id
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
            if not work_entry_type and self.env.context.get('default_employee_id'):
                # nothing allocated to this employee yet: the first time type
                work_entry_type = WorkEntryType.search(Domain.AND([domain, [('time_off_selectable', '=', True)]]), limit=1)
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
                '|',
                    ('leave_manager_id', '=', self.env.user.id),
                    ('user_id', '=', self.env.user.id),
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
        "hr.work.entry.type", compute='_compute_work_entry_type_id', store=True, precompute=True, string="Time Type", required=True, index=True, readonly=False,
        ui_domain=_domain_work_entry_type_id)
    allowed_work_entry_type_ids = fields.Many2many(
        'hr.work.entry.type', compute='_compute_allowed_work_entry_type_ids')
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', default=lambda self: self.env.user.employee_id,
        index=True, ondelete="restrict", required=True, tracking=True, ui_domain=_domain_employee_id)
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
    can_submit = fields.Boolean('Can Submit', compute='_compute_can_submit')
    type_request_unit = fields.Selection([
        ('hour', 'Hours'),
        ('half_day', 'Half-Day'),
        ('day', 'Day'),
    ], compute="_compute_type_request_unit")
    department_id = fields.Many2one('hr.department', compute='_compute_department_id', store=True, string='Department', readonly=False)
    is_officer = fields.Boolean(compute='_compute_is_officer')
    is_manager = fields.Boolean(compute='_compute_is_manager')
    # max_leaves, leaves_taken and virtual_remaining_leaves are for display purpose only
    # Do not use them for computation, use the result of _process_accrual_plans instead !
    max_leaves = fields.Float(compute='_compute_leaves')
    leaves_taken = fields.Float(compute='_compute_leaves', string='Time off Taken')
    virtual_remaining_leaves = fields.Float(compute='_compute_leaves', string='Available Time Off')

    # ============================== Accrual type allocation fields ==============================
    accrual_plan_id = fields.Many2one('hr.leave.accrual.plan', index='btree_not_null', tracking=True)
    accrual_rule_id = fields.Many2one(
        'hr.leave.accrual.rule', string='Accrual Rule', index='btree_not_null',
        ondelete='restrict', tracking=True, copy=False, readonly=True)
    hide_accrual_plan_id = fields.Boolean(compute='_compute_hide_accrual_plan_id')
    # `last_accrual`, `lastcall` and `nextcall` will be assigned a value when:
    # `date_from <= first_level_start <= today` AND `_process_accrual_plans` has been called
    last_accrual = fields.Date("Date of the last accrual allocation", export_string_translation=False)
    lastcall = fields.Date('Date of the last executed accrual event (accrual, carryover date, expiring carriedover days, ...)', export_string_translation=False)
    nextcall = fields.Date('Date of the closest next accrual event (accrual, carryover date, expiring carriedover days, ...)', export_string_translation=False)
    yearly_accrued_days = fields.Float('Number of accrued days since the last carryover', export_string_translation=False)
    previous_carryover_number_of_days = fields.Float('The number of days on previous carryover date', export_string_translation=False)
    carried_over_days_expiration_date = fields.Date('Carried over days expiration date', export_string_translation=False)

    is_accrual_rule_carryover = fields.Boolean(
        'Carried Over by Accrual Rule', readonly=True, copy=False, export_string_translation=False)

    _accrual_plan_or_rule = models.Constraint(
        'CHECK(accrual_plan_id IS NULL OR accrual_rule_id IS NULL)',
        'An allocation cannot be linked to both an accrual plan and an accrual rule.',
    )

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

    @api.constrains('accrual_rule_id', 'work_entry_type_id', 'employee_id')
    def _check_accrual_rule(self):
        for allocation in self:
            rule = allocation.accrual_rule_id
            if not rule:
                continue
            if rule.company_id and rule.company_id != allocation.employee_company_id:
                raise ValidationError(self.env._('The allocation employee must belong to the accrual rule company.'))
            if not rule.company_id and rule.country_id and rule.country_id != allocation.employee_company_id.country_id:
                raise ValidationError(self.env._('The allocation employee must belong to a company of the accrual rule country.'))
            if rule.work_entry_type_id != allocation.work_entry_type_id:
                raise ValidationError(self.env._('The allocation time type must be the one of its accrual rule.'))

    # ============================== Accrual rules ==============================

    def _add_accrual_rule_amount(self, amount):
        """ Add `amount`, expressed in the time type unit, to a validated accrual rule allocation. """
        self.ensure_one()
        if self.work_entry_type_id.unit_of_measure == 'hour':
            self.number_of_hours += amount
        else:
            self.number_of_days += amount

    @api.model
    def _create_accrual_rule_allocation(self, rule, employee, amount, date_from, date_to, carryover=False):
        """ Create a validated allocation of `amount` (time type unit) granted by `rule`,
        whatever the time type allocation validation. """
        if rule.work_entry_type_id.unit_of_measure == 'hour':
            amount /= employee._get_hours_per_day(date_from) or 8.0
        allocation = self.sudo().with_context(allocation_skip_auto_approve=True, mail_notrack=True).create({
            'employee_id': employee.id,
            'work_entry_type_id': rule.work_entry_type_id.id,
            'accrual_rule_id': rule.id,
            'date_from': date_from,
            'date_to': date_to,
            'number_of_days': amount,
            'is_accrual_rule_carryover': carryover,
        })
        if allocation.state != 'validate':
            allocation._action_validate()
            allocation.activity_update()  # clear the approval activity scheduled at creation
        return allocation

    @api.model
    def _process_accrual_rule_expirations(self, expiry_date):
        """ Carry over the unused balance of accrual rule allocations that expired on `expiry_date`,
        following the carry-over policy of their time type. Carried-over allocations are not
        carried over again. """
        allocations = self.sudo().search([
            ('accrual_rule_id', '!=', False),
            ('state', '=', 'validate'),
            ('date_to', '=', expiry_date),
            ('is_accrual_rule_carryover', '=', False),
            ('work_entry_type_id.accrual_carryover', '!=', 'none'),
        ])
        if not allocations:
            return
        carryover_date = expiry_date + relativedelta(days=1)
        consumed = allocations.employee_id._get_consumed_leaves(
            allocations.work_entry_type_id, expiry_date, ignore_future=True)[0]
        carried_over = self.env['hr.leave.allocation']
        for allocation in allocations:
            time_type = allocation.work_entry_type_id
            if self.search_count([
                ('accrual_rule_id', '=', allocation.accrual_rule_id.id),
                ('employee_id', '=', allocation.employee_id.id),
                ('is_accrual_rule_carryover', '=', True),
                ('date_from', '=', carryover_date),
                ('work_entry_type_id', '=', time_type.id),
            ], limit=1):
                continue  # already processed
            unit = 'hour' if time_type.unit_of_measure == 'hour' else 'day'
            unused = consumed[allocation.employee_id][time_type][allocation][f'{unit}_virtual_remaining_leaves']
            if time_type.accrual_carryover == 'limited':
                unused = min(unused, time_type.accrual_max_carryover)
            if float_compare(unused, 0, precision_digits=5) <= 0:
                continue
            validity = relativedelta(**{f'{time_type.accrual_carryover_validity_type}s': time_type.accrual_carryover_validity_count})
            carried_over |= self._create_accrual_rule_allocation(
                allocation.accrual_rule_id, allocation.employee_id, unused,
                carryover_date, carryover_date + validity - relativedelta(days=1), carryover=True)
        return carried_over

    def action_open_accrual_rule(self):
        self.ensure_one()
        self.check_access('read')
        self.accrual_rule_id.check_access('read')
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Accrual Rule'),
            'res_model': 'hr.leave.accrual.rule',
            'view_mode': 'form',
            'res_id': self.accrual_rule_id.id,
        }

    # The compute does not get triggered without a depends on record creation
    # aka keep the 'useless' depends
    @api.depends_context('uid')
    @api.depends('accrual_plan_id')
    def _compute_is_officer(self):
        self.is_officer = self.env.user.has_group("hr_holidays.group_hr_holidays_user")

    @api.depends_context('uid')
    @api.depends('employee_id.leave_manager_id', 'employee_id.user_id')
    def _compute_is_manager(self):
        is_officer = self.env.user.has_group("hr_holidays.group_hr_holidays_user")
        for allocation in self:
            # the time off approver of the employee, not for his own allocations
            allocation.is_manager = is_officer or (
                allocation.employee_id._is_acting_approver('leave_manager_id')
                and allocation.employee_id.user_id != self.env.user
            )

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

    @api.depends(
        'employee_id', 'work_entry_type_id', 'nextcall',
        'employee_id.leave_ids.state',
        'employee_id.leave_ids.work_entry_type_id',
        'employee_id.leave_ids.date_from',
        'employee_id.leave_ids.date_to',
        'employee_id.leave_ids.number_of_days',
        'employee_id.leave_ids.number_of_hours',
    )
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
            primary_unit = 'hour' if origin.work_entry_type_id.unit_of_measure == 'hour' else 'day'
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
            allocation.number_of_hours = allocation.number_of_days * allocation._get_employee_hours_per_day()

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

    @api.depends_context('uid')
    @api.depends('state', 'employee_id')
    def _compute_can_submit(self):
        for allocation in self:
            allocation.can_submit = allocation.state == 'refuse' \
                and allocation._check_approval_update('confirm', raise_if_not_possible=False)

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
        countries = self.mapped('employee_company_id.country_id')
        work_entry_types_by_country = dict(self.env['hr.work.entry.type']._read_group(
            domain=Domain.AND([
                self._domain_work_entry_type_id(),
                [('country_id', 'in', countries.ids + [False])],
            ]),
            groupby=['country_id'],
            aggregates=['id:recordset'],
        ))
        for allocation in self:
            country = allocation.employee_company_id.country_id
            allocation.allowed_work_entry_type_ids = work_entry_types_by_country.get(country, self.env['hr.work.entry.type'])

    @api.depends('accrual_plan_id', 'accrual_rule_id')
    def _compute_work_entry_type_id(self):
        default_work_entry_type_id = None
        for allocation in self:
            if allocation.accrual_rule_id:
                allocation.work_entry_type_id = allocation.accrual_rule_id.work_entry_type_id
                continue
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
            domain=[('count_as', '=', 'absence'), ('counts_as_worked_for_accrual', '=', True)])[self.employee_id.id]['hours']
        if start_period != start_date or end_period != end_date:
            version = self.employee_id._get_version(start_period)
            resource_tz = ZoneInfo(version._get_tz() or 'UTC')
            start_dt = datetime.combine(start_period, time.min, tzinfo=resource_tz)
            end_dt = datetime.combine(end_period, time.min, tzinfo=resource_tz)
            period_worked_hours = self.employee_id._get_work_days_data_batch(start_dt, end_dt, calendar=calendar)[self.employee_id.id]['hours']
            period_worked_hours += self.employee_id.sudo()._get_leave_days_data_batch(start_dt, end_dt, calendar=calendar,
                domain=[('count_as', '=', 'absence'), ('counts_as_worked_for_accrual', '=', True)])[self.employee_id.id]['hours']
        else:
            period_worked_hours = worked_hours

        left = self.employee_id.sudo()._get_leave_days_data_batch(start_dt, end_dt, calendar=calendar,
            domain=[('count_as', '=', 'absence'), ('counts_as_worked_for_accrual', '=', False)])[self.employee_id.id]['hours']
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
        if (period_start != start_date or period_end != end_date) and not level.accrual_plan_id.is_based_on_worked_time:
            period_days = period_end - period_start + timedelta(days=1)
            days = end_date - start_date + timedelta(days=1)
            period_prorata = min(1, days / period_days) if period_days else 1
        return added_duration * period_prorata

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
        period_start = current_level._get_previous_date(allocation_data['nextcall'], self.date_from)
        current_lvl_start_date = current_level._get_start_date(self.date_from)
        if allocation_data['nextcall'] == period_start or allocation_data['nextcall'] == current_lvl_start_date:
            accrual_start_date = allocation_data['nextcall']
            accrual_end_date = next_accrual
            period_end = current_level._get_next_date(allocation_data['nextcall'], self.date_from)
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
        next_date = current_level._get_next_date(allocation_data['lastcall'], self.date_from)
        current_level_last_date = self._get_next_lvl_start(current_level_idx)
        if allocation_data['nextcall'] == next_date or allocation_data['nextcall'] == current_level_last_date:
            accrual_start_date = allocation_data['last_accrual'] or first_level_start_date
            accrual_end_date = allocation_data['nextcall']
            period_start = current_level._get_previous_date(allocation_data['lastcall'], self.date_from)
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
            nextcall = first_level._get_next_date(lastcall, self.date_from)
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
            lvl_start = level._get_next_date(expected_lvl_start + relativedelta(days=-1), self.date_from)
            boundaries.append(lvl_start)
        return boundaries

    def _get_overlapping_work_duration(self, leave):
        """ Returns the work duration sum of the period that is the intersection of the given leave and the allocation
        :return: {'day': duration, 'hour': duration} | None
        """
        self.ensure_one()
        if self.date_from > leave.request_date_to or (self.date_to and self.date_to < leave.request_date_from):
            return None
        interval_start = max(leave.request_date_from, self.date_from)
        interval_end = min(leave.request_date_to, self.date_to) if self.date_to else leave.request_date_to
        if leave.request_date_from == interval_start and leave.request_date_to == interval_end:
            return {'day': leave.number_of_days, 'hour': leave.number_of_hours}

        start = datetime.combine(interval_start, time.min, tzinfo=UTC)
        end = datetime.combine(interval_end + relativedelta(days=1), time.min, tzinfo=UTC)
        duration_info = self.employee_id._get_calendar_attendances(start, end)
        return {'day': duration_info['days'], 'hour': duration_info['hours']}

    def _get_next_lvl_start(self, level_idx):
        """Return the start date of the level following ``level_idx``, ``None`` for the last one.

        :rtype: datetime.date or None
        """
        self.ensure_one()
        lvls_boundaries = self._get_lvls_boundaries()
        if level_idx == len(lvls_boundaries) - 1:
            return None
        return lvls_boundaries[level_idx + 1]

    def _get_allocations_data(self):
        """
        :return: Returns a dict with one entry per allocation in ``self``.
                Each entry containing a dict containing at least:
                - leaves_taken
                - allocated_duration
                Both using the unit of ``allocation.type_request_unit``

                This dict contains more field for accrual allocations.
        """
        allocation_data = {}
        for allocation in self:
            allocation_data[allocation] = {
                'allocated_duration': allocation._convert_to_type_request_unit(allocation.number_of_days, 'day'),
                # -------- Fields that won't be written on the allocation (see _update_accrual)
                'leaves_taken': 0,
            }
            if allocation.accrual_plan_id:
                allocation_data[allocation].update({
                    'last_accrual': allocation.last_accrual,
                    'lastcall': allocation.lastcall,
                    'nextcall': allocation.nextcall,
                    'yearly_accrued_duration': allocation._convert_to_type_request_unit(allocation.yearly_accrued_days, 'day'),
                    'carried_over_days_expiration_date': allocation.carried_over_days_expiration_date,
                    'previous_carryover_allocated_duration':
                        allocation._convert_to_type_request_unit(allocation.previous_carryover_number_of_days, 'day'),
                })
        return allocation_data

    def _get_init_accrual_allocations_data(self):
        return {
            allocation: {
                'last_accrual': False,
                'lastcall': False,
                'nextcall': False,
                'allocated_duration': 0,
                'yearly_accrued_duration': 0,
                'carried_over_days_expiration_date': False,
                'previous_carryover_allocated_duration': 0,
                'leaves_taken': 0,
            } for allocation in self
        }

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
            update_vals = {field: values[field] for field in to_update_fields}
            update_vals.update({
                'yearly_accrued_days':
                    allocation._convert_from_type_request_unit(values['yearly_accrued_duration'], 'day', values),
                'previous_carryover_number_of_days':
                    allocation._convert_from_type_request_unit(values['previous_carryover_allocated_duration'], 'day', values),
            })
            update_vals['number_of_days'] = allocation._convert_from_type_request_unit(values['allocated_duration'], 'day', values)
            allocation.update(update_vals)

    def _process_accrual_plans(self, date_to=None, rewind=False):
        """ Compute the accrual of the allocations in ``self`` until ``date_to`` included, without writing
            (see :meth:`_update_accrual`).

            :param bool rewind: whether to recompute allocations data from start, or from their actual values
            :return: ``{allocation: allocation_data}`` (see :meth:`_get_allocations_data`), including
                the other validated allocations of the same employees and work entry types
            :rtype: dict
        """
        date_to = date_to or date.today()

        work_entry_type_by_employee = defaultdict(lambda: self.env['hr.work.entry.type'])
        for allocation in self:
            work_entry_type_by_employee[allocation.employee_id] |= allocation.work_entry_type_id
        work_entry_type_by_emp_domain = Domain.OR([
            Domain('employee_id', 'in', employee.ids)
            & Domain('work_entry_type_id', 'in', work_entry_types.ids)
            for employee, work_entry_types in work_entry_type_by_employee.items()])
        related_allocations = self.env['hr.leave.allocation'].with_context(active_test=False).search([
            work_entry_type_by_emp_domain
            & Domain('state', '=', 'validate')
            & Domain('id', 'not in', self.ids),
        ])
        employee_and_type_and_leaves = self.env['hr.leave']._read_group((
                work_entry_type_by_emp_domain
                & Domain('state', '=', 'validate')
                & Domain('date_from', '<=', date_to)
            ),
            groupby=['employee_id', 'work_entry_type_id'],
            aggregates=['id:recordset'],
        )
        allocations = (self | related_allocations)
        if rewind:
            accrual_allocations = allocations.filtered('accrual_plan_id')
            allocations_data = (allocations - accrual_allocations)._get_allocations_data()
            allocations_data.update(accrual_allocations._get_init_accrual_allocations_data())
        else:
            allocations_data = allocations._get_allocations_data()

        allocations_dict = defaultdict(lambda: defaultdict(lambda: self.env['hr.leave.allocation']))
        for allocation in allocations:
            allocations_dict[allocation.employee_id.id][allocation.work_entry_type_id.id] |= allocation

        for employee, work_entry_type, leaves in employee_and_type_and_leaves:
            allocations_data = allocations_dict[employee.id][work_entry_type.id]._dispatch_leaves_process_accruals(
                allocations_data, leaves)['data']

        return self._process_accrual_plans_iteration(allocations_data, date_to)

    def _dispatch_leaves_process_accruals(self, allocations_data, leaves):
        """ Dispatch the given leaves, and update the accrual allocations before each given leave.

            :return: A dict with:

                - data: allocations_data with 'leaves_taken' values updated (depending on how the leaves are dispatched).
                  The data of the allocations without accrual levels are updated in place, the others are copied
                - excess_leaves_duration: excess leave duration (float) expressed in ``work_entry_type.unit_of_measure``

            :rtype: dict
        """
        assert len(self.work_entry_type_id) == 1
        priority_sorted_allocations = self._sort_by_priority()
        excess_leaves_duration = 0
        remaining_unit = 'hour' if self.work_entry_type_id.unit_of_measure == 'hour' else 'day'
        amount_field = 'number_of_hours' if remaining_unit == 'hour' else 'number_of_days'
        for leave in leaves.sorted('request_date_from'):
            allocations_data = self._process_accrual_plans_iteration(allocations_data, leave.request_date_from)
            remaining_duration = leave[amount_field]
            for allocation in priority_sorted_allocations:
                allocation_data = allocations_data[allocation]
                if float_compare(remaining_duration, 0, LEAVE_CONSUMPTION_PRECISION) <= 0:
                    break
                overlapping_duration = allocation._get_overlapping_work_duration(leave)
                if overlapping_duration is None:
                    continue
                allocation_remaining = allocation_data['allocated_duration'] - allocation_data['leaves_taken']
                allocation_remaining = allocation._convert_from_type_request_unit(
                    allocation_remaining, remaining_unit, allocations_data[allocation])
                consumed_duration = min(overlapping_duration[remaining_unit], allocation_remaining, remaining_duration)
                if float_compare(consumed_duration, 0, LEAVE_CONSUMPTION_PRECISION) <= 0:
                    continue
                remaining_duration -= consumed_duration
                allocation_consumed = allocation._convert_to_type_request_unit(
                    consumed_duration, remaining_unit, allocations_data[allocation])
                allocation_data['leaves_taken'] += allocation_consumed
            if float_compare(remaining_duration, 0, LEAVE_CONSUMPTION_PRECISION) == 1:
                excess_leaves_duration += remaining_duration
        return {'data': allocations_data, 'excess_leaves_duration': excess_leaves_duration}

    def _sort_by_priority(self):
        """ Defines the order in which allocation will be used to take the leaves in priority """
        allocations_with_date_to, accrual_allocations, other_allocations = self.partitioned('date_to', 'accrual_plan_id')
        return allocations_with_date_to.sorted(key='date_to') + accrual_allocations + other_allocations

    def _process_accrual_plans_iteration(self, allocations_data, date_to):
        """ This method is part of the cron's process.
            The goal of this method is to retroactively apply accrual plan levels and to
            progress from the ``nextcall`` of each allocations to ``date_to`` or ``today``.
        """
        allocations_data = dict(allocations_data)
        for su_allocation in self.sudo():
            if not su_allocation.accrual_plan_id or not su_allocation.accrual_plan_id.level_ids:
                continue
            allocation_data = allocations_data[su_allocation] = dict(allocations_data[su_allocation])
            level_ids = su_allocation.accrual_plan_id.level_ids
            first_level = level_ids[0]
            first_level_start_date = first_level._get_start_date(su_allocation.date_from)
            if date_to < first_level_start_date:
                continue

            if not allocation_data['nextcall']:
                # First time the plan is run for this allocation
                su_allocation._init_accrual_calls(allocation_data)

            while allocation_data['nextcall'] <= date_to and (
                    not su_allocation.date_to or allocation_data['nextcall'] <= su_allocation.date_to):
                plan_levels = su_allocation._get_current_accrual_plan_level_idx_for_accrual(allocation_data['nextcall'])
                (current_level, current_level_idx), (accrual_level, accrual_level_idx) = plan_levels["current_level"], plan_levels["accrual_level"]
                nextcall = current_level._get_next_date(allocation_data['nextcall'], su_allocation.date_from)

                # There are 3 more accrual "events" (added to the start-end of each period of each level):
                # Level transition, carryover date and carriedover expiring days date
                # 1. Take level transition into account
                current_level_last_date = su_allocation._get_next_lvl_start(current_level_idx)
                if current_level_last_date and allocation_data['nextcall'] < current_level_last_date:
                    nextcall = min(nextcall, current_level_last_date)

                next_accrual = nextcall
                carryover_date = su_allocation._get_next_carryover_date(allocation_data['nextcall'])
                # 2. Take carryover date into account
                if allocation_data['nextcall'] == carryover_date and allocation_data['nextcall'] != su_allocation.date_from \
                        and allocation_data['nextcall'] != first_level_start_date:
                    su_allocation._process_carryover_date(allocation_data, current_level, carryover_date)
                elif allocation_data['nextcall'] != carryover_date:
                    nextcall = min(nextcall, carryover_date)

                if su_allocation._has_expiring_days(allocation_data) and allocation_data['carried_over_days_expiration_date'] > allocation_data['nextcall']:
                    nextcall = min(allocation_data['carried_over_days_expiration_date'], nextcall)

                if current_level.accrual_validity or su_allocation._has_expiring_days(allocation_data):
                    # 3. Take expiring days into account
                    if allocation_data['nextcall'] == allocation_data['carried_over_days_expiration_date']:
                        allocation_data['allocated_duration'] = su_allocation._get_days_after_expiration(allocation_data)

                if su_allocation.accrual_plan_id.accrued_gain_time == 'start':
                    if allocation_data['nextcall'] == carryover_date:
                        allocation_data['yearly_accrued_duration'] = 0
                    su_allocation._process_accrual_start(allocation_data, accrual_level, next_accrual)
                else:
                    su_allocation._process_accrual_end(
                        allocation_data, accrual_level, accrual_level_idx, first_level_start_date)
                    if allocation_data['nextcall'] == carryover_date:
                        allocation_data['yearly_accrued_duration'] = 0

                allocation_data['lastcall'] = allocation_data['nextcall']
                allocation_data['nextcall'] = nextcall
        return allocations_data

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
        is_time_off_manager = self.employee_id._is_acting_approver('leave_manager_id')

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
        if self.employee_id.user_id == self.env.user:
            state_result['refuse'].add('confirm')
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

        Types without validation, and allocations created by time off officers (unless the
        context key ``allocation_skip_auto_approve`` is set), are approved at once.

        :raise UserError: when another state is given
        """
        for values in vals_list:
            if 'state' in values and values['state'] != 'confirm':
                raise UserError(_('Incorrect state for new allocation'))
            employee_id = values.get('employee_id', False)
            if not values.get('department_id'):
                values.update({'department_id': self.env['hr.employee'].sudo().browse(employee_id).department_id.id})
        allocations = super(HrLeaveAllocation, self.with_context(mail_create_nosubscribe=True)).create(vals_list)
        is_officer = self.env.user.has_group('hr_holidays.group_hr_holidays_user')
        skip_auto_approve = self.env.context.get('allocation_skip_auto_approve', False)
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
            if allocation.state == "confirm" and (
                allocation.validation_type == "no_validation"
                or (
                    is_officer
                    and (allocation.can_validate or allocation.can_approve)
                    and not skip_auto_approve
                )
            ):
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
            return total + extra_data.get('future_accrual_exceeding_duration', 0)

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
        allocation_to_validate, allocation_to_approve, invalid_allocations = self.partitioned('can_validate', 'can_approve')
        if invalid_allocations:
            raise UserError(_('Allocation must be "To Approve" in order to approve it.'))

        self.filtered(lambda allocation: allocation.state == 'refuse').write(
            {'approver_id': False, 'second_approver_id': False}
        )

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

    def action_submit(self):
        """Submit refused allocations for approval again after editing them. As at their creation, the ones of a type
        without validation are approved at once.

        :raise UserError: when an allocation is not ``'refuse'``
        """
        if any(allocation.state != 'refuse' for allocation in self):
            raise UserError(self.env._('Only a refused allocation can be submitted again.'))
        self._check_approval_update('confirm')
        self.write({'state': 'confirm', 'approver_id': False, 'second_approver_id': False})
        self.activity_update()
        self.filtered(lambda allocation: allocation.validation_type == 'no_validation').action_approve()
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
        if self.env.su:
            return True
        current_employee = self.env.user.employee_id
        is_administrator = self.env.user.has_group('hr_holidays.group_hr_holidays_manager')
        for allocation in self:
            is_time_off_manager = allocation.employee_id._is_acting_approver('leave_manager_id')
            error_message = ""
            dict_all_possible_state = allocation._get_next_states_by_state()
            if allocation.state == state:
                error_message = _('You can\'t do the same action twice.')
            elif (
                allocation.employee_id == current_employee
                # submitting a refused request again is no approval
                and not (allocation.state == 'refuse' and state == 'confirm')
                and allocation.work_entry_type_id.allocation_validation_type != 'no_validation'
                and not is_administrator
            ):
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
        is_requested_by_employee = self.employee_id.user_id and self.create_uid == self.employee_id.user_id
        if 'state' in tracked_fields and self.state == 'validate' and is_requested_by_employee:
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
