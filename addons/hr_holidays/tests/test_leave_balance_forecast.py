# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo import Command
from odoo.tests import HttpCase, tagged, new_test_user

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


@tagged('post_install', '-at_install')
class TestLeaveBalanceForecast(TestHrHolidaysCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.time_type, cls.other_type = cls.env['hr.work.entry.type'].create([{
            'name': name,
            'code': name,
            'count_as': 'absence',
            'requires_allocation': True,
            'leave_validation_type': 'no_validation',
            'allocation_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        } for name in ('Forecast Time Type 1', 'Forecast Time Type 2')])
        cls.hour_time_type = cls.env['hr.work.entry.type'].create({
            'name': 'Forecast Hours',
            'code': 'Forecast Hours',
            'count_as': 'absence',
            'requires_allocation': True,
            'leave_validation_type': 'no_validation',
            'allocation_validation_type': 'no_validation',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })
        cls.accrual_plan = cls.env['hr.leave.accrual.plan'].create({
            'name': 'Forecast Plan',
            'work_entry_type_id': cls.time_type.id,
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'level_ids': [Command.create({
                'added_value': 2,
                'added_value_type': 'day',
                'frequency': 'monthly',
                'milestone_date': 'creation',
                'action_with_unused_accruals': 'all',
                'carryover_options': 'unlimited',
            })],
        })
        cls.forecast_employees = cls.env['hr.employee'].create([
            {'name': name, 'company_id': cls.company.id} for name in ('Forecast Alice', 'Forecast Alice Smith')
        ])
        cls.alice, cls.alice_smith = cls.forecast_employees
        cls.forecast = cls.env['hr.leave.balance.forecast'].with_context(allowed_company_ids=cls.company.ids)
        cls.allocation = cls._create_allocation(cls, cls.time_type, 5, '2026-01-01')

    def _create_allocation(self, work_entry_type, days, date_from, date_to=False, employee=None, **values):
        allocation = self.env['hr.leave.allocation'].sudo().create({
            'employee_id': (employee or self.alice).id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': days,
            'date_from': date_from,
            'date_to': date_to,
            **values,
        })
        if allocation.state != 'validate':
            allocation._action_validate()
        return allocation

    def _create_leave(self, work_entry_type, date_from, date_to):
        leave = self.env['hr.leave'].sudo().create({
            'employee_id': self.alice.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': date_from,
            'request_date_to': date_to,
        })
        if leave.state != 'validate':
            leave._action_validate()
        return leave

    def _read_graph(self, domain, measure='remaining_hours'):
        return self.forecast.with_user(self.user_hrmanager).formatted_read_group(
            domain, ['date:month', 'employee_id', 'time_type_id'], [f'{measure}:sum'])

    def _get_line(self, domain, measure='remaining_hours'):
        return [group[f'{measure}:sum'] for group in self._read_graph(domain, measure)]

    @freeze_time('2026-01-15')
    def test_forecast_line(self):
        """The line has the 12 following months and includes the last day of the allocation."""
        self.allocation.date_to = '2026-05-01'
        self._create_allocation(self.time_type, 3, '2026-07-10')
        self._create_leave(self.time_type, '2026-03-02', '2026-03-03')
        domain = [('employee_id', '=', self.alice.id)]
        groups = self._read_graph(domain)
        # The graph will display 13 measures on 15/01 - 15/02 - 15/03 ...
        self.assertEqual(
            [group['date:month'][0] for group in groups],
            [str(date(2026, 1, 1) + relativedelta(months=month)) for month in range(13)])
        # The leave happens between 15/02 and 15/03 (so it will only be taken into account in the third measure)
        self.assertEqual(self._get_line(domain, 'allocated_hours'), [40, 40, 40, 40, 0, 0, 24, 24, 24, 24, 24, 24, 24])
        self.assertEqual(
            [group['remaining_hours:sum'] for group in groups], [40, 40, 24, 24, 0, 0, 24, 24, 24, 24, 24, 24, 24])

    @freeze_time('2026-01-15')
    def test_forecast_matches_consumed_leaves(self):
        """ The forecast is the same as the balances of ``_get_consumed_leaves`` """
        self.allocation.date_to = '2026-06-30'
        self._create_allocation(
            self.time_type, 0, '2026-01-01', accrual_plan_id=self.accrual_plan.id)._update_accrual()
        self._create_allocation(self.hour_time_type, 3, '2026-01-01')
        self._create_leave(self.time_type, '2026-04-06', '2026-04-10')
        self._create_leave(self.time_type, '2026-09-07', '2026-09-09')
        types = self.time_type | self.hour_time_type

        # Assert each measure of each line equals the consumed leave for the date of the measure
        for work_type in types:
            domain = [('employee_id', '=', self.alice.id), ('time_type_id', '=', work_type.id)]
            for month, remaining in enumerate(self._get_line(domain)):
                day = date(2026, 1, 15) + relativedelta(months=month)
                consumed = self.alice._get_consumed_leaves(work_type, day, ignore_future=True)[0]
                expected = sum(
                    data['hour_remaining_leaves']
                    for allocation, data in consumed[self.alice][work_type].items()
                    if allocation.date_from <= day and (not allocation.date_to or allocation.date_to >= day))
                self.assertAlmostEqual(remaining, expected, 3, f"{work_type.name} on {day}")

    @freeze_time('2026-01-15')
    def test_forecast_employee_search(self):
        """ Assert the redefined employee search works properly """
        self._create_allocation(self.time_type, 5, '2026-01-01', employee=self.alice_smith)

        def searched_employees(domain):
            return {group['employee_id'][0] for group in self._read_graph(domain)}

        self.assertEqual(searched_employees([('employee_id', 'ilike', 'forecast ali')]), set(self.forecast_employees.ids))
        self.assertEqual(searched_employees([('employee_id', 'ilike', 'Smith')]), {self.alice_smith.id})
        self.assertEqual(searched_employees([('employee_id', '=', 'Forecast Alice')]), {self.alice.id})
        self.assertEqual(searched_employees([('employee_id', 'in', [self.alice_smith.id])]), {self.alice_smith.id})
        # Without a positive search on the employee, nothing is computed.
        self.assertFalse(self._read_graph([('employee_id', 'not ilike', 'Smith')]))
        self.assertFalse(self._read_graph([]))

        # The search bar combines two searches on the same field with an "or".
        groups = self._read_graph(
            ['|', ('employee_id', '=', 'Forecast Alice'), ('employee_id', '=', self.alice_smith.id)])
        # Assert 2 * 13 measures were generated (one for Forecast Alice, and one for Forecast Alice Smith)
        self.assertEqual(len(groups), 26)

    @freeze_time('2026-01-15')
    def test_forecast_months(self):
        """The number of months is given by the date filters, with 24 months at most."""

        def get_forecast_dates(*date_domains):
            """Return the dates of the graph, and the last day the accruals were computed for."""
            domain = [('employee_id', '=', self.alice.id), *date_domains]
            return [group['date:month'][0] for group in self._read_graph(domain)]

        def next_months(months):
            # The domain of the "Next X Months" filters
            return ('date', '<', str(date(2026, 1, 15) + relativedelta(months=months + 1)))

        def expected_dates(months):
            return [str(date(2026, 1, 1) + relativedelta(months=month)) for month in range(months)]

        # Assert the graph is showing one measure at the start of the next 12 months + today's month
        self.assertEqual(get_forecast_dates(), expected_dates(13))
        # Same for 3 and 24 months
        self.assertEqual(get_forecast_dates(next_months(3)), expected_dates(4))
        self.assertEqual(get_forecast_dates(next_months(24)), expected_dates(25))

        # Assert the longest period is displayed when multiple filters are selected with "or"
        self.assertEqual(get_forecast_dates('|', next_months(3), next_months(6)), expected_dates(7))
        self.assertEqual(get_forecast_dates(('date', '<=', '2026-05-01')), expected_dates(4))
        # Simulate custom filters (they use smart date like 'today +3m')
        self.assertEqual(
            get_forecast_dates(('date', '>=', 'today'), ('date', '<=', 'today +3m')), expected_dates(4))
        # Assert never more than 24 months (+1 for today's month) are being displayed, even with a custom filter
        self.assertEqual(get_forecast_dates(next_months(36)), expected_dates(25))
        # Assert setting a custom filter on logs in the past doesn't show anything
        self.assertFalse(self._read_graph([('employee_id', '=', self.alice.id), ('date', '<', '2026-01-01')]))

    @freeze_time('2026-01-15')
    def test_forecast_frequency(self):
        """ Assert the 3 available chart points frequency generate points at expected dates"""
        self._create_leave(self.time_type, '2026-03-02', '2026-03-03')
        # The "Next 3 Months" filter
        domain = [('employee_id', '=', self.alice.id), ('date', '<', '2026-05-01')]

        def read_points(frequency):
            groups = self.forecast.with_user(self.user_hrmanager).with_context(
                time_off_forecast_frequency=frequency, fill_temporal=False,
            ).formatted_read_group(domain, ['date:day'], ['remaining_hours:sum'])
            return {group['date:day'][0]: group['remaining_hours:sum'] for group in groups}

        weeks = [date(2026, 1, 15) + relativedelta(weeks=week) for week in range(16)]
        self.assertEqual(read_points('week'), {
            str(day): 40 if day < date(2026, 3, 2) else 24 for day in weeks
        })
        self.assertEqual(read_points('two_weeks'), {
            str(day): 40 if day < date(2026, 3, 2) else 24 for day in weeks[::2]
        })
        self.assertEqual(read_points('month'), {'2026-01-15': 40, '2026-02-15': 40, '2026-03-15': 24, '2026-04-15': 24})

    @freeze_time('2026-01-15')
    def test_forecast_filter_type_external_company(self):
        """ The lines can be filtered by time type, and there is one line per type.
            Also assert the employees of the companies that are not selected are not displayed.
        """
        self._create_allocation(self.other_type, 2, '2026-01-01')
        self.assertEqual(len(self._read_graph([('employee_id', '=', self.alice.id)])), 26)
        for operator, value in (('=', self.other_type.id), ('ilike', 'Time Type 2')):
            self.assertEqual(self._get_line([
                ('employee_id', '=', self.alice.id), ('time_type_id', operator, value),
            ]), [16] * 13)

        self.alice_smith.company_id = self.external_company
        self.assertFalse(self._read_graph([('employee_id', '=', self.alice_smith.id)]))


@tagged('post_install', '-at_install')
class TestLeaveBalanceForecastTour(TestLeaveBalanceForecast, HttpCase):

    def test_leave_balance_forecast_tour(self):
        """ Assert the graph opens on the employee user, display the correct measures, and that no traceback are raised """
        alice_user = new_test_user(
            self.env, 'alice',
            groups='hr_holidays.group_hr_holidays_manager',
        )
        self.alice.user_id = alice_user
        self.start_tour('/odoo', 'leave_balance_forecast_tour', login='alice')
