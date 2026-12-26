# Part of Odoo. See LICENSE file for full copyright and licensing details.

from ast import literal_eval
from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from random import randint
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare

from odoo.addons.hr_holidays.models.hr_leave_accrual_plan_level import _get_selection_days

MONTH_SELECTION = [
    ('1', 'January'), ('2', 'February'), ('3', 'March'), ('4', 'April'),
    ('5', 'May'), ('6', 'June'), ('7', 'July'), ('8', 'August'),
    ('9', 'September'), ('10', 'October'), ('11', 'November'), ('12', 'December'),
]
WORKED_FREQUENCIES = ('working_hour', 'working_day')


class HrLeaveAccrualRule(models.Model):
    _name = 'hr.leave.accrual.rule'
    _description = 'Accrual Rule'
    _inherit = ['mail.thread']
    _order = 'sequence, id'

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company, tracking=True,
        ui_domain="[('id', 'in', allowed_company_ids)]")
    country_id = fields.Many2one(
        'res.country', compute='_compute_country_id', store=True, readonly=False,
        index='btree_not_null', tracking=True)
    country_work_entry_type_ids = fields.Many2many(
        'hr.work.entry.type', compute='_compute_country_work_entry_type_ids')
    work_entry_type_id = fields.Many2one(
        'hr.work.entry.type', string='Time Type', required=True, index=True, ondelete='restrict', tracking=True,
        ui_domain="[('id', 'in', country_work_entry_type_ids), "
               "('requires_allocation', '=', True), ('time_off_selectable', '=', True)]")
    unit_of_measure = fields.Selection(related='work_entry_type_id.unit_of_measure')
    employee_domain = fields.Char(string='Employees', required=True, default='[]', tracking=True)
    tag_ids = fields.Many2many('hr.leave.accrual.rule.tag', string='Tags')
    frequency_count = fields.Integer(string='Every', required=True, default=1, tracking=True)
    frequency = fields.Selection([
        ('working_hour', 'Working Hours'),
        ('working_day', 'Working Days'),
        ('day', 'Days'),
        ('week', 'Weeks'),
        ('month', 'Months'),
        ('year', 'Years'),
    ], required=True, default='month', tracking=True,
        help="Weeks start on Monday, months on the 1st and years on January 1st. "
             "The amount is granted at the end of each period, prorated on the days under contract.")
    added_value = fields.Float(string='Allocate', digits=(16, 2), required=True, tracking=True)
    expiry_type = fields.Selection([
        ('never', 'Never'),
        ('delay', 'After Delay'),
        ('fixed', 'Fixed Date'),
    ], string='Expires', required=True, default='never', tracking=True)
    validity_count = fields.Integer(string='Valid For', required=True, default=1, tracking=True)
    validity_type = fields.Selection([
        ('day', 'Days'),
        ('week', 'Weeks'),
        ('month', 'Months'),
        ('year', 'Years'),
    ], required=True, default='year', tracking=True)
    validity_anchor = fields.Selection([
        ('allocation', 'Allocation Date'),
        ('year', 'Current Year'),
    ], string='After', required=True, default='allocation', tracking=True,
        help="Allocation Date: counted from the day the time is granted.\n"
             "Current Year: counted from December 31st of the year the time is granted.")
    valid_until_day = fields.Selection(
        _get_selection_days, string='Valid Until', compute='_compute_valid_until_day',
        store=True, readonly=False, default='31', tracking=True)
    valid_until_month = fields.Selection(MONTH_SELECTION, default='12', tracking=True)
    date_start = fields.Date(
        string='Accrue From', required=True, default=fields.Date.context_today, tracking=True,
        help="Only periods ending on or after this date are granted. "
             "Set a date in the past to grant past periods once.")
    last_run_date = fields.Date(readonly=True, copy=False, export_string_translation=False)
    allocation_ids = fields.One2many('hr.leave.allocation', 'accrual_rule_id')
    allocation_count = fields.Integer(compute='_compute_allocation_count')
    grant_ids = fields.One2many('hr.leave.accrual.rule.grant', 'rule_id')
    many_allocations_warning = fields.Boolean(compute='_compute_many_allocations_warning')

    _frequency_count_positive = models.Constraint(
        'CHECK(frequency_count > 0)', 'The accrual frequency must be greater than zero.')
    _added_value_positive = models.Constraint(
        'CHECK(added_value > 0)', 'The accrual amount must be greater than zero.')
    _validity_count_positive = models.Constraint(
        "CHECK(expiry_type != 'delay' OR validity_count > 0 OR validity_anchor = 'year')",
        'The validity duration must be greater than zero.')
    _validity_count_not_negative = models.Constraint(
        'CHECK(validity_count >= 0)', 'The validity duration cannot be negative.')
    _fixed_expiry_required = models.Constraint(
        "CHECK(expiry_type != 'fixed' OR (valid_until_day IS NOT NULL AND valid_until_month IS NOT NULL))",
        'A day and a month are required for fixed-date expiry.')

    @api.depends('company_id')
    def _compute_country_id(self):
        for rule in self:
            if rule.company_id:
                rule.country_id = rule.company_id.country_id

    def _get_country_work_entry_types(self):
        """ Time types of the rule's country, or generic ones when the country has none. """
        self.ensure_one()
        WorkEntryType = self.env['hr.work.entry.type']
        country = self.country_id or self.company_id.country_id
        if country:
            country_types = WorkEntryType.search([('country_id', '=', country.id)])
            if country_types:
                return country_types
        return WorkEntryType.search([('country_id', '=', False)])

    @api.depends('country_id', 'company_id')
    def _compute_country_work_entry_type_ids(self):
        for rule in self:
            rule.country_work_entry_type_ids = rule._get_country_work_entry_types()

    @api.depends('valid_until_month')
    def _compute_valid_until_day(self):
        for rule in self:
            if rule.valid_until_month and rule.valid_until_day:
                last_day = monthrange(2020, int(rule.valid_until_month))[1]
                rule.valid_until_day = str(min(last_day, int(rule.valid_until_day)))

    def _compute_allocation_count(self):
        counts = dict(self.env['hr.leave.allocation']._read_group(
            [('accrual_rule_id', 'in', self.ids)], ['accrual_rule_id'], ['__count']))
        for rule in self:
            rule.allocation_count = counts.get(rule, 0)

    @api.depends('frequency', 'frequency_count', 'expiry_type', 'validity_anchor')
    def _compute_many_allocations_warning(self):
        for rule in self:
            rule.many_allocations_warning = (
                rule.expiry_type == 'delay' and rule.validity_anchor == 'allocation'
                and (rule.frequency in WORKED_FREQUENCIES or rule.frequency == 'day'))

    @api.constrains('work_entry_type_id', 'country_id', 'company_id')
    def _check_time_type(self):
        for rule in self:
            time_type = rule.work_entry_type_id
            if not time_type.requires_allocation or not time_type.time_off_selectable:
                raise ValidationError(self.env._('The time type must be selectable for time off and require an allocation.'))
            # Generic time types can be granted everywhere; the country types offered first in the
            # form (see _get_country_work_entry_types) are only a selection preference.
            if time_type.country_id and time_type.country_id != (rule.country_id or rule.company_id.country_id):
                raise ValidationError(self.env._('The time type must belong to the accrual rule country.'))
            if rule.company_id.country_id and rule.country_id and rule.company_id.country_id != rule.country_id:
                raise ValidationError(self.env._('The accrual rule country must match its company country.'))

    @api.constrains('employee_domain')
    def _check_employee_domain(self):
        for rule in self:
            try:
                domain = literal_eval(rule.employee_domain or '[]')
                self.env['hr.employee'].sudo().search(domain, limit=1)
            except Exception as error:  # noqa: BLE001
                raise ValidationError(self.env._(
                    'Accrual rule "%(name)s" has an invalid employee domain: %(error)s',
                    name=rule.name, error=error)) from error

    def write(self, vals):
        if 'work_entry_type_id' in vals and any(
            rule.allocation_ids and rule.work_entry_type_id.id != vals['work_entry_type_id'] for rule in self
        ):
            raise UserError(self.env._(
                'You cannot change the time type of an accrual rule that already granted allocations. '
                'Archive it and create a new rule instead.'))
        if 'date_start' in vals:
            # Moving the start date lets employees without grants be processed from it again.
            vals['last_run_date'] = False
        return super().write(vals)

    # ------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------

    def action_run(self):
        if not self.env.user.has_group('hr_holidays.group_hr_holidays_manager'):
            raise AccessError(self.env._('Only Time Off administrators can run accrual rules.'))
        if not all(self.mapped('active')):
            raise UserError(self.env._('Archived accrual rules cannot be run.'))
        self.check_access('write')
        self.sudo()._run_accrual(fields.Date.context_today(self) - timedelta(days=1))
        return self.action_open_allocations()

    def action_open_allocations(self):
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Rule Allocations'),
            'res_model': 'hr.leave.allocation',
            'view_mode': 'list,form',
            'domain': [('accrual_rule_id', 'in', self.ids)],
            'context': {'create': False, 'search_default_current_year': 1},
        }

    # ------------------------------------------------------------
    # Engine
    # ------------------------------------------------------------

    @api.model
    def _cron_accrual_rules(self):
        yesterday = fields.Date.context_today(self) - timedelta(days=1)
        rules = self.sudo().search([('active', '=', True), ('date_start', '<=', yesterday)])
        for rule in rules:
            rule._run_accrual(yesterday)
        self.env['hr.leave.allocation'].sudo()._process_accrual_rule_expirations(yesterday)

    def _get_applicable_employees(self):
        """ Employees in the rule's company (or country for shared rules) matching its domain,
        evaluated on their current version. """
        self.ensure_one()
        domain = [('active', '=', True)]
        if self.company_id:
            domain.append(('company_id', '=', self.company_id.id))
        elif self.country_id:
            # res.company.country_id is not stored: search through the company partner
            domain.append(('company_id.partner_id.country_id', '=', self.country_id.id))
        try:
            domain += literal_eval(self.employee_domain or '[]')
        except Exception as error:  # noqa: BLE001
            raise ValidationError(self.env._(
                'Accrual rule "%(name)s" has an invalid employee domain: %(error)s',
                name=self.name, error=error)) from error
        return self.env['hr.employee'].sudo().search(domain)

    def _get_period_start(self, day):
        """ Start of the calendar-aligned period containing `day`. """
        self.ensure_one()
        count = self.frequency_count
        if self.frequency == 'day':
            ordinal = day.toordinal() - 1  # date(1, 1, 1) is a Monday, ordinal 1
            return date.fromordinal(ordinal - ordinal % count + 1)
        if self.frequency == 'week':
            week_index = (day.toordinal() - 1) // 7
            return date.fromordinal((week_index - week_index % count) * 7 + 1)
        if self.frequency == 'month':
            month_index = day.year * 12 + day.month - 1
            month_index -= month_index % count
            return date(month_index // 12, month_index % 12 + 1, 1)
        if self.frequency == 'year':
            return date(day.year - day.year % count or count, 1, 1)
        return day  # worked frequencies: daily evaluation

    def _get_next_period_start(self, period_start):
        self.ensure_one()
        count = self.frequency_count
        if self.frequency == 'day':
            return period_start + timedelta(days=count)
        if self.frequency == 'week':
            return period_start + timedelta(weeks=count)
        if self.frequency == 'month':
            return period_start + relativedelta(months=count)
        if self.frequency == 'year':
            return period_start + relativedelta(years=count)
        return period_start + timedelta(days=1)

    def _get_periods(self, date_from, date_to):
        """ Periods (start, end) whose end is within [date_from, date_to]. For worked
        frequencies the whole range is a single period. """
        self.ensure_one()
        if date_from > date_to:
            return []
        if self.frequency in WORKED_FREQUENCIES:
            return [(date_from, date_to)]
        periods = []
        start = self._get_period_start(date_from)
        while True:
            next_start = self._get_next_period_start(start)
            end = next_start - timedelta(days=1)
            if end > date_to:
                break
            if end >= date_from:
                periods.append((start, end))
            start = next_start
        return periods

    def _get_expiry_date(self, grant_date):
        self.ensure_one()
        if self.expiry_type == 'delay':
            delta = {
                'day': relativedelta(days=self.validity_count),
                'week': relativedelta(weeks=self.validity_count),
                'month': relativedelta(months=self.validity_count),
                'year': relativedelta(years=self.validity_count),
            }[self.validity_type]
            if self.validity_anchor == 'year':
                return date(grant_date.year, 12, 31) + delta
            # the allocation is valid during the delay, last day included
            return grant_date + delta - timedelta(days=1)
        if self.expiry_type == 'fixed':
            month = int(self.valid_until_month)
            for year in (grant_date.year, grant_date.year + 1):
                expiry = date(year, month, min(int(self.valid_until_day), monthrange(year, month)[1]))
                if expiry >= grant_date:
                    return expiry
        return False

    def _get_contract_days(self, employees, date_from, date_to):
        periods_by_employee = employees._get_version_periods(date_from, date_to, check_contract=True)
        return {
            employee: sum((end - start).days + 1 for start, end, _version in periods_by_employee.get(employee, []))
            for employee in employees
        }

    def _get_worked_units(self, employees, date_from, date_to):
        """ Worked hours (or days) between both dates, absences flagged as worked time included. """
        self.ensure_one()
        result = {}
        for employee in employees:
            tz = ZoneInfo(employee._get_tz(date_from) or 'UTC')
            start_dt = datetime.combine(date_from, time.min, tzinfo=tz)
            end_dt = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=tz)
            calendar = employee._get_calendars(start_dt)[employee.id]
            hours = employee._get_work_days_data_batch(start_dt, end_dt, calendar=calendar)[employee.id]['hours']
            hours += employee._get_leave_days_data_batch(
                start_dt, end_dt, calendar=calendar,
                domain=[('count_as', '=', 'absence'), ('counts_as_worked_for_accrual', '=', True)],
            )[employee.id]['hours']
            if self.frequency == 'working_day':
                hours_per_day = employee._get_hours_per_day(date_from) or 8.0
                result[employee] = hours / hours_per_day
            else:
                result[employee] = hours
        return result

    def _compute_amounts(self, employees, period_start, period_end):
        """ Amount to grant per employee for the period, in the time type unit. """
        self.ensure_one()
        if self.frequency in WORKED_FREQUENCIES:
            worked = self._get_worked_units(employees, period_start, period_end)
            return {employee: self.added_value * units / self.frequency_count for employee, units in worked.items()}
        period_days = (period_end - period_start).days + 1
        contract_days = self._get_contract_days(employees, period_start, period_end)
        return {employee: self.added_value * min(1, days / period_days) for employee, days in contract_days.items()}

    def _get_remaining_balances(self, employees, target_date):
        """ Remaining balance of the rule's time type for each employee, all valid allocations included. """
        self.ensure_one()
        time_type = self.work_entry_type_id
        unit = 'hour' if time_type.unit_of_measure == 'hour' else 'day'
        consumed = employees._get_consumed_leaves(time_type, target_date, ignore_future=True)[0]
        balances = {}
        for employee in employees:
            balance = 0.0
            for allocation, data in consumed[employee][time_type].items():
                if not allocation or allocation.date_from > target_date \
                        or (allocation.date_to and allocation.date_to < target_date):
                    continue
                balance += data[f'{unit}_virtual_remaining_leaves']
            balances[employee] = balance
        return balances

    def _run_accrual(self, date_to):
        """ Grant every period ending up to `date_to` (included) that was not granted yet. """
        for rule in self:
            date_from = max(rule.date_start, rule.last_run_date + timedelta(days=1)) \
                if rule.last_run_date else rule.date_start
            employees = rule._get_applicable_employees()
            last_grant_end = dict(self.env['hr.leave.accrual.rule.grant']._read_group(
                [('rule_id', '=', rule.id), ('employee_id', 'in', employees.ids)],
                ['employee_id'], ['period_end:max']))
            # Group employees by the first day they still have to be processed from. Never go back
            # before the last run: membership is forward-only, missed periods are not backfilled.
            employees_by_start = defaultdict(lambda: self.env['hr.employee'])
            for employee in employees:
                last_end = last_grant_end.get(employee)
                start = max(last_end + timedelta(days=1), date_from) if last_end else date_from
                employees_by_start[start] |= employee
            for start, start_employees in employees_by_start.items():
                for period_start, period_end in rule._get_periods(start, date_to):
                    rule._grant_period(start_employees, period_start, period_end)
            rule.last_run_date = date_to

    def _grant_period(self, employees, period_start, period_end):
        self.ensure_one()
        amounts = {
            employee: amount for employee, amount in self._compute_amounts(employees, period_start, period_end).items()
            if float_compare(amount, 0, precision_digits=5) > 0
        }
        if not amounts:
            return
        grant_date = period_end + timedelta(days=1)
        time_type = self.work_entry_type_id
        if time_type.accrual_cap:
            balances = self._get_remaining_balances(self.env['hr.employee'].concat(*amounts), grant_date)
        grant_vals = []
        for employee, amount in amounts.items():
            granted = amount
            if time_type.accrual_cap:
                granted = max(0.0, min(amount, time_type.accrual_max_balance - balances[employee]))
            allocation = self.env['hr.leave.allocation']
            if float_compare(granted, 0, precision_digits=5) > 0:
                allocation = self._add_to_allocation(employee, granted, grant_date)
            grant_vals.append({
                'rule_id': self.id,
                'employee_id': employee.id,
                'period_start': period_start,
                'period_end': period_end,
                'computed_amount': amount,
                'granted_amount': granted,
                'allocation_id': allocation.id,
            })
        self.env['hr.leave.accrual.rule.grant'].sudo().create(grant_vals)

    def _add_to_allocation(self, employee, amount, grant_date):
        """ Add `amount` (time type unit) to the employee's bucket for the grant's expiry date. """
        self.ensure_one()
        expiry = self._get_expiry_date(grant_date)
        Allocation = self.env['hr.leave.allocation'].sudo()
        allocation = Allocation.search([
            ('accrual_rule_id', '=', self.id),
            ('employee_id', '=', employee.id),
            ('date_to', '=', expiry),
            ('state', '=', 'validate'),
            ('is_accrual_rule_carryover', '=', False),
        ], limit=1)
        if allocation:
            allocation._add_accrual_rule_amount(amount)
            return allocation
        return Allocation._create_accrual_rule_allocation(self, employee, amount, grant_date, expiry)


class HrLeaveAccrualRuleTag(models.Model):
    _name = 'hr.leave.accrual.rule.tag'
    _description = 'Accrual Rule Tag'
    _order = 'name'

    name = fields.Char(string='Tag Name', required=True)
    color = fields.Integer(string='Color Index', default=lambda self: randint(1, 11))

    _name_unique = models.Constraint('UNIQUE(name)', 'A tag with the same name already exists.')


class HrLeaveAccrualRuleGrant(models.Model):
    _name = 'hr.leave.accrual.rule.grant'
    _description = 'Accrual Rule Grant'
    _order = 'period_end desc, id desc'
    _rec_name = 'rule_id'

    rule_id = fields.Many2one('hr.leave.accrual.rule', required=True, index=True, ondelete='cascade')
    employee_id = fields.Many2one('hr.employee', required=True, index=True, ondelete='cascade')
    period_start = fields.Date(required=True)
    period_end = fields.Date(required=True)
    computed_amount = fields.Float(digits=(16, 5))
    granted_amount = fields.Float(digits=(16, 5), help="Amount granted after applying the balance cap.")
    allocation_id = fields.Many2one('hr.leave.allocation', ondelete='set null', index='btree_not_null')

    _rule_employee_period_unique = models.Constraint(
        'UNIQUE(rule_id, employee_id, period_end)',
        'A period can only be granted once per employee and accrual rule.')
