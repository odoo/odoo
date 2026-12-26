from ast import literal_eval
from datetime import date

from freezegun import freeze_time
from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, HttpCase, tagged
from odoo.tools import mute_logger

from odoo.addons.base.tests.common import BaseCommon


@tagged('post_install', '-at_install')
class TestAccrualRule(BaseCommon):
    _test_user_groups = ('hr_holidays.group_hr_holidays_manager',)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.time_type = cls.env['hr.work.entry.type'].create({
            'name': 'Accrued Time Off',
            'code': 'ACCRUAL_RULE_TEST',
            'requires_allocation': True,
            'time_off_selectable': True,
            'unit_of_measure': 'day',
            'country_id': False,
        })
        cls.other_company = cls.env['res.company'].create({'name': 'Other Accrual Company'})

    def _create_rule(self, **values):
        return self.env['hr.leave.accrual.rule'].create({
            'name': 'One Day per Month',
            'work_entry_type_id': self.time_type.id,
            'added_value': 1,
            **values,
        })

    def test_defaults_and_unit(self):
        rule = self._create_rule()
        self.assertTrue(rule.active)
        self.assertEqual(rule.company_id, self.env.company)
        self.assertEqual(rule.employee_domain, '[]')
        self.assertEqual(rule.frequency_count, 1)
        self.assertEqual(rule.frequency, 'month')
        self.assertEqual(rule.expiry_type, 'never')
        self.assertEqual(rule.unit_of_measure, 'day')
        self.time_type.unit_of_measure = 'hour'
        self.assertEqual(rule.unit_of_measure, 'hour')
        self.assertTrue(rule._fields['unit_of_measure'].readonly)

    @mute_logger('odoo.sql_db')
    def test_positive_values(self):
        for values in [
            {'frequency_count': 0},
            {'frequency_count': -1},
            {'added_value': 0},
            {'added_value': -1},
            {'expiry_type': 'delay', 'validity_count': 0},
            {'expiry_type': 'delay', 'validity_count': -1},
        ]:
            with self.subTest(values=values), self.assertRaises(IntegrityError), self.env.cr.savepoint():
                self._create_rule(**values)

    @mute_logger('odoo.sql_db')
    def test_fixed_expiry(self):
        rule = self._create_rule(expiry_type='fixed', valid_until_day='31', valid_until_month='3')
        with self.assertRaises(IntegrityError), self.env.cr.savepoint():
            rule.valid_until_month = False
        rule.valid_until_month = '2'
        self.assertEqual(rule.valid_until_day, '29', "The day is clamped to the month")
        self._create_rule(expiry_type='delay', validity_count=2, validity_type='month')
        self._create_rule(expiry_type='delay', validity_count=0, validity_anchor='year')

    def test_expiry_dates(self):
        grant_date = date(2026, 5, 1)
        for values, expected in [
            ({'expiry_type': 'never'}, False),
            ({'expiry_type': 'delay', 'validity_count': 3, 'validity_type': 'month'}, date(2026, 7, 31)),
            ({'expiry_type': 'delay', 'validity_count': 1, 'validity_type': 'week'}, date(2026, 5, 7)),
            ({'expiry_type': 'delay', 'validity_count': 0, 'validity_type': 'year', 'validity_anchor': 'year'}, date(2026, 12, 31)),
            ({'expiry_type': 'delay', 'validity_count': 3, 'validity_type': 'month', 'validity_anchor': 'year'}, date(2027, 3, 31)),
            ({'expiry_type': 'fixed', 'valid_until_day': '31', 'valid_until_month': '3'}, date(2027, 3, 31)),
            ({'expiry_type': 'fixed', 'valid_until_day': '1', 'valid_until_month': '5'}, date(2026, 5, 1)),
            ({'expiry_type': 'fixed', 'valid_until_day': '29', 'valid_until_month': '2'}, date(2027, 2, 28)),
        ]:
            with self.subTest(values=values):
                self.assertEqual(self._create_rule(**values)._get_expiry_date(grant_date), expected)

    def test_calendar_aligned_periods(self):
        for values, expected in [
            ({'frequency': 'month'}, [(date(2026, 1, 1), date(2026, 1, 31)), (date(2026, 2, 1), date(2026, 2, 28))]),
            ({'frequency': 'month', 'frequency_count': 3}, [(date(2026, 1, 1), date(2026, 3, 31))]),
            ({'frequency': 'week'}, [(date(2026, 1, 5), date(2026, 1, 11)), (date(2026, 1, 12), date(2026, 1, 18))]),
            ({'frequency': 'year'}, []),
        ]:
            with self.subTest(values=values):
                periods = self._create_rule(**values)._get_periods(date(2026, 1, 10), date(2026, 3, 31))
                self.assertEqual(periods[:2], expected)

    def test_time_type_requires_allocation(self):
        self.time_type.requires_allocation = False
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._create_rule()

    def test_time_type_selectable(self):
        self.time_type.time_off_selectable = False
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._create_rule()

    def test_country_scope(self):
        country = self.env.ref('base.be')
        other_country = self.env.ref('base.us')
        # shared rules are only visible for the countries of the user companies
        self.env.company.sudo().country_id = country
        self.time_type.country_id = country
        self._create_rule(company_id=False, country_id=country.id)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._create_rule(company_id=False, country_id=other_country.id)

    def test_company_country_consistency(self):
        other_country = self.env.ref('base.be')
        if self.env.company.country_id == other_country:
            other_country = self.env.ref('base.us')
        if not self.env.company.country_id:
            self.env.company.sudo().country_id = self.env.ref('base.us')
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._create_rule(country_id=other_country.id)

    def test_company_access(self):
        own_rule = self._create_rule()
        shared_rule = self._create_rule(company_id=False)
        foreign_rule = self.env['hr.leave.accrual.rule'].sudo().create({
            'name': 'Other Company Rule',
            'work_entry_type_id': self.time_type.id,
            'added_value': 1,
            'company_id': self.other_company.id,
            'country_id': False,
        })
        rules = self.env['hr.leave.accrual.rule'].search([
            ('id', 'in', (own_rule | shared_rule | foreign_rule).ids),
        ])
        self.assertEqual(rules, own_rule | shared_rule)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            foreign_rule.with_env(self.env).write({'name': 'Not Allowed'})

    def test_officer_read_only(self):
        rule = self._create_rule()
        self.env.user.sudo().group_ids = self.env.ref('hr_holidays.group_hr_holidays_user')
        self.assertEqual(rule.name, 'One Day per Month')
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            rule.write({'added_value': 2})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self._create_rule()
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            rule.unlink()

    def test_employee_no_access(self):
        rule = self._create_rule()
        self.env.user.sudo().group_ids = self.env.ref('base.group_user')
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            rule.read(['name'])

    def test_allocation_link_and_editable_start_date(self):
        rule = self._create_rule()
        employee = self.env['hr.employee'].create({'name': 'Accrual Employee'})
        allocation = self.env['hr.leave.allocation'].create({
            'employee_id': employee.id,
            'accrual_rule_id': rule.id,
            'date_from': '2026-01-01',
        })
        self.assertEqual(allocation.work_entry_type_id, rule.work_entry_type_id)
        self.assertEqual(allocation.state, 'validate')
        action = allocation.action_open_accrual_rule()
        self.assertEqual(action['res_model'], rule._name)
        self.assertEqual(action['res_id'], rule.id)
        with Form(allocation, view='hr_holidays.hr_leave_allocation_view_form_manager') as form:
            form.date_from = '2026-02-01'
        self.assertEqual(str(allocation.date_from), '2026-02-01')

    def test_allocation_company_consistency(self):
        rule = self._create_rule()
        employee = self.env['hr.employee'].sudo().create({
            'name': 'Other Company Employee',
            'company_id': self.other_company.id,
        })
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.env['hr.leave.allocation'].sudo().create({
                'employee_id': employee.id,
                'accrual_rule_id': rule.id,
            })

    def test_rule_form(self):
        with Form(self.env['hr.leave.accrual.rule']) as form:
            form.name = 'UI Accrual Rule'
            form.work_entry_type_id = self.time_type
            form.added_value = 1
            form.frequency = 'week'
            with self.assertRaises(AssertionError):
                form.validity_count = 2
            form.expiry_type = 'delay'
            form.validity_count = 2
            form.validity_type = 'month'
            with self.assertRaises(AssertionError):
                form.valid_until_month = '3'
            form.expiry_type = 'fixed'
            form.valid_until_month = '3'
            form.valid_until_day = '31'
        self.assertEqual(form.record.expiry_type, 'fixed')
        self.assertEqual((form.record.valid_until_day, form.record.valid_until_month), ('31', '3'))

    def _create_employee(self, name, contract_date='2025-01-01', **values):
        return self.env['hr.employee'].create({
            'name': name,
            'contract_date_start': contract_date,
            'date_version': contract_date,
            **values,
        })

    def _rule_allocations(self, rule):
        return self.env['hr.leave.allocation'].search([('accrual_rule_id', '=', rule.id)], order='date_from, id')

    @freeze_time('2026-07-15')
    def test_run_rule_grants_matching_employees_once(self):
        matching = self._create_employee('Matching Accrual Employee')
        excluded = self._create_employee('Excluded Accrual Employee')
        rule = self._create_rule(
            employee_domain=repr([('id', '=', matching.id)]), added_value=2, date_start='2026-01-01')
        action = rule.action_run()
        allocations = self.env['hr.leave.allocation'].search(action['domain'])
        self.assertEqual(allocations.employee_id, matching)
        self.assertEqual(allocations.state, 'validate', "Rule grants are validated whatever the time type validation")
        self.assertEqual(allocations.work_entry_type_id, self.time_type)
        self.assertEqual(allocations.date_from, date(2026, 2, 1), "The first grant credits January at its end")
        self.assertFalse(allocations.date_to)
        self.assertAlmostEqual(allocations.number_of_days, 12, msg="January to June, 2 days each")
        self.assertEqual(rule.last_run_date, date(2026, 7, 14))

        rule.action_run()
        self.assertEqual(self._rule_allocations(rule), allocations)
        self.assertAlmostEqual(allocations.number_of_days, 12, msg="A rerun never grants twice")
        self.assertEqual(len(rule.grant_ids), 6)

        rule.employee_domain = repr([('id', 'in', (matching | excluded).ids)])
        with freeze_time('2026-08-02'):
            rule.action_run()
        self.assertAlmostEqual(allocations.number_of_days, 14)
        self.assertAlmostEqual(
            self._rule_allocations(rule).filtered(lambda a: a.employee_id == excluded).number_of_days, 2,
            msg="A newly matching employee only accrues forward, from July")

    @freeze_time('2026-07-15')
    def test_run_rule_prorata(self):
        employee = self._create_employee('Mid-Month Hire', contract_date='2026-03-16')
        rule = self._create_rule(
            employee_domain=repr([('id', '=', employee.id)]), added_value=2, date_start='2026-01-01')
        rule.action_run()
        self.assertAlmostEqual(self._rule_allocations(rule).number_of_days, 2 * 16 / 31 + 6, places=5)

    def test_run_rule_no_match(self):
        rule = self._create_rule(employee_domain="[('id', '=', 0)]", date_start='2026-01-01')
        action = rule.action_run()
        self.assertFalse(self.env['hr.leave.allocation'].search(action['domain']))

    @freeze_time('2026-07-15')
    def test_run_rule_seniority_domain(self):
        recent = self._create_employee('Recent Employee', contract_date='2026-01-01')
        older = self._create_employee('Older Employee', contract_date='2023-01-01')
        rule = self._create_rule(date_start='2026-06-01', employee_domain=repr([
            ('id', 'in', (recent | older).ids),
            ('seniority_years', '<', 2),
        ]))
        rule.action_run()
        self.assertEqual(self._rule_allocations(rule).employee_id, recent)

    @freeze_time('2026-07-15')
    def test_seniority(self):
        employees = {
            contract_date: self._create_employee(f'Employee {contract_date}', contract_date=contract_date)
            for contract_date in ['2024-07-15', '2024-07-16', '2024-02-29', '2025-04-16', '2026-07-15', '2026-09-01']
        }
        no_contract = self.env['hr.employee'].create({'name': 'No Contract'})
        no_contract.version_id.contract_date_start = False
        expected = {
            '2024-07-15': (2, 24),
            '2024-07-16': (1, 23),
            '2024-02-29': (2, 28),
            '2025-04-16': (1, 14),
            '2026-07-15': (0, 0),
            '2026-09-01': (0, 0),  # a future contract gives no seniority
        }
        for contract_date, values in expected.items():
            employee = employees[contract_date]
            self.assertEqual((employee.seniority_years, employee.seniority_months), values, contract_date)
        self.assertEqual((no_contract.seniority_years, no_contract.seniority_months), (0, 0))

        # the search agrees with the computed values for every operator
        all_employees = self.env['hr.employee'].browse([no_contract.id] + [e.id for e in employees.values()])
        for field_name in ['seniority_years', 'seniority_months']:
            for operator in ['=', '!=', '<', '<=', '>', '>=']:
                for value in [0, 1, 2, 14, 23, 24, 28, 29]:
                    domain = [('id', 'in', all_employees.ids), (field_name, operator, value)]
                    self.assertEqual(
                        self.env['hr.employee'].search(domain),
                        all_employees.filtered_domain([(field_name, operator, value)]),
                        domain,
                    )
            domain = [('id', 'in', all_employees.ids), (field_name, 'in', [0, 2])]
            self.assertEqual(
                self.env['hr.employee'].search(domain),
                all_employees.filtered(lambda e: e[field_name] in (0, 2)),
            )

        with self.assertRaises(UserError):
            self.env['hr.employee'].search([('seniority_months', '>=', -1)])
        with self.assertRaises(ValidationError):
            self._create_rule(employee_domain="[('seniority_years', '>=', -1)]")

    def test_tags_and_allocations_action(self):
        tag = self.env['hr.leave.accrual.rule.tag'].create({'name': 'Legal'})
        rule = self._create_rule(tag_ids=[(4, tag.id)])
        self.assertEqual(self.env['hr.leave.accrual.rule'].search([('tag_ids', 'in', tag.ids)]), rule)
        action = rule.action_open_allocations()
        self.assertEqual(action['context'].get('search_default_current_year'), 1)

    @freeze_time('2026-07-15')
    def test_run_rule_country_scope(self):
        employee = self._create_employee('Country Scoped Employee')
        self.env.company.sudo().country_id = self.env.ref('base.be')
        # the record rule hides shared rules of countries outside the user companies
        rule = self.env['hr.leave.accrual.rule'].sudo().create({
            'name': 'US Rule',
            'work_entry_type_id': self.time_type.id,
            'added_value': 1,
            'company_id': False,
            'country_id': self.env.ref('base.us').id,
            'employee_domain': repr([('id', '=', employee.id)]),
            'date_start': '2026-01-01',
        })
        rule.action_run()
        self.assertFalse(self._rule_allocations(rule))

    @freeze_time('2026-07-15')
    def test_run_rule_scopes_employees(self):
        own_employee = self._create_employee('Own Company Employee')
        archived_employee = self._create_employee('Archived Employee', active=False)
        other_employee = self.env['hr.employee'].sudo().create({
            'name': 'Other Company Employee',
            'company_id': self.other_company.id,
            'contract_date_start': '2025-01-01',
            'date_version': '2025-01-01',
        })
        rule = self._create_rule(date_start='2026-06-01', employee_domain=repr([
            ('id', 'in', (own_employee | archived_employee | other_employee).ids),
        ]))
        rule.action_run()
        self.assertEqual(self._rule_allocations(rule).employee_id, own_employee)

    @freeze_time('2027-04-15')
    def test_run_rule_buckets_by_expiry(self):
        employee = self._create_employee('Bucket Employee')
        rule = self._create_rule(
            employee_domain=repr([('id', '=', employee.id)]), date_start='2026-03-01',
            expiry_type='fixed', valid_until_day='31', valid_until_month='3')
        rule.action_run()
        allocations = self._rule_allocations(rule)
        self.assertEqual(allocations.mapped('date_to'), [date(2027, 3, 31), date(2028, 3, 31)])
        self.assertEqual(allocations.mapped('number_of_days'), [12, 1],
            "March 2026 to February 2027 expire on 31/03/2027, March 2027 on 31/03/2028")

    @freeze_time('2026-07-15')
    def test_run_rule_balance_cap(self):
        employee = self._create_employee('Capped Employee')
        self.time_type.write({'accrual_cap': True, 'accrual_max_balance': 5})
        rule = self._create_rule(
            employee_domain=repr([('id', '=', employee.id)]), added_value=2, date_start='2026-01-01')
        rule.action_run()
        self.assertAlmostEqual(self._rule_allocations(rule).number_of_days, 5)
        self.assertEqual(
            rule.grant_ids.sorted('period_end').mapped('granted_amount'), [2, 2, 1, 0, 0, 0])
        self.assertEqual(set(rule.grant_ids.mapped('computed_amount')), {2})

    @freeze_time('2027-04-15')
    def test_carryover(self):
        employee = self._create_employee('Carry-Over Employee')
        self.time_type.write({
            'accrual_carryover': 'limited',
            'accrual_max_carryover': 5,
            'accrual_carryover_validity_count': 3,
            'accrual_carryover_validity_type': 'month',
        })
        rule = self._create_rule(
            employee_domain=repr([('id', '=', employee.id)]), date_start='2026-03-01',
            expiry_type='fixed', valid_until_day='31', valid_until_month='3')
        rule.action_run()
        Allocation = self.env['hr.leave.allocation']
        carried = Allocation._process_accrual_rule_expirations(date(2027, 3, 31))
        self.assertEqual(len(carried), 1)
        self.assertTrue(carried.is_accrual_rule_carryover)
        self.assertEqual((carried.date_from, carried.date_to), (date(2027, 4, 1), date(2027, 6, 30)))
        self.assertAlmostEqual(carried.number_of_days, 5, msg="12 unused days, carried over up to 5")
        self.assertFalse(Allocation._process_accrual_rule_expirations(date(2027, 3, 31)), "Carry-over runs once")

    def test_run_rule_archived(self):
        rule = self._create_rule(active=False)
        with self.assertRaises(UserError):
            rule.action_run()

    def test_invalid_domain(self):
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._create_rule(employee_domain='not a domain')

    def test_run_rule_officer_denied(self):
        rule = self._create_rule()
        self.env.user.sudo().group_ids = self.env.ref('hr_holidays.group_hr_holidays_user')
        with self.assertRaises(AccessError):
            rule.action_run()

    @mute_logger('odoo.sql_db')
    @freeze_time('2026-07-15')
    def test_grant_identity(self):
        employee = self._create_employee('Accrual Employee')
        rule = self._create_rule(employee_domain=repr([('id', '=', employee.id)]), date_start='2026-06-01')
        rule.action_run()
        grant = rule.grant_ids
        self.assertEqual(len(grant), 1)
        with self.assertRaises(IntegrityError), self.env.cr.savepoint():
            grant.copy()


@tagged('post_install', '-at_install')
class TestAccrualRuleTour(HttpCase):

    def test_create_accrual_rule(self):
        self.env['hr.employee'].create([
            {
                'name': 'Recently Hired Accrual Employee',
                'contract_date_start': fields.Date.today(),
            },
            {
                'name': 'Long Serving Accrual Employee',
                'contract_date_start': fields.Date.subtract(fields.Date.today(), years=3),
            },
        ])
        time_type = self.env['hr.work.entry.type'].create({
            'name': 'Accrual Tour Time Off',
            'code': 'ACCRUAL_TOUR_TEST',
            'requires_allocation': True,
            'time_off_selectable': True,
            'unit_of_measure': 'day',
            # the form offers the time types of the company country first
            'country_id': self.env.company.country_id.id,
        })
        self.start_tour('/odoo?debug=0', 'hr_holidays_accrual_rule_tour', login='admin')
        rule = self.env['hr.leave.accrual.rule'].search([('name', '=', 'UI Monthly Accrual')])
        self.assertEqual(len(rule), 1)
        self.assertEqual(rule.work_entry_type_id, time_type)
        self.assertEqual(rule.frequency, 'month')
        self.assertEqual(rule.added_value, 1.5)
        self.assertEqual(literal_eval(rule.employee_domain), [('seniority_years', '>', 1)])
