# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime
from psycopg2.errors import CheckViolation

from odoo.tests import tagged
from odoo.tests.common import freeze_time
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import mute_logger

from odoo.addons.hr.models.hr_version import format_date_abbr
from collections import OrderedDict
from itertools import chain
from lxml import etree

from odoo import Command
from odoo.exceptions import MissingError
from odoo.tests import Form, HttpCase, new_test_user
from odoo.addons.hr.tests.common import TestHrCommon
from odoo.addons.mail.tests.common import MailCase, mail_new_test_user


@tagged('post_install', '-at_install')
class TestHrVersion(TestHrCommon, HttpCase):
    def test_dates_constraints(self):
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01'
        })
        self.assertFalse(employee.contract_date_start)
        self.assertFalse(employee.contract_date_end)

        employee.write({
            'contract_date_start': '2020-01-01',
            'contract_date_end': False
        })
        self.assertEqual(employee.contract_date_start, date(2020, 1, 1))
        self.assertFalse(employee.contract_date_end)

        employee.write({
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31'
        })
        self.assertEqual(employee.contract_date_start, date(2020, 1, 1))
        self.assertEqual(employee.contract_date_end, date(2020, 12, 31))

        employee.write({
            'contract_date_start': False,
            'contract_date_end': False
        })
        self.assertFalse(employee.contract_date_start)
        self.assertFalse(employee.contract_date_end)

        with self.assertRaises(CheckViolation), mute_logger('odoo.sql_db'):
            employee.write({
                'contract_date_start': False,
                'contract_date_end': '2020-12-31'
            })

        with self.assertRaises(ValidationError):
            employee.write({
                'contract_date_start': '2021-01-01',
                'contract_date_end': '2020-12-31'
            })


    def test_contracts_no_overlap(self):
        # Simple overlap cases
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31'
        })

        with self.assertRaises(ValidationError):
            employee.create_version({
                'date_version': '2019-06-01',
                'contract_date_start': '2019-06-01',
                'contract_date_end': '2020-05-31'
            })

        with self.assertRaises(ValidationError):
            employee.create_version({
                'date_version': '2020-06-01',
                'contract_date_start': '2020-06-01',
                'contract_date_end': '2021-05-31'
            })

        with self.assertRaises(ValidationError):
            employee.create_version({
                'date_version': '2020-02-01',
                'contract_date_start': '2020-02-01',
                'contract_date_end': '2020-10-31'
            })

        # It should not detect overlap with archived versions
        employee.create_version({
            'active': False,
            'date_version': '2019-06-01',
            'contract_date_start': '2019-06-01',
            'contract_date_end': '2020-05-31'
        })


    def test_dates_synchronisation(self):
        """
        All versions that share or will share (at the end of a 'write')
        the same contract_date_start are synchronized.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2021-12-31',
        })
        v1 = employee.version_id

        v2 = employee.create_version({
            'date_version': '2021-01-01',
            'contract_date_end': '2022-12-31',
        })
        self.assertEqual(v2.contract_date_end, date(2022, 12, 31))
        self.assertEqual(v1.contract_date_end, v2.contract_date_end)

        v1.write({
            'contract_date_start': '2021-01-01',
        })
        self.assertEqual(v1.contract_date_start, date(2021, 1, 1))
        self.assertEqual(v1.contract_date_start, v2.contract_date_start)

        v2.write({
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-12-31',
        })
        self.assertEqual(v2.contract_date_start, date(2020, 1, 1))
        self.assertEqual(v1.contract_date_start, v2.contract_date_start)
        self.assertEqual(v2.contract_date_end, date(2020, 12, 31))
        self.assertEqual(v1.contract_date_end, v2.contract_date_end)

        v3 = employee.create_version({
            'date_version': '2030-01-01',
            'contract_date_start': '2030-01-01',
        })
        versions = []
        for i in range(4):
            versions.append(employee.create_version({
                'date_version': f'20{31 + i}-01-01',
            }))
        v3.write({
            'contract_date_end': '2040-12-31',
        })
        for version in versions:
            self.assertEqual(version.contract_date_end, date(2040, 12, 31))


    def test_in_out_contract(self):
        """
        Check that an employee is in or out of the contract at a specific date.
        """
        # If no contract dates are defined, the employee is not considered in contract
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        self.assertFalse(employee._is_in_contract(date(2010, 1, 1)))
        self.assertFalse(employee._is_in_contract(date(2020, 1, 1)))
        self.assertFalse(employee._is_in_contract(date(2030, 1, 1)))

        # In a permanent contract, the employee is contract since the contract_date_start
        employee.contract_date_start = '2020-01-01'
        self.assertFalse(employee._is_in_contract(date(2010, 1, 1)))
        self.assertTrue(employee._is_in_contract(date(2020, 1, 1)))
        self.assertTrue(employee._is_in_contract(date(2030, 1, 1)))

        # In a fixed term contract, the employee is contract in between the contract dates
        employee.contract_date_end = '2029-12-31'
        self.assertFalse(employee._is_in_contract(date(2010, 1, 1)))
        self.assertTrue(employee._is_in_contract(date(2020, 1, 1)))
        self.assertFalse(employee._is_in_contract(date(2030, 1, 1)))


    def test_field_block_start_date(self):
        job_a, job_b = self.env['hr.job'].create([{'name': 'Job A'}, {'name': 'Job B'}])
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'job_id': job_a.id,
        })
        v1 = employee.version_id
        v2 = employee.create_version({'date_version': '2022-01-01'})
        v3 = employee.create_version({'date_version': '2024-06-01', 'job_id': job_b.id})
        self.assertEqual(v1._get_field_block_start_date('job_id'), date(2020, 1, 1))
        self.assertEqual(v2._get_field_block_start_date('job_id'), date(2020, 1, 1))
        self.assertEqual(v3._get_field_block_start_date('job_id'), date(2024, 6, 1))


    def test_delete_version(self):
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
        })
        v1 = employee.version_id
        v2 = employee.create_version({
            'date_version': '2021-01-01',
        })
        v3 = employee.create_version({
            'date_version': '2022-01-01',
        })
        self.assertEqual(employee.current_version_id, v3)

        v3.unlink()
        self.assertEqual(employee.current_version_id, v2)
        v1.unlink()
        self.assertEqual(employee.current_version_id, v2)
        with self.assertRaises(ValidationError):
            v2.unlink()


    def test_multi_edit_multi_employees_incompatible(self):
        """
        Test the multi-edit when there is one version per employee, one with incompatible dates
        """
        employee_john, employee_rob = self.env['hr.employee'].create([
            {
                'name': 'John Doe',
                'date_version': '2020-01-01',
                'contract_date_start': '2020-01-01',
                'contract_date_end': '2020-10-10'
            },
            {
                'name': 'Rob Carter',
                'date_version': '2020-10-18',
                'contract_date_start': '2020-10-18',
            }
        ])
        versions = (employee_john | employee_rob).version_id
        versions |= employee_john.create_version({
            'date_version': '2021-08-01',
            'contract_date_start': '2021-08-01',
        })
        with self.assertRaises(ValidationError):
            versions.write({
                'contract_date_start': '2021-10-10'
            })


    def test_search_on_version_fields(self):
        Department = self.env['hr.department']
        rd_dep = Department.create({
            'name': 'Research and devlopment',
        })
        employee1, employee2 = employees = self.env['hr.employee'].create([
            {
                'contract_date_start': '2020-10-10',
                'wage': 3000,
                'name': 'Employee1',
                'hr_responsible_id': self.res_users_hr_manager.id,
                'department_id': rd_dep.id,
            },
            {
                'contract_date_start': '2022-10-10',
                'wage': 2000,
                'name': 'Employee2',
            },
        ])
        internal_user = mail_new_test_user(
            self.env,
            email='internal_user@example.com',
            login='internal_user',
            name='Internal User',
        )
        self.employee.department_id = rd_dep
        self.employee.user_id = internal_user

        HrEmployeePublic_with_internal_user = self.env['hr.employee.public'].with_user(internal_user)
        with self.assertRaises(AccessError, msg="Internal user should not be able to access to hr.employee model"):
            HrEmployeePublic_with_internal_user.search([
                ('employee_id.contract_date_start', '<', '2022-01-01'),
                ('id', 'in', employees.ids),
            ])
        with self.assertRaises(AccessError, msg="Internal user should not be able to access to hr.employee model"):
            HrEmployeePublic_with_internal_user.search([('employee_id.wage', '=', 2000), ('id', 'in', employees.ids)])
        with self.assertRaises(AccessError, msg="Internal user should not be able to access to hr.employee model"):
            HrEmployeePublic_with_internal_user.search([('employee_id.version_id.wage', '=', 2000), ('id', 'in', employees.ids)])
        self.assertEqual(
            HrEmployeePublic_with_internal_user.search([('name', '=', 'Employee2'), ('id', 'in', employees.ids)]),
            self.env['hr.employee.public'].browse(employee2.id),
        )
        self.assertEqual(
            HrEmployeePublic_with_internal_user.search([('member_of_department', '=', True), ('id', 'in', employees.ids)]),
            self.env['hr.employee.public'].browse(employee1.id),
        )

        HrEmployee_with_office_user = self.env['hr.employee'].with_user(self.res_users_hr_officer)
        self.employee.user_id = self.res_users_hr_officer
        with self.assertRaises(AccessError, msg="HR Officer should not be able to access to 'payroll fields'"):
            HrEmployee_with_office_user.search([('wage', '=', 2000), ('id', 'in', employees.ids)])
        with self.assertRaises(AccessError, msg="HR Officer should not be able to access to 'payroll fields'"):
            HrEmployee_with_office_user.search([('version_id.wage', '=', 2000), ('id', 'in', employees.ids)])
        self.assertEqual(HrEmployee_with_office_user.search([('name', '=', 'Employee1'), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_office_user.search([('hr_responsible_id', '=', self.res_users_hr_manager.id), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_office_user.search([('version_id.hr_responsible_id', '=', self.res_users_hr_manager.id), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_office_user.search([('member_of_department', '=', True), ('id', 'in', employees.ids)]), employee1)

        if payroll_group := self.env.ref('hr_payroll.group_hr_payroll_user', raise_if_not_found=False):
            self.res_users_hr_manager.group_ids += payroll_group
        HrEmployee_with_manager_user = self.env['hr.employee'].with_user(self.res_users_hr_manager)
        self.employee.user_id = self.res_users_hr_manager
        self.assertEqual(HrEmployee_with_manager_user.search([('wage', '=', 2000), ('id', 'in', employees.ids)]), employee2)
        self.assertEqual(HrEmployee_with_manager_user.search([('version_id.wage', '=', 2000), ('id', 'in', employees.ids)]), employee2)
        self.assertEqual(HrEmployee_with_manager_user.search([('hr_responsible_id', '=', self.res_users_hr_manager.id), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_manager_user.search([('version_id.hr_responsible_id', '=', self.res_users_hr_manager.id), ('id', 'in', employees.ids)]), employee1)
        self.assertEqual(HrEmployee_with_manager_user.search([('member_of_department', '=', True), ('id', 'in', employees.ids)]), employee1)

    def test_archive_or_unassign_all_versions(self):
        employee, another_employee = self.env['hr.employee'].create([
            {
                'name': 'John Doe',
                'date_version': '2020-01-01',
            },
            {
                'name': 'Jane Doe',
            },
        ])
        employee.create_version({
            'date_version': '2021-01-01',
        })
        # make sure there are at least 2 versions
        self.assertEqual(len(employee.version_ids), 2)
        # attempt to archive all versions
        with self.assertRaises(ValidationError):
            employee.version_ids.action_archive()
        # attempt to reassign all versions
        with self.assertRaises(ValidationError):
            employee.version_ids.write({"employee_id": another_employee.id})


    def test_create_employee_with_contract_template(self):
        """The values of a contract template given at the employee creation are applied
        to its first version, explicit values having priority."""
        job = self.env['hr.job'].create({'name': 'Template Job'})
        template = self.env['hr.version'].create({
            'name': 'Template',
            'job_id': job.id,
            'wage': 2500,
        })
        employee, employee_explicit_wage = self.env['hr.employee'].create([{
            'name': 'John Doe',
            'contract_template_id': template.id,
        }, {
            'name': 'Jane Doe',
            'contract_template_id': template.id,
            'wage': 3000,
        }])
        self.assertEqual(employee.job_id, job)
        self.assertEqual(employee.version_id.wage, 2500)
        self.assertEqual(employee_explicit_wage.job_id, job)
        self.assertEqual(employee_explicit_wage.version_id.wage, 3000)


    def test_version_date_start_end_search(self):
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2026-01-01',
        })
        employee.write({'contract_date_start': '2026-01-01', 'contract_date_end': '2026-12-31'})
        v1 = employee.version_id
        v2 = employee.create_version({
            'date_version': '2026-06-01',
        })
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_start', '>', '2026-02-01')])
        self.assertEqual(versions, v2)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_start', '<', '2026-02-01')])
        self.assertEqual(versions, v1)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '<', '2026-06-01')])
        self.assertEqual(versions, v1)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '>', '2026-06-01')])
        self.assertEqual(versions, v2)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '=', '2026-05-31')])
        self.assertEqual(versions, v1)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '=', False)])
        self.assertFalse(versions)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '!=', False)])
        self.assertEqual(versions, v1 | v2)
        employee.contract_date_end = False
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', '=', False)])
        self.assertEqual(versions, v2)
        versions = self.env['hr.version'].search([('employee_id', '=', employee.id), ('date_end', 'in', [False, '2026-05-31'])])
        self.assertEqual(versions, v1 | v2)
        # Contract templates are not chained together
        template_1, template_2 = self.env['hr.version'].create([
            {'name': 'Template 1', 'date_version': '2026-01-01'},
            {'name': 'Template 2', 'date_version': '2026-02-01'},
        ])
        versions = self.env['hr.version'].search([('id', 'in', (template_1 | template_2).ids), ('date_end', '=', False)])
        self.assertEqual(versions, template_1 | template_2)

    def test_multi_version_changes_hr_officer(self):
        # HR officer who edits the old version must get the summary of the changes to apply to the next versions (without access error)
        job_developer, job_manager = self.env['hr.job'].create([{'name': 'Developer'}, {'name': 'Manager'}])
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'job_id': job_developer.id,
            'private_city': 'Old City',
        })

        changes = employee.with_user(self.res_users_hr_officer).get_multi_version_changes({
            'job_id': job_manager.id,
            'private_city': 'New City',
        })
        self.assertEqual(changes, {
            'job_id': ('Developer', 'Manager'),
            'private_city': ('Old City', 'New City'),
        })


    def test_version_child_ids(self):
        """Every version of a manager shows the employees whose current version has this manager."""
        manager, other_manager = self.env['hr.employee'].create([{'name': 'Manager'}, {'name': 'Other Manager'}])
        manager.date_version = '2020-01-01'
        old_manager_version = manager.version_id
        new_manager_version = old_manager_version.copy({'employee_id': manager.id, 'date_version': '2021-01-01'})
        employee = self.env['hr.employee'].create({'name': 'Employee', 'parent_id': manager.id, 'date_version': '2020-01-01'})

        self.assertEqual(old_manager_version.child_ids, employee)
        self.assertEqual(new_manager_version.child_ids, employee)
        self.assertEqual(manager.with_context(version_id=old_manager_version.id).child_ids, employee)
        self.assertFalse(other_manager.version_id.child_ids)

        # only the current version of the subordinate counts
        employee.version_id.copy({'employee_id': employee.id, 'date_version': '2021-01-01', 'parent_id': other_manager.id})
        self.assertFalse(new_manager_version.child_ids)
        self.assertEqual(other_manager.version_id.child_ids, employee)

        # only active subordinates, as on the employee
        employee.action_archive()
        self.assertFalse(other_manager.version_id.child_ids)
        employee.action_unarchive()
        self.assertEqual(other_manager.version_id.child_ids, employee)

        # new records (onchange, form) get a value too
        self.assertEqual(self.env['hr.version'].new({'employee_id': other_manager.id}).child_ids._origin, employee)
        new_employee = self.env['hr.employee'].new({'name': 'New Employee'})
        self.assertFalse(new_employee.child_ids)
        self.assertFalse(new_employee.version_id.child_ids)
        self.assertEqual(self.env['hr.employee'].new(origin=other_manager).version_id.child_ids._origin, employee)

    def test_search_child_ids(self):
        manager, employee, no_manager = self.env['hr.employee'].create([
            {'name': 'Manager'}, {'name': 'Employee'}, {'name': 'No Manager'},
        ])
        employee.parent_id = manager
        all_employees = manager | employee | no_manager
        Version = self.env['hr.version']

        self.assertEqual(self.env['hr.employee'].search([('child_ids', 'in', employee.ids)]), manager)
        self.assertEqual(Version.search([('child_ids', 'in', employee.ids)]), manager.version_ids)
        any_domain = [('child_ids', 'any', [('name', '=', 'Employee')])]
        self.assertEqual(self.env['hr.employee'].search(any_domain), manager)
        self.assertEqual(Version.search(any_domain), manager.version_ids)
        no_child_domain = [('child_ids', '=', False), ('id', 'in', all_employees.ids)]
        self.assertEqual(self.env['hr.employee'].search(no_child_domain), employee | no_manager)
        self.assertEqual(
            Version.search([('child_ids', '=', False), ('employee_id', 'in', all_employees.ids)]),
            (employee | no_manager).version_ids,
        )
        self.assertEqual(
            Version.search([('child_ids', 'not in', employee.ids), ('employee_id', 'in', all_employees.ids)]),
            (employee | no_manager).version_ids,
        )

        # an archived subordinate is not a direct subordinate anymore
        employee.action_archive()
        self.assertFalse(Version.search([('child_ids', 'in', employee.ids)]))
        self.assertEqual(
            Version.search([('child_ids', '=', False), ('employee_id', 'in', all_employees.ids)]),
            Version.search([('employee_id', 'in', all_employees.ids)]),
        )


    def test_department_manager_updates_current_and_future_versions(self):
        manager, new_manager, other_manager = self.env['hr.employee'].create([
            {'name': 'Manager'}, {'name': 'New Manager'}, {'name': 'Other Manager'},
        ])
        department = self.env['hr.department'].create({'name': 'Dept', 'manager_id': manager.id})
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'department_id': department.id, 'parent_id': manager.id, 'date_version': '2020-01-01',
        })
        past_version = employee.version_id
        current_version = past_version.copy({'employee_id': employee.id, 'date_version': '2021-01-01'})
        future_version = current_version.copy({'employee_id': employee.id, 'date_version': '2099-01-01'})
        other_future_version = current_version.copy({
            'employee_id': employee.id, 'date_version': '2100-01-01', 'parent_id': other_manager.id,
        })
        self.assertEqual(employee.current_version_id, current_version)
        department.manager_id = new_manager
        self.assertEqual(employee.parent_id, new_manager)
        self.assertEqual(current_version.parent_id, new_manager, "The current version is updated")
        self.assertEqual(future_version.parent_id, new_manager, "The future versions with the previous manager follow")
        self.assertEqual(other_future_version.parent_id, other_manager, "A future version with another manager is kept")
        self.assertEqual(past_version.parent_id, manager, "The past versions keep the history")

    def _setup_channel(self):
        self.channel = self.env['discuss.channel'].create({'name': 'Test'})
        self.emp0 = self.env['hr.employee'].create({
            'user_id': self.res_users_hr_officer.id,
        })
        self.department = self.env['hr.department'].create({
            'name': 'Test Department',
        })

    def test_auto_subscribe_when_updating_employee_department(self):
        self._setup_channel()
        self.channel.write({
            'subscription_department_ids': [(4, self.department.id)],
        })
        self.assertEqual(self.channel.channel_partner_ids, self.env['res.partner'])
        self.department.invalidate_recordset(['member_ids'])

        self.emp0.write({'department_id': self.department.id})

        self.assertEqual(self.channel.channel_partner_ids, self.emp0.user_id.partner_id)
        self.channel.write({'name': 'Test Renamed'})

    def test_access_preferences_view(self):
        """ A simple user should be able to read all fields in the preferences form """
        james = new_test_user(self.env, login='hel', groups='base.group_user', name='Simple employee', email='ric@example.com')
        james = james.with_user(james)
        james_bank_account = self.env['res.partner.bank'].create({'account_number': 'BE71096123456769', 'partner_id': james.partner_id.id})
        self.env['hr.employee'].create({
            'name': 'James',
            'user_id': james.id,
            'bank_account_ids': [Command.link(james_bank_account.id)]
        })
        view = self.env.ref('hr.res_users_view_form_preferences')
        view_infos = james.get_view(view.id)
        fields = [el.get('name') for el in etree.fromstring(view_infos['arch']).xpath('//field[not(ancestor::field)]')]
        james.read(fields)

    def test_employee_fields_groups(self):
        # Note: If this tests is crashing, this is probably because the linked field on the error
        # message is defined on hr.employee only (and not on hr.employee.public) and has no group
        # defined on it (at least hr.group_hr_user).
        internal_user = new_test_user(self.env, login='mireille', groups='base.group_user', name='Mireille', email='mireille@example.com')
        self.env['hr.employee'].with_user(internal_user).search([]).read([])

    def test_open_preferences_with_group_without_external_id(self):
        """Test opening preferences when the user belongs to a group without an external ID."""
        self.env['hr.employee'].create({
            'name': 'John',
            'user_id': self.env.user.id,
        })
        group = self.env['res.groups'].create({
            'name': "Test Group",
        })
        self.env.user.group_ids = [Command.link(group.id)]
        action = self.env.user.action_get()
        self.assertEqual(action['type'], 'ir.actions.act_window')
        self.assertEqual(action['display_name'], 'Change my Preferences')

    def _setup_org_chart(self):
        self.employee_georges, self.employee_paul, self.employee_pierre = self.env['hr.employee'].with_user(self.res_users_hr_officer).create([
            {'name': 'Georges'},
            {'name': 'Paul'},
            {'name': 'Pierre'},
        ])
        self.department_a, self.department_b = self.env['hr.department'].create([
            {
                'name': 'DEP A',
                'manager_id': self.employee_georges.id,
            },
            {
                'name': 'DEP B',
                'manager_id': self.employee_paul.id,
            },
        ])

    def test_indirect_subordinates(self):
        self._setup_org_chart()
        self.res_users_hr_officer.employee_ids = self.employee_georges
        self.employee_paul.parent_id = self.employee_georges
        self.employee_pierre.parent_id = self.employee_paul

        self.authenticate('admin', 'admin')
        redirect_model = self.make_jsonrpc_request('/hr/get_redirect_model', {})
        self.assertEqual(redirect_model, 'hr.employee')

        org_chart = self.make_jsonrpc_request('/hr/get_org_chart', {
            'employee_id': self.employee_georges.id,
            'new_parent_id': False,
            'new_job_id': False,
            'context': {'max_level': None},
        })
        self.assertEqual(org_chart['self']['id'], self.employee_georges.id)
        self.assertEqual(org_chart['self']['direct_sub_count'], 1)
        self.assertEqual(org_chart['self']['indirect_sub_count'], 2)
        self.assertEqual([c['id'] for c in org_chart['children']], [self.employee_paul.id])

        indirect_ids = self.make_jsonrpc_request('/hr/get_subordinates', {
            'employee_id': self.employee_georges.id,
            'subordinates_type': 'indirect',
            'context': {},
        })
        self.assertEqual(indirect_ids, [self.employee_pierre.id])

        direct_ids = self.make_jsonrpc_request('/hr/get_subordinates', {
            'employee_id': self.employee_georges.id,
            'subordinates_type': 'direct',
            'context': {'allowed_company_ids': [self.env.company.id]},
        })
        self.assertEqual(direct_ids, [self.employee_paul.id])

        # Exercise ir.ui.menu._load_menus_blacklist for both HR user and non-HR department manager
        self.env['ir.ui.menu'].with_user(self.res_users_hr_officer)._load_menus_blacklist()
        dept_mgr_user = self.env['res.users'].create({
            'name': 'Dept Manager Non HR',
            'login': 'dept_mgr_non_hr',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        self.employee_paul.user_id = dept_mgr_user
        self.env['ir.ui.menu'].with_user(dept_mgr_user)._load_menus_blacklist()

        total_ids = self.make_jsonrpc_request('/hr/get_subordinates', {
            'employee_id': self.employee_georges.id,
            'subordinates_type': 'total',
            'context': {},
        })
        self.assertEqual(set(total_ids), {self.employee_paul.id, self.employee_pierre.id})

        default_action = self.employee_georges.get_record_default_action()
        self.assertEqual(default_action['res_model'], 'hr.employee')

        indirect_subordinates = len(self.employee_georges.subordinate_ids - self.employee_georges.child_ids)
        self.assertEqual(indirect_subordinates, 1,
            "Georges should have 1 indirect subordinates: Pierre."
        )

    def test_is_subordinate(self):
        self._setup_org_chart()
        self.res_users_hr_officer.employee_ids = self.employee_georges
        self.employee_paul.parent_id = self.employee_georges
        employees = self.employee_paul + self.employee_pierre
        self.assertTrue(
            self.employee_paul.is_subordinate,
            'Paul should be a subordinate of the current user since the current is his manager.')
        self.assertFalse(
            self.employee_pierre.is_subordinate,
            'Pierre should not be a subordinate of the current user since Pierre has no manager.')

        def _filtered_is_subordinate(flag):
            dom = employees._search_is_subordinate('in', [True])
            if not flag:
                dom = ['!', *dom]
            return employees.filtered_domain(dom)

        self.assertEqual(_filtered_is_subordinate(True), self.employee_paul)
        self.assertEqual(_filtered_is_subordinate(False), self.employee_pierre)

        self.employee_pierre.parent_id = self.employee_paul
        self.assertTrue(
            self.employee_paul.is_subordinate,
            'Paul should be a subordinate of the current user since the current is his manager.')
        self.assertTrue(
            self.employee_pierre.is_subordinate,
            "Pierre should now be a subordinate of the current user since Paul is his manager and the current user is the Paul's manager.")

        self.assertEqual(_filtered_is_subordinate(True), employees)
        self.assertFalse(_filtered_is_subordinate(False))

        self.employee_paul.parent_id = False
        employees._compute_is_subordinate()

        self.assertFalse(
            self.employee_paul.is_subordinate,
            'Paul should no longer be a subordinate of the current user since Paul has no manager.')
        self.assertFalse(
            self.employee_pierre.is_subordinate,
            "Pierre should not be a subordinate of the current user since Paul is his manager and the current user is not the Paul's manager.")

        self.assertFalse(_filtered_is_subordinate(True))
        self.assertEqual(_filtered_is_subordinate(False), employees)

    def test_cycles_hierarchy_read(self):
        self._setup_org_chart()
        HrEmployee = self.env['hr.employee']
        employees = self.employee_georges + self.employee_paul + self.employee_pierre
        domain = [('company_id', 'in', self.env.companies.ids)]

        # no cycle is created yet
        result = HrEmployee.cycles_in_hierarchy_read(domain)
        for emp in employees:
            self.assertNotIn(emp.id, result)

        # a cycle is created between Georges and Paul, Pierre is not in a cycle
        self.employee_georges.parent_id = self.employee_paul
        self.employee_paul.parent_id = self.employee_georges
        result = HrEmployee.cycles_in_hierarchy_read(domain)
        self.assertNotIn(self.employee_pierre.id, result)
        self.assertIn(self.employee_georges.id, result)
        self.assertIn(self.employee_paul.id, result)

        # Pierre is in an indirect cycle with Georges and Paul who are already in a cycle
        self.employee_pierre.parent_id = self.employee_georges
        result = HrEmployee.cycles_in_hierarchy_read(domain)
        for emp in employees:
            self.assertIn(emp.id, result)

        # one cycle is created between Pierre and himself, Georges and Paul are in cycle too
        self.employee_pierre.parent_id = self.employee_pierre
        result = HrEmployee.cycles_in_hierarchy_read(domain)
        for emp in employees:
            self.assertIn(emp.id, result)

        # one direct cycle is created between all three employees
        self.employee_georges.parent_id = self.employee_pierre
        self.employee_pierre.parent_id = self.employee_paul
        result = HrEmployee.cycles_in_hierarchy_read(domain)
        for emp in employees:
            self.assertIn(emp.id, result)

    def test_multi_edit_contract_sync_different_contract(self):
        """
        Test the multi-edit contract sync feature when the targeted versions have different contracts.
        """
        employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'contract_date_end': '2020-5-31',
        })
        versions = employee.version_id
        versions |= employee.create_version({'date_version': '2020-04-01'})
        versions |= employee.create_version({
            'date_version': '2020-08-01',
            'contract_date_start': '2020-08-01',
        })

        with self.assertRaises(ValidationError):
            versions[:2].contract_date_end = "2020-9-30"
