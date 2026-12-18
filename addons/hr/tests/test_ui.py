# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date

from odoo.tests import Form, TransactionCase, freeze_time, tagged, new_test_user


@tagged('-at_install', 'post_install')
class TestEmployeeUi(TransactionCase):
    """ The employee flows, checked on the server: the views a user opens are loaded and their records read with every
    field of the view, as the web client does. The behaviour of the widgets is tested by the Hoot tests. """

    def _read_view_records(self, model, view_type, domain, view_id=False):
        """ Load the ``view_type`` view of ``model`` (a recordset giving the user and the context) and read the
        records matching ``domain`` with every field of the view, as the web client does: an access error on any
        field of the view fails the test.

        :return: the records read, as a list of dicts
        """
        views = model.get_views([(view_id, view_type)])
        specification = {field_name: {} for field_name in views['models'][model._name]['fields']}
        return model.web_search_read(domain, specification, limit=80)['records']

    def test_employee_profile_tour(self):
        """An internal user can open the public directory, a colleague's profile and its own preferences."""
        user = new_test_user(self.env, login='davidelora', groups='base.group_user')
        johnny_user = new_test_user(self.env, login="johnny", name="Johnny H.")

        johnny, _david = self.env['hr.employee'].create([{
            'name': 'Johnny H.',
            "user_id": johnny_user.id,
        }, {
            'name': 'David Elora',
            'user_id': user.id,
        }])

        # an internal user opens the employees directory, then the profile of Johnny, then their own preferences
        public_employees = self.env['hr.employee.public'].with_user(user)
        directory = self._read_view_records(public_employees, 'kanban', [('name', '=', 'Johnny H.')])
        self.assertEqual([record['id'] for record in directory], [johnny.id])
        profile = self._read_view_records(public_employees, 'form', [('id', '=', johnny.id)])
        self.assertEqual(profile[0]['name'], 'Johnny H.')
        preferences_form = Form(user.with_user(user), view='hr.res_users_view_form_preferences')
        self.assertEqual(preferences_form.name, user.name)

    @freeze_time('2024-01-01')
    def test_version_timeline_auto_save_tour(self):
        """Contract dates and fixed term set from the form are saved, and a later version has no contract."""
        # as payroll tap access will be overridden by hr_payroll
        is_payroll_installed = self.env['ir.module.module'].search_count([
            ('name', '=', 'hr_payroll'), ('state', '=', 'installed')])
        group = 'hr_payroll.group_hr_payroll_manager' if is_payroll_installed else 'hr.group_hr_manager'
        user = new_test_user(self.env, login='alice', groups=group)
        bob_user = new_test_user(self.env, login="Bob", name="Bob M.")

        _, bob_employee = self.env['hr.employee'].create([
            {
                'name': 'Alice',
                'user_id': user.id,
            },
            {
                'name': 'Bob M.',
                "user_id": bob_user.id,
                'employee_type_id': self.env.ref('hr.contract_type_employee').id,
            },
        ])
        bob_as_alice = bob_employee.with_user(user)
        self.assertFalse(bob_as_alice.contract_date_start)

        # the contract dates set in the form, then confirmed as a fixed term in the end of contract dialog
        with Form(bob_as_alice) as employee_form:
            employee_form.contract_date_start = date(2024, 1, 10)
            employee_form.contract_date_end = date(2024, 1, 11)
        bob_as_alice.fixed_term = True
        self.assertEqual(bob_employee.version_id.contract_date_start, date(2024, 1, 10))
        self.assertEqual(bob_employee.version_id.contract_date_end, date(2024, 1, 11))
        self.assertTrue(bob_employee.version_id.fixed_term)

        # a new version after the end of the contract has no contract
        new_version = bob_as_alice.create_version({'date_version': date(2024, 1, 12)})
        self.assertEqual(new_version, bob_employee.version_ids[-1])
        self.assertFalse(bob_employee.version_ids[-1].contract_date_start)

    def test_create_employee_with_hr_rights(self):
        """An HR officer can open the employee kanban and create an employee from the form."""
        hr_user = new_test_user(self.env, login='hr_user', groups='hr.group_hr_user')
        employees = self.env['hr.employee'].with_user(hr_user)
        self._read_view_records(employees, 'kanban', [])
        with Form(employees) as employee_form:
            employee_form.name = 'My Employee'

        self.assertTrue(self.env['hr.employee'].search([('name', 'ilike', 'My Employee')]))

    def test_first_contract_date_with_hr_user_rights(self):
        """An HR officer reads the first contract date in the employee kanban view."""
        hr_user = new_test_user(self.env, login='hr_user', groups='hr.group_hr_user')
        employee = self.env['hr.employee'].create({
            'name': 'Contract Employee',
            'contract_date_start': date(2024, 1, 10),
        })

        # an HR officer opens the employees kanban, which shows the first contract date
        records = self._read_view_records(
            self.env['hr.employee'].with_user(hr_user), 'kanban', [('id', '=', employee.id)],
            view_id=self.env.ref('hr.hr_kanban_view_employees').id,
        )
        self.assertEqual(str(records[0]['first_contract_date']), '2024-01-10')
