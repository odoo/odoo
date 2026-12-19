# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.fields import Domain

DEFAULT_FORECAST_MONTHS = 12
MAX_FORECAST_MONTHS = 24
DEFAULT_EMPLOYEE_LIMIT = 5
# Interval between two points of the forecast, chosen from a dropdown of the graph view
FREQUENCY_STEPS = {
    'month': relativedelta(months=1),
    'two_weeks': relativedelta(weeks=2),
    'week': relativedelta(weeks=1),
}


class HrLeaveBalanceForecast(models.TransientModel):
    """Remaining, allocated and taken hours of the searched employees over the next months (12 by default,
    24 at most), with one point per month, per two weeks or per week.

    Whenever the user modifies the filters of the search bar (when ``formatted_read_group`` is called in fact),
    the code of this class will generate the records that match the search (employee and time type search)
    """
    _name = 'hr.leave.balance.forecast'
    _description = "Time Off Balance Forecast"

    employee_id = fields.Many2one('hr.employee', string="Employee", readonly=True)
    time_type_id = fields.Many2one('hr.work.entry.type', string="Time Type", readonly=True)
    date = fields.Date(readonly=True)
    remaining_hours = fields.Float("Remaining Hours", readonly=True, aggregator='sum')
    allocated_hours = fields.Float("Allocated Hours", readonly=True, aggregator='sum')

    @api.model
    def formatted_read_group(self, domain, groupby=(), aggregates=(), having=(), offset=0, limit=None, order=None):
        """Create the lines of the searched employees before reading them."""
        self._refresh_lines(domain)
        return super().formatted_read_group(
            domain, groupby, aggregates, having=having, offset=offset, limit=limit, order=order)

    # The base method is readonly, but this one creates records.
    formatted_read_group._readonly = False

    @api.model
    @api.readonly
    def get_searched_employee_count(self, domain):
        """Return the number of employees matching the search, for the pager of the graph."""
        employees = self._get_searched_employees(domain)
        return len(employees) if employees else 0

    @api.model
    def action_open_balance_forecast(self):
        """By default, open the forecast on the next 12 months on the current user"""
        action = self.env['ir.actions.act_window']._for_xml_id('hr_holidays.hr_leave_balance_forecast_action')
        context = {}
        if self.env.user.employee_id:
            context['search_default_employee_id'] = self.env.user.employee_id.id
        action['context'] = context
        return action

    @api.model
    def _refresh_lines(self, domain):
        """Replace the lines of the current user with the ones of the searched employees of the current page."""
        self.search([('create_uid', '=', self.env.uid)]).unlink()
        offset = self.env.context.get('time_off_forecast_offset') or 0
        limit = self.env.context.get('time_off_forecast_limit') or DEFAULT_EMPLOYEE_LIMIT
        employees = self._get_searched_employees(domain)
        max_date = self._get_max_date(self.env.context.get('time_off_forecast_months'))
        days = self._get_searched_days(max_date, self.env.context.get('time_off_forecast_frequency'))
        if employees and days:
            employees = employees[offset:offset + limit]
            self.create(self._get_lines_vals(employees, days))

    @api.model
    def _get_searched_employees(self, domain):
        """ Get the employees the user asked for based on the filters he entered in the search bar = ``domain``
            Only return employees who have an allocation between today and the selected max date
            :rtype: hr.employee
        """
        employee_domains = self._get_field_domain(domain, 'employee_id')
        if not employee_domains:
            return None
        # Only allowed search in the search bar: setting multiple conditions (no custom filter) => OR
        employees = self.env['hr.employee'].search(
            Domain.OR(employee_domains) & Domain('company_id', 'in', self.env.companies.ids))
        if not employees:
            return None
        max_date = self._get_max_date(self.env.context.get('time_off_forecast_months'))
        today = fields.Date.context_today(self)
        allocation_domain = (Domain('employee_id', 'in', employees.ids)
            & Domain('date_from', '<=', max_date)
            & (Domain('date_to', '=', False) | Domain('date_to', '>=', today))
            & Domain('state', '=', 'validate'))
        if time_types := self._get_field_domain(domain, 'time_type_id'):
            allocation_domain &= Domain('work_entry_type_id', 'any', Domain.OR(time_types))
        return self.env['hr.leave.allocation'].search(allocation_domain).employee_id

    @api.model
    def _get_field_domain(self, domain, field):
        field_domain = []
        # domain is an array domain
        for condition in Domain(domain).iter_conditions():
            if condition.field_expr != field \
                    or condition.operator not in ('=', 'in', 'like', 'ilike', '=like', '=ilike'):
                continue
            values = condition.value if condition.operator == 'in' else [condition.value]
            name_operator = '=' if condition.operator == 'in' else condition.operator
            for value in values:
                if isinstance(value, str):
                    field_domain.append(Domain('display_name', name_operator, value))
                elif isinstance(value, int) and value:
                    field_domain.append(Domain('id', '=', value))
        return field_domain

    @api.model
    def _get_searched_days(self, max_date, frequency='month'):
        """ Return the days of the forecast: from ``today`` to ``max_date``, by ``frequency`` steps

        :param datetime.date max_date: upper limit of the measures
        :param str frequency: a key of ``FREQUENCY_STEPS``, ``'month'`` if unknown
        :rtype: list[datetime.date]
        """
        today = fields.Date.context_today(self)

        if frequency not in FREQUENCY_STEPS:
            frequency = 'month'
        day = today
        days = []
        while day <= max_date:
            days.append(day)
            day += FREQUENCY_STEPS[frequency]
        return days

    @api.model
    def _get_max_date(self, months=DEFAULT_FORECAST_MONTHS):
        """ Get the max date the graph will show, maximum ``DEFAULT_FORECAST_MONTHS`` months in the future for performance reasons """
        today = fields.Date.context_today(self)
        months = min(months or DEFAULT_FORECAST_MONTHS, MAX_FORECAST_MONTHS)
        return today + relativedelta(months=months)

    @api.model
    def _get_lines_vals(self, employees, days):
        """Return the values of the lines: one per day for each employee and time type.

        :param list[datetime.date] days: sorted days of the forecast, see :meth:`_get_searched_days`
        :rtype: list[dict]
        """
        allocations = self.env['hr.leave.allocation'].with_context(active_test=False).search([
            ('employee_id', 'in', employees.ids),
            ('state', '=', 'validate'),
            ('date_from', '<=', days[-1]),
            '|', ('date_to', '=', False), ('date_to', '>=', days[0]),
        ])
        if not allocations:
            return []

        allocations_data, logs = allocations.sudo()._process_accrual_plans(days[-1], return_logs=True)
        hours = defaultdict(lambda: {day: {'allocated_hours': 0, 'taken_hours': 0} for day in days})
        for allocation in allocations.sudo():
            balances = hours[allocation.employee_id.id, allocation.work_entry_type_id.id]
            for day in days:
                allocation_balance = self._get_allocation_balance_hours(
                    allocation, logs[allocation], allocations_data[allocation], day)
                balances[day]['allocated_hours'] += allocation_balance['allocated_duration']
                balances[day]['taken_hours'] += allocation_balance['leaves_taken']
        return [{
            'employee_id': employee,
            'time_type_id': time_type,
            'date': day,
            'allocated_hours': balance['allocated_hours'],
            'remaining_hours': balance['allocated_hours'] - balance['taken_hours'],
        } for (employee, time_type), balances in hours.items()
            for day, balance in balances.items()]

    @api.model
    def _get_allocation_balance_hours(self, allocation, allocation_logs, allocation_data, day):
        """Return the allocated hours and taken leaves of the allocation on ``day``, in 'hour'.

        :param dict allocation_logs: ``{date: {'allocated_duration': float, 'leaves_taken': float}}``,
            sorted by date, see :meth:`hr.leave.allocation._process_accrual_plans`
        :rtype: dict
        """
        allocation_log = {'allocated_duration': 0, 'leaves_taken': 0}
        if allocation.date_to and day > allocation.date_to:
            return allocation_log
        for log_date, log in allocation_logs.items():
            if log_date > day:
                break
            allocation_log = log

        allocation_log = dict(allocation_log)
        allocation_log['allocated_duration'] = allocation._convert_from_type_request_unit(
            allocation_log['allocated_duration'], 'hour', allocation_data)
        allocation_log['leaves_taken'] = allocation._convert_from_type_request_unit(
            allocation_log['leaves_taken'], 'hour', allocation_data)

        return allocation_log
