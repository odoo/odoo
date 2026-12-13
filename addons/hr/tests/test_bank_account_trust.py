# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime
from dateutil.relativedelta import relativedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, RedirectWarning, ValidationError
from odoo.tests import Form, TransactionCase, freeze_time, new_test_user, tagged


@tagged('-at_install', 'post_install')
class TestBankAccountTrust(TransactionCase):

    def _setup_bank_trust(self):
        if 'account' not in self.env['ir.module.module']._installed():
            self.skipTest("account is not installed, so every user can trust bank accounts")
        self.hr_officer = new_test_user(self.env, login='hr_officer', groups='hr.group_hr_user')
        self.accountant = new_test_user(self.env, login='accountant', groups='hr.group_hr_user,account.group_validate_bank_account')
        self.employee = self.env['hr.employee'].create({'name': 'Employee'})
        self.employee.bank_account_ids = [Command.create({
            'account_number': 'BE68539007547034',
            'partner_id': self.employee.work_contact_id.id,
        })]

    def _get_trust_forms(self, user):
        wizard = self.env['hr.bank.account.allocation.wizard'].with_user(user).create({
            'employee_id': self.employee.id,
        })
        return Form(self.employee.with_user(user)), Form(wizard).allocation_ids.edit(0)

    def test_trust_toggles_with_validation_rights(self):
        self._setup_bank_trust()
        employee_form, line_form = self._get_trust_forms(self.accountant)
        employee_form.is_trusted_bank_account = True
        line_form.trusted = True

    def test_department_plans_smart_button_no_plans(self):
        """
        A manager opening the department of one of their employees (through the
        employee's page) must see 0 plans on the smart button, and clicking it
        must not display any plan nor raise an error.
        """
        # Plans without department (e.g. Onboarding/Offboarding) count for every department
        self.env['mail.activity.plan'].search([]).action_archive()

        manager_user = new_test_user(self.env, login='plan_manager', groups='base.group_user')
        manager = self.env['hr.employee'].create({
            'name': 'Plan Manager',
            'user_id': manager_user.id,
        })
        department = self.env['hr.department'].create({
            'name': 'Department Without Plans',
            'manager_id': manager.id,
        })
        employee = self.env['hr.employee'].create({
            'name': 'Employee Without Plans',
            'department_id': department.id,
            'parent_id': manager.id,
        })

        # Open employee public profile and follow department link as plan_manager
        public_emp = self.env['hr.employee.public'].with_user(manager_user).browse(employee.id)
        self.assertEqual(public_emp.department_id, department)

        department_as_manager = department.with_user(manager_user).with_context(
            allowed_company_ids=self.env.company.ids,
        )
        dept_form = Form(department_as_manager)
        self.assertEqual(dept_form.name, 'Department Without Plans')
        self.assertEqual(dept_form.plans_count, 0)

        # Clicking the Plans smart button opens Employee Plans list/kanban without forcing form view
        action = department_as_manager.action_plan_from_department()
        self.assertEqual(action['res_model'], 'mail.activity.plan')
        self.assertEqual(action['name'], 'Employee Plans')

        Plan = self.env['mail.activity.plan'].with_user(manager_user).with_context(**action['context'])
        views = Plan.get_views([(False, 'list'), (False, 'kanban')])
        self.assertIn('list', views['views'])
        result = Plan.web_search_read(action['domain'], {'name': {}})
        self.assertEqual(result['length'], 0)
        self.assertEqual(result['records'], [])

    def _setup_contract_versions(self):
        self.company = self.env.ref('base.test_company')
        self.env.user.company_id = self.company
        self.employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2025-01-01'
        })

    def create_version(self, date_version):
        return self.employee.create_version({
            'date_version': date_version,
        })

    def create_versions(self, *dates):
        res = self.env["hr.version"]
        for date_version in dates:
            res |= self.create_version(date_version)
        return res

    def assert_get_contract_versions(self, date_start, date_end, versions_per_contract_expected):
        versions_per_contract = self.employee._get_contract_versions(date_start, date_end)[self.employee.id]
        self.assertEqual(len(versions_per_contract), len(versions_per_contract_expected), "%s contract should be found" % len(versions_per_contract_expected))
        for vpc, vpc_e in zip(versions_per_contract.values(), versions_per_contract_expected):
            self.assertEqual(vpc, vpc_e, "invalid number of versions (%s instead of %s) for this contract : contract_date_start : %s" % (len(vpc), len(vpc_e), vpc_e[0].contract_date_start))

    def assert_get_contracts(self, date_start, date_end, use_latest_version, contracts_expected):
        contracts = self.employee._get_contracts(date_start, date_end, use_latest_version)[self.employee.id]
        for c, c_e in zip(contracts, contracts_expected):
            self.assertEqual(c, c_e, "invalid contracts")

    def setup_1contract_5version(self):
        contract_versions = self.employee.version_id | self.create_versions(
            date(2025, 4, 1),
            date(2025, 6, 1),
            date(2025, 7, 1),
            date(2025, 7, 31)
        )
        contract_versions.contract_date_start = date(2025, 4, 1)
        contract_versions.contract_date_end = date(2025, 7, 31)
        versions_not_in_contract = self.create_version(date(2025, 8, 1))
        return contract_versions, versions_not_in_contract

    def setup_2contract_1version_each(self):
        contract_1_version = self.employee.version_id
        contract_1_version.contract_date_start = date(2025, 4, 1)
        contract_1_version.contract_date_end = date(2025, 5, 15)

        contract_2_version = self.create_version(date(2025, 6, 1))
        contract_2_version.contract_date_start = date(2025, 6, 15)
        contract_2_version.contract_date_end = date(2025, 7, 31)

        return contract_1_version, contract_2_version

    def test_2contract_1version_each_w_date_start(self):
        # all versions of all contracts
        self._setup_contract_versions()
        contract_1_version, contract_2_version = self.setup_2contract_1version_each()
        self.assert_get_contract_versions(
            date(2025, 3, 1),
            None,
            [contract_1_version, contract_2_version]
        )
        #  all versions of the second contract
        self.assert_get_contract_versions(
            date(2025, 6, 15),
            None,
            [contract_2_version]
        )
        # the latest version of each contract
        self.assert_get_contracts(
            date(2025, 3, 1),
            None,
            True,
            contract_1_version | contract_2_version
        )
        # the first before the start date, of each contract
        self.assert_get_contracts(
            date(2025, 3, 1),
            None,
            False,
            contract_1_version | contract_2_version
        )

    def test_2contract_1version_each_w_date_end(self):
        # all versions of all contracts
        self._setup_contract_versions()
        contract_1_version, contract_2_version = self.setup_2contract_1version_each()
        self.assert_get_contract_versions(
            None,
            date(2025, 8, 31),
            [contract_1_version, contract_2_version]
        )
        # all versions of the first contract
        self.assert_get_contract_versions(
            None,
            date(2025, 6, 15),
            [contract_1_version, contract_2_version]
        )
        # all versions of the first contract
        self.assert_get_contract_versions(
            None,
            date(2025, 6, 14),
            [contract_1_version]
        )
        # the first before the end date, of each contract
        self.assert_get_contracts(
            None,
            date(2025, 8, 31),
            True,
            contract_1_version | contract_2_version
        )
        # the first version of each contract
        self.assert_get_contracts(
            None,
            date(2025, 8, 31),
            False,
            contract_1_version | contract_2_version
        )

    def setup_2contract_3version_each(self):
        contract_1_versions = self.employee.version_id | self.create_versions(
            date(2025, 4, 1),
            date(2025, 5, 15),
        )
        contract_1_versions.contract_date_start = date(2025, 4, 1)
        contract_1_versions.contract_date_end = date(2025, 5, 15)

        versions_not_in_contract = self.create_version(date(2025, 5, 16))

        contract_2_versions = self.create_versions(
            date(2025, 6, 1),
            date(2025, 6, 15),
            date(2025, 7, 31),
        )
        contract_2_versions.contract_date_start = date(2025, 6, 15)
        contract_2_versions.contract_date_end = date(2025, 7, 31)

        versions_not_in_contract |= self.create_version(date(2025, 8, 1))

        return contract_1_versions, contract_2_versions, versions_not_in_contract

    def _setup_emp_bank_account(self):
        self.env.company.country_id = self.env.ref('base.us')
        self.employee = self.env['hr.employee'].create({'name': 'Paul'})
        self.partner = self.employee.work_contact_id

    def _create_account(self, account_number, partner=None):
        return self.env['res.partner.bank'].create({
            'account_number': account_number,
            'partner_id': (partner or self.partner).id,
        })

    def test_other_account_numbers_accepted(self):
        self._setup_emp_bank_account()
        for account_number in (
            'BE68 5390 0754 7034',  # valid IBAN
            'MA64 0115 1900 0001 2050 0053 4921',  # IBAN of a country without IBAN template
            '123456789',  # national number: checked by the payment reports
            '001-0514981-84',  # old Belgian number: refused by the Belgian localization only
        ):
            with self.subTest(account_number=account_number):
                self.assertTrue(self._create_account(account_number))

    def test_link_wrong_iban_to_employee(self):
        """An account created without the employee is checked once linked to the employee."""
        self._setup_emp_bank_account()
        partner = self.env['res.partner'].create({'name': 'Joint account'})
        account = self._create_account('BE68539007547035', partner)
        with self.assertRaisesRegex(ValidationError, "must be a valid IBAN"):
            self.employee.bank_account_ids = [Command.link(account.id)]
        with self.assertRaisesRegex(ValidationError, "must be a valid IBAN"):
            self.env['hr.employee'].create({'name': 'Amina', 'bank_account_ids': [Command.link(account.id)]})

    def test_looks_like_iban(self):
        self._setup_emp_bank_account()
        bank = self.env['res.partner.bank']
        self.assertTrue(bank._looks_like_iban('BE68 5390 0754 7034'))
        self.assertTrue(bank._looks_like_iban('MA64 0115 1900 0001 2050 0053 4921'))
        self.assertFalse(bank._looks_like_iban('MA65 0115 1900 0001 2050 0053 4921'))
        self.assertFalse(bank._looks_like_iban('001-0514981-84'))
        self.assertFalse(bank._looks_like_iban(False))

    def test_employee_profile_tour(self):
        employee = self.env['hr.employee'].create({
            'name': 'Johnny H.',
        })
        Bank = self.env['res.partner.bank'].with_context(default_partner_id=employee.work_contact_id.id)
        with Form(employee) as emp_form:
            for acc_number in ('1', '2', '3'):
                with Form(Bank) as bank_form:
                    bank_form.account_number = acc_number
                emp_form.bank_account_ids.add(bank_form.save())

        self.assertEqual(len(employee.bank_account_ids), 3)
        self.assertTrue(employee.has_multiple_bank_accounts)
        total = 0
        for ba in employee.bank_account_ids:
            ba_percentage = employee.salary_distribution[str(ba.id)]['amount']
            ba_is_percentage = employee.salary_distribution[str(ba.id)]['amount_is_percentage']
            self.assertEqual(ba_is_percentage, True)
            self.assertAlmostEqual(ba_percentage, 33.33, delta=0.011)
            total += ba_percentage
        self.assertAlmostEqual(total, 100.0, "Total must amount to 100.")

    def _setup_version_cron(self):
        self.env.user.company_id = self.add_company(
            'base.test_company', {'name': 'Pokémon Center', 'phone': '+32404040404'}
        )
        with freeze_time("2020-10-07"):
            self.employee = self.env['hr.employee'].create(
                {
                    'name': 'Charizard',
                    'work_phone': '+32404040404',
                    "distance_home_work": 32,
                    "distance_home_work_unit": 'miles',
                }
            )

    def test_version_cron_update_no_fields(self):
        """
        Employees should not see their fields be updated if the CRON does not
        change their version.
        """
        self._setup_version_cron()
        with freeze_time('2023-10-06'):
            self.employee.create_version(
                {'date_version': '2023-10-07', "distance_home_work": 40}
            )

        # Saving current employee data to compare later on
        employee_values = {}
        # some fields cannot be accessed. We need to filter them out
        employee_fields = [
            field
            for field in self.env['hr.employee']._fields
            if hasattr(self.employee, field)
        ]
        for field in employee_fields:
            employee_values[field] = self.employee[field]

        # Should not change to new version
        with freeze_time('2023-10-06'):
            self.env['hr.employee']._cron_update_current_version_id()

        for field in employee_fields:
            self.assertEqual(
                employee_values[field],
                self.employee[field],
                f"""No field should change if _cron_update_current_version_id() does not change the version.
    However, the field {field} changed""",
            )

    def test_get_version_without_any_version(self):
        """
        _get_version() should not raise an IndexError and should return an
        empty recordset when the employee has no version at all, neither
        active nor archived (e.g. an employee left over by a faulty
        migration script).
        """
        self._setup_version_cron()
        # Bypass the ORM guards preventing an employee from losing its last
        # version (_unlink_except_last_version, write() on 'active'), as
        # this is precisely the invalid state a bad migration can produce.
        self.env.cr.execute("DELETE FROM hr_version WHERE employee_id = %s", (self.employee.id,))
        self.employee.invalidate_recordset(['version_ids'])
        self.assertFalse(self.employee.version_ids)
        self.assertFalse(self.employee._get_version())

    def test_shared_private_link_permissions(self):
        """
        Employees not part of group_hr_user are not supposed to be able to see
        private employees pages (e.g.: from a shared link).
        Verify that get_views raises the expected RedirectWarning to the public employee list.
        """
        user_amy = new_test_user(
            self.env,
            name="Amy Rose",
            login='amy',
            groups='base.group_user'  # cannot access private employee profiles
        )
        employee_sonic = self.env['hr.employee'].create({
            'name': 'Sonic the Hedgehog',
        })
        with self.assertRaises(RedirectWarning) as cm:
            self.env['hr.employee'].with_user(user_amy).get_views([(False, 'form')])

        message, action_id, button_text = cm.exception.args[:3]
        self.assertEqual(
            ' '.join(message.split()),
            'You are not allowed to access "Employee" (hr.employee) records. We can redirect you to the public employee list.',
        )
        self.assertEqual(action_id, self.env.ref('hr.hr_employee_public_action').id)
        self.assertEqual(button_text, "Employees profile")
        self.assertEqual(
            self.env['hr.employee.public'].with_user(user_amy).browse(employee_sonic.id).name,
            'Sonic the Hedgehog',
        )

    def test_trust_toggles_readonly_without_validation_rights(self):
        self._setup_bank_trust()
        employee_form, line_form = self._get_trust_forms(self.hr_officer)
        with self.assertRaises(AssertionError):
            employee_form.is_trusted_bank_account = True
        with self.assertRaises(AssertionError):
            line_form.trusted = True
