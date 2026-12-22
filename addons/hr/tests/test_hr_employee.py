# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import date, datetime
from dateutil.relativedelta import relativedelta
from psycopg2.errors import UniqueViolation
from freezegun import freeze_time
from unittest.mock import patch

from odoo import fields, Command
from odoo.addons.phone_validation.tools import phone_validation
from odoo.fields import Domain
from odoo.tests import Form, users, new_test_user, HttpCase, tagged, TransactionCase
from odoo.addons.hr.tests.common import TestHrCommon
from odoo.tools import mute_logger
from odoo.exceptions import AccessError, RedirectWarning, UserError, ValidationError
from psycopg2.errors import NotNullViolation

# 1x1 px pictures, to tell an employee's own photo from its user's avatar.
IMG_1 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC'
IMG_2 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYPgPAAEDAQAIicLsAAAAAElFTkSuQmCC'


@tagged('at_install', '-post_install')  # LEGACY at_install, fails post install
class TestHrEmployee(TestHrCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_without_image = cls.env['res.users'].create({
            'name': 'Marc Demo',
            'email': 'mark.brown23@example.com',
            'image_1920': False,
            'login': 'demo_1',
            'password': 'demo_123'
        })
        cls.employee_without_image = cls.env['hr.employee'].create({
            'user_id': cls.user_without_image.id,
            'image_1920': False
        })

    def test_employee_must_have_active_version(self):
        """An employee cannot lose its last version, by removal, unlink, reassignment or archiving."""
        employee = self.env['hr.employee'].create({
            'name': 'Batman'
        })
        self.assertEqual(len(employee.version_ids), 1)
        employee_version = employee.version_id
        with self.assertRaises(ValidationError, msg="An employee should always have a version"):
            employee.write({'version_ids': False})
        with self.assertRaises(ValidationError, msg="An employee should always have a version"):
            employee_version.unlink()
        with self.assertRaises(ValidationError, msg="An employee should always have a version"):
            employee_version.write({
                'employee_id': self.employee_without_image.id
            })
        with self.assertRaises(ValidationError, msg="An employee should always have an active version"):
            employee_version.write({'active': False})

    def test_employee_smart_button_multi_company(self):
        """The partner employee count and smart button view follow the allowed companies."""
        partner = self.env['res.partner'].create({'name': 'Partner Test'})
        company_A = self.add_company('base.test_company_template', {'name': 'company_A'})
        company_B = self.add_company('base.test_company_template2', {'name': 'company_B'})
        self.env['hr.employee'].create({
            'name': 'employee_A',
            'work_contact_id': partner.id,
            'company_id': company_A.id,
        })
        self.env['hr.employee'].create({
            'name': 'employee_B',
            'work_contact_id': partner.id,
            'company_id': company_B.id
        })

        partner.with_context(allowed_company_ids=[company_A.id])._compute_employees_count()
        self.assertEqual(partner.employees_count, 1)
        partner.with_context(allowed_company_ids=[company_B.id])._compute_employees_count()
        self.assertEqual(partner.employees_count, 1)
        single_company_action = partner.with_context(allowed_company_ids=[company_B.id]).action_open_employees()
        self.assertEqual(single_company_action.get('view_mode'), 'form')
        partner.with_context(allowed_company_ids=[company_A.id, company_B.id])._compute_employees_count()
        self.assertEqual(partner.employees_count, 2)
        multi_company_action = partner.with_context(allowed_company_ids=[company_A.id, company_B.id]).action_open_employees()
        self.assertEqual(multi_company_action.get('view_mode'), 'kanban')

    def test_employee_smart_button_without_hr_access(self):
        """ A user without HR access sees the Employee smart button of a contact, which opens the public profile of
            the employee, even when reading the employees (the HR officers still get the employee form). """
        partner = self.env['res.partner'].create({'name': 'Partner Test'})
        employee = self.env['hr.employee'].create({'name': 'Employee Test', 'work_contact_id': partner.id})
        user = new_test_user(self.env, login='plain_user', groups='base.group_user')
        arch = self.env['res.partner'].with_user(user).get_view(self.env.ref('base.view_partner_form').id)['arch']
        self.assertIn('action_open_employees', arch)

        partner = partner.with_user(user)
        self.assertEqual(partner.employees_count, 1)
        action = partner.action_open_employees()
        self.assertEqual((action['res_model'], action['res_id']), ('hr.employee.public', employee.id))
        action = partner.with_user(self.res_users_hr_officer).action_open_employees()
        self.assertEqual((action['res_model'], action['res_id']), ('hr.employee', employee.id))
        # reading the employees without HR access (settings administrator): the public profile too
        settings_admin = new_test_user(self.env, login='hr_smart_button_admin', groups='base.group_user,base.group_system')
        action = partner.with_user(settings_admin).action_open_employees()
        self.assertEqual((action['res_model'], action['res_id']), ('hr.employee.public', employee.id))

        employees = employee | self.env['hr.employee'].create({'name': 'Employee Test 2', 'work_contact_id': partner.id})
        action = partner.action_open_employees()
        self.assertEqual((action['res_model'], action['view_mode']), ('hr.employee.public', 'kanban'))
        self.assertEqual(self.env['hr.employee.public'].with_user(user).search(action['domain']).ids, employees.ids)

    def test_employee_linked_partner(self):
        """The work contact of an employee linked to a user is the user's partner."""
        user_partner = self.user_without_image.partner_id
        work_contact = self.employee_without_image.work_contact_id
        self.assertEqual(user_partner, work_contact)

    def test_employee_resource(self):
        """A new employee takes its timezone from the context rather than from the company."""
        _tz = 'Pacific/Apia'
        self.res_users_hr_officer.company_id.tz = _tz
        Employee = self.env['hr.employee'].with_user(self.res_users_hr_officer).with_context({'tz': 'Europe/Brussels'})
        employee_form = Form(Employee)
        employee_form.name = 'Raoul Grosbedon'
        employee_form.work_email = 'raoul@example.com'
        employee = employee_form.save()
        self.assertEqual(employee.tz, 'Europe/Brussels')

    def test_compute_user_company_employee(self):
        """A user's employee_id is computed the same in batch, as that user and in sudo."""
        test_user = new_test_user(self.env, login='test_user', groups='base.group_user', name='testuser', email='test@user.com')
        test_user.action_create_employee()
        employee = test_user.employee_id
        multiple_users = self.user_without_image + test_user

        multiple_users.invalidate_recordset(['employee_id'])

        multiple_users.with_user(test_user).employee_id  # trigger the compute in batch and in non-sudo

        self.assertEqual(test_user.with_user(test_user).employee_id, employee)
        self.assertEqual(test_user.with_user(test_user).sudo().employee_id, employee)

    def test_employee_timezone(self):
        """The timezone stays synced both ways between an employee and its user and cannot be emptied."""
        self.res_users_hr_officer.tz = "Africa/Cairo"
        Employee = self.env['hr.employee'].with_user(self.res_users_hr_officer)
        employee_form = Form(Employee)
        employee_form.user_id = self.res_users_hr_officer
        employee_form.name = 'Youssef Ahmed'
        employee_form.work_email = 'yoahm@example.com'
        employee = employee_form.save()

        # validate timezone sync between employee & user
        self.assertEqual(employee.tz, self.res_users_hr_officer.tz)

        # validate that we can change timezone on user
        self.res_users_hr_officer.tz = "Europe/Brussels"
        self.assertEqual(self.res_users_hr_officer.tz, employee.tz)

        # validate that we can change timezone on employee
        employee.tz = "Europe/London"
        self.assertEqual(self.res_users_hr_officer.tz, employee.tz)

        # Check False value on employee
        with mute_logger('odoo.sql_db'), self.assertRaises(NotNullViolation):
            employee.tz = False

        # Check False value on user
        with mute_logger('odoo.sql_db'), self.assertRaises(NotNullViolation):
            self.res_users_hr_officer.tz = False

    def test_version_timezone(self):
        """ The timezone written on a version is propagated to the user only for the current version """
        user = new_test_user(self.env, login='tz_user', tz='Africa/Cairo')
        employee = self.env['hr.employee'].create({'name': 'Tz Employee', 'user_id': user.id})
        current_version = employee.version_id
        future_version = employee.create_version({'date_version': fields.Date.today() + relativedelta(months=1)})

        future_version.tz = 'Europe/London'
        self.assertEqual(user.tz, 'Africa/Cairo', "A future version doesn't change the timezone of the user")

        current_version.tz = 'Europe/Brussels'
        self.assertEqual(user.tz, 'Europe/Brussels', "The current version changes the timezone of the user")
        self.assertEqual(future_version.tz, 'Europe/London')

        # The default timezone of the version of a new employee isn't propagated to its user
        user_without_tz = new_test_user(self.env, login='no_tz_user', tz=False)
        employee = self.env['hr.employee'].with_user(self.res_users_hr_officer).create({
            'name': 'No Tz Employee',
            'user_id': user_without_tz.id,
        })
        self.assertTrue(employee.tz)
        self.assertFalse(user_without_tz.tz, "Creating the employee doesn't change the timezone of the user")

    def test_version_timezone_current_version_change(self):
        """ The timezone of the user follows the one of the version becoming the current one """
        user = new_test_user(self.env, login='tz_user', tz='Africa/Cairo')
        with freeze_time('2023-10-06'):
            employee = self.env['hr.employee'].create({'name': 'Tz Employee', 'user_id': user.id})
            future_version = employee.create_version({'date_version': '2023-10-07'})
            future_version.tz = 'Europe/London'
            self.assertEqual(user.tz, 'Africa/Cairo')

        with freeze_time('2023-10-07'):
            self.env['hr.employee']._cron_update_current_version_id()
        self.assertEqual(employee.current_version_id, future_version)
        self.assertEqual(user.tz, 'Europe/London', "The user takes the timezone of the new current version")

    def test_employee_timezone_change_with_linked_user(self):
        """ An officer changing the timezone of another user's employee updates the user, without
        needing write access on users. A user who can't edit the employee still can't change it. """
        self.user_without_image.tz = 'Africa/Cairo'
        self.employee_without_image.with_user(self.res_users_hr_officer).tz = 'Europe/London'
        self.assertEqual(self.user_without_image.tz, 'Europe/London')

        internal_user = new_test_user(self.env, login='tz_internal', groups='base.group_user')
        with self.assertRaises(AccessError):
            self.employee_without_image.with_user(internal_user).tz = 'Asia/Tokyo'
        self.assertEqual(self.user_without_image.tz, 'Europe/London')

    def test_employee_from_user(self):
        """Linking a user on a new employee copies the user's email and timezone."""
        _tz = 'Pacific/Apia'
        _tz2 = 'America/Tijuana'
        self.res_users_hr_officer.company_id.tz = _tz
        self.res_users_hr_officer.tz = _tz2
        Employee = self.env['hr.employee'].with_user(self.res_users_hr_officer)
        employee_form = Form(Employee)
        employee_form.name = 'Raoul Grosbedon'
        employee_form.work_email = 'raoul@example.com'
        employee_form.user_id = self.res_users_hr_officer
        employee = employee_form.save()
        self.assertEqual(employee.name, 'Raoul Grosbedon')
        self.assertEqual(employee.work_email, self.res_users_hr_officer.email)
        self.assertEqual(employee.tz, self.res_users_hr_officer.tz)

    def test_employee_computed_from_user(self):
        """Setting the user on the employee form fills the employee name and work email from it."""
        self.res_users_hr_officer.name = 'Raoul Grosbedon'
        self.res_users_hr_officer.email = 'raoul@example.com'
        Employee = self.env['hr.employee']
        employee_form = Form(Employee)
        employee_form.user_id = self.res_users_hr_officer
        self.assertEqual(employee_form.name, 'Raoul Grosbedon')
        self.assertEqual(employee_form.work_email, 'raoul@example.com')
        employee = employee_form.save()
        self.assertEqual(employee.name, 'Raoul Grosbedon')
        self.assertEqual(employee.work_email, 'raoul@example.com')

    def test_employee_from_manager_tz_no_reset(self):
        """Linking a user without timezone keeps the timezone set on the employee form."""
        _tz = 'Pacific/Apia'
        self.res_users_hr_manager.tz = False
        Employee = self.env['hr.employee'].with_user(self.res_users_hr_manager)
        employee_form = Form(Employee)
        employee_form.name = 'Raoul Grosbedon'
        employee_form.work_email = 'raoul@example.com'
        employee_form.tz = _tz
        employee_form.user_id = self.res_users_hr_manager
        employee = employee_form.save()
        self.assertEqual(employee.name, 'Raoul Grosbedon')
        self.assertEqual(employee.work_email, self.res_users_hr_manager.email)
        self.assertEqual(employee.tz, _tz)

    def test_employee_has_avatar_even_if_it_has_no_image(self):
        """An employee without image still gets avatars in every size."""
        self.assertTrue(self.employee_without_image.avatar_128)
        self.assertTrue(self.employee_without_image.avatar_256)
        self.assertTrue(self.employee_without_image.avatar_512)
        self.assertTrue(self.employee_without_image.avatar_1024)
        self.assertTrue(self.employee_without_image.avatar_1920)

    def test_employee_has_same_avatar_as_corresponding_user(self):
        """An employee without own image shows the avatar of its user."""
        self.assertEqual(self.employee_without_image.avatar_1920.content, self.user_without_image.avatar_1920.content)

    def test_employee_member_of_department(self):
        """member_of_department covers the user's department and its children, not parent or other ones."""
        dept, dept_sub, dept_sub_sub, dept_other, dept_parent = self.env['hr.department'].create([
            {
                'name': 'main',
            },
            {
                'name': 'sub',
            },
            {
                'name': 'sub-sub',
            },
            {
                'name': 'other',
            },
            {
                'name': 'parent',
            },
        ])
        dept_sub.parent_id = dept
        dept_sub_sub.parent_id = dept_sub
        dept.parent_id = dept_parent
        emp, emp_sub, emp_sub_sub, emp_other, emp_parent = self.env['hr.employee'].with_user(self.res_users_hr_officer).create([
            {
                'name': 'employee',
                'department_id': dept.id,
            },
            {
                'name': 'employee sub',
                'department_id': dept_sub.id,
            },
            {
                'name': 'employee sub sub',
                'department_id': dept_sub_sub.id,
            },
            {
                'name': 'employee other',
                'department_id': dept_other.id,
            },
            {
                'name': 'employee parent',
                'department_id': dept_parent.id,
            },
        ])
        self.res_users_hr_officer.employee_ids = emp
        self.assertTrue(emp.member_of_department)
        self.assertTrue(emp_sub.member_of_department)
        self.assertTrue(emp_sub_sub.member_of_department)
        self.assertFalse(emp_other.member_of_department)
        self.assertFalse(emp_parent.member_of_department)
        employees = emp + emp_sub + emp_sub_sub + emp_other + emp_parent
        self.assertEqual(
            employees.filtered_domain(employees.version_id._search_part_of_department('in', [True])),
            emp + emp_sub + emp_sub_sub)
        self.assertEqual(
            employees.filtered_domain(['!'] + employees.version_id._search_part_of_department('in', [True])),
            emp_other + emp_parent)

    def test_employee_create_from_user(self):
        """Users create an employee only with create_employee, and link the one given in create_employee_id."""
        employee = self.env['hr.employee'].create({
            'name': 'Test User 3 - employee'
        })
        user_1, user_2, user_3 = self.env['res.users'].create([
            {
                'name': 'Test User',
                'login': 'test_user',
                'email': 'test_user@odoo.com',
            },
            {
                'name': 'Test User 2',
                'login': 'test_user_2',
                'email': 'test_user_2@odoo.com',
                'create_employee': True,
            },
            {
                'name': 'Test User 3',
                'login': 'test_user_3',
                'email': 'test_user_3@odoo.com',
                'create_employee_id': employee.id,
            },
        ])
        # Test that creating an user does not create an employee by default
        self.assertFalse(user_1.employee_id)
        # Test that setting create_employee does create the associated employee
        self.assertTrue(user_2.employee_id)
        # Test that creating an user with a given employee associates the employee correctly
        self.assertEqual(user_3.employee_id, employee)

    def test_employee_create_from_signup(self):
        """A website signup does not create an employee for the new user."""
        # Test that an employee is not created when signin up on the website
        partner = self.env['res.partner'].create({
            'name': 'test partner'
        })
        self.env['res.users'].signup({
            'name': 'Test User',
            'login': 'test_user',
            'email': 'test_user@odoo.com',
            'password': 'test_user_password',
            'partner_id': partner.id,
        })
        self.assertFalse(self.env['res.users'].search([('login', '=', 'test_user')]).employee_id)

    def test_employee_update_work_contact_id(self):
        """
            Check that the `work_contact_id` information is no longer
            updated when an employee's `user_id` is added to another employee.
        """
        user = self.env.ref('base.test_user')
        user.email = 'test@example.com'
        employee_A, employee_B = self.env['hr.employee'].create([
            {
                'name': 'Employee A',
                'user_id': user.id,
                'work_email': 'employee_A@example.com',
            },
            {
                'name': 'Employee B',
                'user_id': False,
                'work_email': 'employee_B@example.com',
            }
        ])
        employee_A.user_id = False
        employee_B.user_id = user.id
        employee_B.work_email = 'new_email@example.com'
        self.assertEqual(employee_A.work_email, 'employee_A@example.com')
        self.assertEqual(employee_B.work_email, 'new_email@example.com')
        self.assertFalse(employee_A.work_contact_id)
        self.assertEqual(employee_B.work_contact_id, user.partner_id)

    def test_hr_manager_link_employee_to_user(self):
        """
            An HR manager can link an employee to an internal user even
            without the rights to write on users/partners.
        """
        hr_manager = new_test_user(self.env, login='hrm', groups='base.group_user,hr.group_hr_manager', name='HR Manager', email='hrm@example.com')
        user = self.env['res.users'].create({
            'name': 'Test User',
            'login': 'test_user',
            'email': 'test@example.com',
        })
        employee = self.env['hr.employee'].create({
            'name': 'Employee',
            'work_email': 'employee@example.com',
        })
        with Form(employee.with_user(hr_manager)) as employee_form:
            employee_form.user_id = user
        self.assertEqual(employee.work_contact_id, user.partner_id)
        self.assertEqual(employee.work_email, 'test@example.com')

    def test_availability_user_infos_employee(self):
        """ Ensure that all the user infos needed to display the avatar popover card
            are available on the model hr.employee.
        """
        user = self.env.ref('base.test_user')
        user.write({
            'email': 'test@odoo.perso',
            'phone': '+32488990011',
        })
        employee = self.env['hr.employee'].create([{
            'name': 'Test employee',
            'user_id': user.id,
        }])
        user_fields = ['email', 'phone']
        for field in user_fields:
            self.assertEqual(employee[field], user[field])

    def test_set_user_on_new_employee(self):
        """A user already linked to an employee of the company cannot be set on another employee."""
        test_company = self.add_company('base.test_company_template', {'name': 'Test User Company'})
        self.env['hr.employee'].create({
            'name': 'Hr Officer - employee',
            'user_id': self.res_users_hr_officer.id,
            'company_id': test_company.id,
        })

        self.res_users_hr_officer.write({'company_ids': test_company.ids, 'company_id': test_company.id})

        # Try to set the user with existing employee in the company, on a new employee form
        employee_form = Form(self.env['hr.employee'].with_user(self.res_users_hr_officer).with_company(company=test_company.id))
        employee_form.name = "Second employee"
        employee_form.work_location_id = self.work_location
        employee_form.user_id = self.res_users_hr_officer
        with mute_logger('odoo.sql_db'), self.assertRaises(UniqueViolation), self.assertRaises(ValidationError):
            employee_form.save()

        employee_2 = self.env['hr.employee'].create({
            'name': 'Hr 2 - employee',
            'company_id': test_company.id,
            'work_location_id': self.work_location.id,
        })

        # Try to set the user with existing employee in the company, on another existing employee
        employee_2_form = Form(employee_2.with_user(self.res_users_hr_officer).with_company(company=test_company.id))
        employee_2_form.user_id = self.res_users_hr_officer
        with mute_logger('odoo.sql_db'), self.assertRaises(UniqueViolation), self.assertRaises(ValidationError):
            employee_2_form.save()


    @users('admin')
    def test_change_user_on_employee(self):
        """Switching the employee user back and forth raises no company error on the bank accounts."""
        test_other_user = self.env['res.users'].create({
            'name': 'Test Other User',
            'login': 'test_other_user',
        })
        test_other_user.partner_id.company_id = self.env.company
        test_company = self.add_company('base.test_company_template', {'name': 'Test User Company'})
        self.env.user.write({'company_ids': test_company.ids, 'company_id': test_company.id})
        test_user = self.env['res.users'].create({
            'name': 'Test User',
            'login': 'test_user',
        })
        test_user.partner_id.company_id = test_company
        bank_account = self.env['res.partner.bank'].create({
            'account_number': '1234567',
            'partner_id' : test_user.partner_id.id,
        })
        test_employee = self.env['hr.employee'].create({
            'name': 'Test User - employee',
            'user_id': test_user.id,
            'company_id': test_company.id,
            'bank_account_ids': [Command.link(bank_account.id)],
            'work_location_id': self.work_location.id
        })
        # change user -> bank account change company
        with Form(test_employee) as employee_form:
            employee_form.user_id = test_other_user
        # change user back -> check that there is no company error
        with Form(test_employee) as employee_form:
            employee_form.user_id = test_user

    def test_change_user_on_employee_keep_partner(self):
        """
            Check that removing user from employee keeps the link in
            work_contact_id until the user is assigned to another employee.
        """
        user = self.env['res.users'].create({
            'name': 'Test User',
            'login': 'test_user',
        })
        employee = self.env['hr.employee'].create({
            'name': 'Test User - employee',
            'user_id': user.id,
        })
        # remove user
        employee.user_id = None
        self.assertEqual(employee.work_contact_id, user.partner_id)
        self.assertFalse(employee.user_id)
        # create new employee from user
        user._compute_company_employee()
        user.action_create_employee()
        self.assertTrue(len(user.employee_ids) == 1, "Test user should have exactly one employee associated with it")
        # previous employee shouldn't have a work_contact_id anymore, as the partner is reassigned
        self.assertFalse(employee.work_contact_id)
        # the new employee should be associated to both the user and its partner
        new_employee = user.employee_ids
        self.assertEqual(new_employee.work_contact_id, user.partner_id)
        self.assertEqual(new_employee.user_id, user)

    def test_change_work_email_after_removing_user(self):
        """ The partner of a user removed from the employee is kept, but changing the work email or phone of
            the employee doesn't change the ones of the user. """
        user = self.env['res.users'].create({
            'name': 'Test User',
            'login': 'test_user',
            'email': 'user@example.com',
        })
        employee = self.env['hr.employee'].create({
            'name': 'Test User - employee',
            'user_id': user.id,
        })
        employee.user_id = None
        employee.write({'work_email': 'employee@example.com', 'work_phone': '+32 470 00 00 00'})
        self.assertEqual(employee.work_contact_id, user.partner_id)
        self.assertEqual(employee.work_email, 'employee@example.com')
        self.assertEqual(user.email, 'user@example.com')
        self.assertFalse(user.partner_id.phone)

    def test_change_user_on_employee_multi_company(self):
        """
            Removing user from employee keeps the link in work_contact_id in the correct company until the user
            is assigned to another employee, and does not affect employees in other companies. When the unique
            constraint of one employee per user in one company is triggered, the work_contact_id for the
            existing employee is nor removed, and employees in other companies are not affected.
        """
        company_A = self.add_company('base.test_company_template', {'name': 'company_A'})
        company_B = self.add_company('base.test_company_template2', {'name': 'company_B'})
        user = self.env['res.users'].create({
            'name': 'Test User',
            'login': 'test_user',
        })
        partner = user.partner_id
        employee_A = self.env['hr.employee'].create({
            'name': 'employee_A',
            'user_id': user.id,
            'company_id': company_A.id,
        })
        employee_B = self.env['hr.employee'].create({
            'name': 'employee_B',
            'user_id': user.id,
            'company_id': company_B.id
        })
        # Creating an employee in one company does not remove the link with employee in the other company
        self.assertEqual(user.with_company(company_A).employee_id, employee_A)
        self.assertEqual(user.with_company(company_B).employee_id, employee_B)
        # Partner is linked to both employees
        partner.with_company(company_A).with_company(company_B)._compute_employees_count()
        self.assertEqual(partner.employees_count, 2)
        # Remove user from employee in one company does not affect link user-employee in the other company
        employee_A.user_id = None
        self.assertEqual(user.with_company(company_A).employee_id.ids, [])
        self.assertEqual(user.with_company(company_B).employee_id, employee_B)
        # Partner still linked to both employees
        partner.with_company(company_A).with_company(company_B)._compute_employees_count()
        self.assertEqual(partner.employees_count, 2)
        # Creating a new employee for a user in company A does not affect link user-employee in the other company
        new_employee_A = self.env['hr.employee'].create({
            'name': 'new_employee_A',
            'user_id': user.id,
            'company_id': company_A.id,
        })
        # User cannot be assigned to more than one employee in the same company. work_contact_id should not be removed.
        with mute_logger('odoo.sql_db'), self.assertRaises(UniqueViolation), self.assertRaises(ValidationError):
            self.env['hr.employee'].create({
                'name': 'new_employee_B',
                'user_id': user.id,
                'company_id': company_B.id,
            })
        self.assertEqual(user.with_company(company_A).employee_id, new_employee_A)
        self.assertEqual(user.with_company(company_B).employee_id, employee_B)
        self.assertEqual(partner.employee_ids, employee_B + new_employee_A)

    def test_avatar(self):
        """New employees and users get a generated image, and a linked employee takes the user's image."""
        # Check simple employee has a generated image (initials)
        employee_georgette = self.env['hr.employee'].create({'name': 'Georgette Pudubec'})
        self.assertTrue(employee_georgette.image_1920)
        self.assertTrue(employee_georgette.avatar_1920)

        self.assertTrue(employee_georgette.work_contact_id)
        self.assertTrue(employee_georgette.work_contact_id.image_1920)
        self.assertTrue(employee_georgette.work_contact_id.avatar_1920)

        # Check user has a generate image
        user_norbert = self.env['res.users'].create({'name': 'Norbert Comidofisse', 'login': 'Norbert6870'})
        self.assertTrue(user_norbert.image_1920)
        self.assertTrue(user_norbert.avatar_1920)

        # Check that linked employee got user image
        employee_norbert = self.env['hr.employee'].create({'name': 'Norbert Employee', 'user_id': user_norbert.id})
        self.assertEqual(employee_norbert.image_1920.content, user_norbert.image_1920.content)
        self.assertEqual(employee_norbert.avatar_1920.content, user_norbert.avatar_1920.content)

    def test_avatar_own_picture_kept_on_user_write(self):
        """An employee's own picture is kept when its user's avatar changes."""
        # check employee's picture stays when user's avatar changes
        user = self.env['res.users'].create({'name': 'Solal Meyer', 'login': 'solal5321'})
        employee = self.env['hr.employee'].create({
            'user_id': user.id,
            'image_1920': IMG_1,
        })
        own_picture = employee.image_1920.content
        self.assertNotEqual(own_picture, user.image_1920.content)

        user.write({
            'image_1920': IMG_2,
        })
        self.assertEqual(employee.image_1920.content, own_picture)

    def test_avatar_missing_picture_set_on_user_write(self):
        """An employee without picture follows its user's new avatar."""
        # check employee without picture still follows the user's avatar.
        # the employee took its user's generated avatar on creation
        self.employee_without_image.image_1920 = False

        self.user_without_image.write({'image_1920': IMG_2})
        self.assertEqual(self.employee_without_image.image_1920.content, self.user_without_image.image_1920.content)

    def test_badge_validation(self):
        """Badge IDs accept printable ASCII only, without spaces, newlines, accents or excess length."""
        # check employee's barcode should be printable ASCII characters except spaces
        employee = self.env['hr.employee'].create({
            'name': 'Badge Employee',
        })

        employee_form = Form(employee)
        employee_form.barcode = 'Test@badge_1'
        employee_form.save()

        self.assertEqual(employee_form.barcode, 'Test@badge_1')

        for invalid_barcode in ('Testàë@badge', 'Test badge', ' Testbadge', 'Testbadge ', 'Testbadge\n', 'A' * 19):
            with self.subTest(barcode=invalid_barcode), self.assertRaises(ValidationError):
                employee_form.barcode = invalid_barcode
                employee_form.save()

    def test_search_hr_employee_no_access(self):
        """A basic user can search employees on name and active without domain warnings."""
        new_user = new_test_user(self.env, 'employee')
        employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
        })
        domain = Domain([
            ('name', '=', 'Test Employee'),
            ('active', '=', True)
        ]).optimize(self.env['hr.employee'])
        with self.assertNoLogs('odoo.domains'):
            self.assertEqual(
                employee.ids,
                self.env['hr.employee'].with_user(new_user).search(domain).ids,
            )

    def test_is_flexible(self):
        """An undefined calendar makes the employee flexible, and fully flexible with zero hours."""
        employee = self.env['hr.employee'].create({
            'name': 'Employee',
            'tz': 'Asia/Tokyo',
        })
        self.assertTrue(employee.resource_calendar_id)
        self.assertFalse(employee._is_flexible())
        self.assertFalse(employee._is_fully_flexible())

        flexible_calendar = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 40,
            'hours_per_day': 8,
        })
        employee.resource_calendar_id = flexible_calendar
        self.assertTrue(employee._is_flexible())
        self.assertFalse(employee._is_fully_flexible())

        flexible_calendar.write({'hours_per_week': 0, 'hours_per_day': 0})
        self.assertTrue(employee._is_flexible())
        self.assertTrue(employee._is_fully_flexible())

    def test_resource_calendar_sync_with_employee_one(self):
        """The resource calendar follows the employee calendar, also when a new version becomes current."""
        calendar = self.env['resource.calendar'].create({
            'name': 'test calendar',
        })
        self.assertTrue(self.employee.resource_id)
        self.assertTrue(self.employee.resource_calendar_id)
        self.assertEqual(self.employee.resource_calendar_id, self.employee.resource_id.calendar_id)
        self.assertNotEqual(self.employee.resource_calendar_id, calendar)
        self.assertTrue(self.employee.resource_calendar_id, self.employee.resource_id.calendar_id)
        old_calendar = self.employee.resource_calendar_id
        old_version = self.employee.version_id
        today = fields.Date.context_today(self.employee)
        old_version.date_version = today - relativedelta(days=1)
        self.employee.resource_calendar_id = calendar
        self.assertEqual(self.employee.resource_id.calendar_id, calendar)
        version = self.employee.create_version({'resource_calendar_id': old_calendar.id, 'date_version': today})
        self.assertEqual(self.employee.current_version_id, version)
        self.assertNotEqual(self.employee.current_version_id, old_version)
        self.assertEqual(self.employee.resource_calendar_id, old_calendar)
        self.assertEqual(self.employee.resource_id.calendar_id, old_calendar)

    def test_flexible_working_hours(self):
        """
        Test to verify that get_unusual_days() return false for flexible work schedule
        """

        employeeA = self.env['hr.employee'].create({
            'name': 'Employee',
            'date_version': datetime(2025, 1, 1),
            'contract_date_start': datetime(2025, 1, 1),
        })

        # Testing employeA on regular working schedule
        days = employeeA._get_unusual_days(str(datetime(2025, 1, 1)), str(datetime(2025, 12, 31)))
        self.assertTrue(days)
        self.assertTrue(days['2025-01-04'])

        # Assigning flexible work hours to employeeA
        flexible_calendar = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'company_id': employeeA.company_id.id,
            'calendar_type': 'undefined',
            'hours_per_week': 40,
        })
        employeeA.current_version_id.write({
            'resource_calendar_id': flexible_calendar.id,
        })
        days = employeeA._get_unusual_days(str(datetime(2025, 1, 1)), str(datetime(2025, 12, 31)))
        self.assertTrue(days)
        self.assertFalse(days['2025-01-04'])

    def test_unusual_days_before_contract_start(self):
        """
        The days of a version before the start of its contract are unusual days.
        """
        employee = self.env['hr.employee'].create({
            'name': 'Employee',
            'date_version': datetime(2025, 1, 1),
        })
        employee.version_id.with_context(sync_contract_dates=True).contract_date_start = datetime(2025, 1, 15)
        days = employee._get_unusual_days(str(datetime(2025, 1, 1)), str(datetime(2025, 1, 31)))
        # Monday 06/01/2025 is before the contract start, Monday 20/01/2025 is in contract
        self.assertTrue(days['2025-01-06'])
        self.assertFalse(days['2025-01-20'])

    def test_user_creation_from_employee_with_invalid_email(self):
        """Creating a user from an invalid work email is refused and leaves the employee without user."""
        employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'work_email': 'test'
        })
        with self.assertRaises(ValidationError):
            employee.user_id = employee._get_or_create_light_user()
        self.assertFalse(employee.user_id)

    def test_resend_invitation_of_invited_user(self):
        # "Resend Invitation" of an invited user (state new) sends the invitation e-mail again, while "Reset
        # Password" of a confirmed user sends a reset password e-mail
        employee = self.env['hr.employee'].create({'name': 'Invited Employee', 'work_email': 'invited@example.com'})
        employee.action_send_invitation()
        self.assertEqual(employee.user_id.state, 'new')
        signup_types = []

        def _action_reset_password(users, signup_type='reset'):
            signup_types.append(signup_type)

        with patch.object(type(self.env['res.users']), '_action_reset_password', _action_reset_password):
            employee.action_send_invitation()
            employee.action_reset_password()
        self.assertEqual(signup_types, ['signup', 'reset'])

    def test_user_creation_from_employee_emails(self):
        """Light user creation reuses free users, refuses taken or missing emails and parses multi-addresses."""
        # A new employee creates a lite user with that login.
        new_emp = self.env['hr.employee'].create({
            'name': 'New Employee', 'work_email': 'newuser@example.com'})
        self.assertFalse(new_emp.user_id)
        new_emp.action_send_invitation()
        self.assertEqual(new_emp.user_id.login, 'newuser@example.com')
        self.assertFalse(new_emp.user_id.share)

        # An email matching an existing user that has no employee links to it
        # (by login or email address) rather than creating a duplicate.
        free_user = self.env['res.users'].create({
            'name': 'Free', 'login': 'free_login', 'email': 'free@example.com'})
        linked_emp = self.env['hr.employee'].create({
            'name': 'Linked', 'work_email': 'free@example.com'})
        self.assertFalse(linked_emp.user_id)
        linked_emp.user_id = linked_emp._get_or_create_light_user()
        self.assertEqual(linked_emp.user_id, free_user)

        # An email matching a user that already backs an employee does not reuse it:
        # it cannot create the employee.
        existing_user_emp = self.env['hr.employee'].create({
                'name': 'Other', 'work_email': 'free@example.com'})
        with self.assertRaises(UserError):
            existing_user_emp.user_id = existing_user_emp._get_or_create_light_user()

        # A multi/RFC-formatted email uses the first address as the login.
        multi_emp = self.env['hr.employee'].create({
            'name': 'Multi', 'work_email': '"N1" <n1@example.com>, "N2" <n2@example.com>'})
        multi_emp.user_id = multi_emp._get_or_create_light_user()
        self.assertEqual(multi_emp.user_id.login, 'n1@example.com')

        # No email at all still yields a user with a synthetic login (no crash).
        no_email_emp = self.env['hr.employee'].create({'name': 'No Email'})
        with self.assertRaises(ValidationError):
            no_email_emp.user_id = no_email_emp._get_or_create_light_user()

    def test_employee_form_links_user_of_work_email(self):
        """The work email links a free internal user on the form, never a portal or already employed one."""
        user = self.env['res.users'].create({'name': 'Free', 'login': 'free_login', 'email': 'free@example.com'})
        portal_user = self.env['res.users'].create({
            'name': 'Portal', 'login': 'portal@example.com', 'group_ids': [Command.set(self.env.ref('base.group_portal').ids)]})

        employee_form = Form(self.env['hr.employee'])
        employee_form.name = 'Portal'
        employee_form.work_email = portal_user.login
        self.assertFalse(employee_form.user_id)
        employee_form.work_email = 'Free <free@example.com>'
        self.assertEqual(employee_form.user_id, user)
        employee = employee_form.save()

        # the user already is an employee of the company
        employee_form = Form(self.env['hr.employee'])
        employee_form.name = 'Other'
        employee_form.work_email = 'free@example.com'
        self.assertFalse(employee_form.user_id)
        self.assertEqual(employee.user_id, user)

    def test_user_contact_phone_sync(self):
        """Work phone and email sync with the work contact only while it is used by a single employee."""
        partner = self.env['res.partner'].create({'name': 'Partner Test'})
        first_company = self.add_company('base.test_company_template', {'name': 'First Company'})
        first_employee = self.env['hr.employee'].create({
            'name': 'First Employee',
            'work_contact_id': partner.id,
            'company_id': first_company.id,
        })
        first_employee.write({'work_phone': '12345', 'work_email': 'first_employee@test.com'})
        self.assertEqual(first_employee.work_phone, partner.phone)
        self.assertEqual(first_employee.work_email, partner.email)
        partner.write({'phone': '67890', 'email': 'partner@test.com'})
        self.assertEqual(partner.phone, first_employee.work_phone)
        self.assertEqual(partner.email, first_employee.work_email)

        second_company = self.add_company('base.test_company_template2', {'name': 'Second Company'})
        second_employee = self.env['hr.employee'].create({
            'name': 'Second Employee',
            'work_contact_id': partner.id,
            'company_id': second_company.id,
        })
        second_employee.write({'work_phone': '112233', 'work_email': 'second_employee@test.com'})
        self.assertNotEqual(second_employee.work_phone, partner.phone)
        self.assertNotEqual(second_employee.work_phone, first_employee.work_phone)
        self.assertNotEqual(second_employee.work_email, partner.email)
        self.assertNotEqual(second_employee.work_email, first_employee.work_email)
        partner.write({'phone': '445566', 'email': 'partner_updated@test.com'})
        self.assertNotEqual(partner.phone, second_employee.work_phone)
        self.assertNotEqual(partner.phone, first_employee.work_phone)
        self.assertNotEqual(partner.email, second_employee.work_email)
        self.assertNotEqual(partner.email, first_employee.work_email)

    def test_work_phone_companion_fields_are_invalidated(self):
        """Changing the work phone recomputes its sanitized and formatted values."""
        country = self.env.ref('base.be')
        company = self.add_company('base.test_company_template', {
            'name': 'Belgian Company',
            'country_id': country.id,
        })
        employee = self.env['hr.employee'].create({
            'name': 'Phone Employee',
            'company_id': company.id,
        })

        first_phone = '0456998877'
        employee.work_phone = first_phone
        first_sanitized = phone_validation.phone_format(
            first_phone, country.code, country.phone_code, force_format='E164'
        )
        self.assertEqual(employee.work_phone_sanitized, first_sanitized)
        self.assertEqual(
            employee.work_phone_formatted,
            phone_validation.phone_format(
                first_sanitized, country.code, country.phone_code, force_format='INTERNATIONAL'
            ),
        )

        second_phone = '0456112233'
        employee.work_phone = second_phone
        second_sanitized = phone_validation.phone_format(
            second_phone, country.code, country.phone_code, force_format='E164'
        )
        self.assertEqual(employee.work_phone_sanitized, second_sanitized)
        self.assertEqual(
            employee.work_phone_formatted,
            phone_validation.phone_format(
                second_sanitized, country.code, country.phone_code, force_format='INTERNATIONAL'
            ),
        )

    def test_restricted_phone_companion_fields(self):
        """emergency_phone / private_phone expose sanitized + formatted
        companions and keep their raw value (formatting is display-only)."""
        country = self.env.ref('base.be')
        company = self.add_company('base.test_company_template', {
            'name': 'Belgian Company',
            'country_id': country.id,
        })
        employee = self.env['hr.employee'].create({
            'name': 'Phone Employee',
            'company_id': company.id,
        })

        for fname in ('emergency_phone', 'private_phone'):
            raw = '0456998877'
            employee[fname] = raw
            sanitized = phone_validation.phone_format(
                raw, country.code, country.phone_code, force_format='E164'
            )
            # raw value is preserved; only the companions hold the formatted forms
            self.assertEqual(employee[fname], raw)
            self.assertEqual(employee[f'{fname}_sanitized'], sanitized)
            self.assertEqual(
                employee[f'{fname}_formatted'],
                phone_validation.phone_format(
                    sanitized, country.code, country.phone_code, force_format='INTERNATIONAL'
                ),
            )

            # changing the number re-computes the companions
            new_raw = '0456112233'
            employee[fname] = new_raw
            new_sanitized = phone_validation.phone_format(
                new_raw, country.code, country.phone_code, force_format='E164'
            )
            self.assertEqual(employee[f'{fname}_sanitized'], new_sanitized)

    def test_restricted_phone_not_reformatted_in_form(self):
        """Editing emergency/private phone in a form must keep the raw value:
        the INTERNATIONAL-formatting onchange has been removed."""
        country = self.env.ref('base.be')
        company = self.add_company('base.test_company_template', {
            'name': 'Belgian Company',
            'country_id': country.id,
        })
        employee = self.env['hr.employee'].create({
            'name': 'Phone Employee',
            'company_id': company.id,
            'work_location_id': self.work_location.id,
        })
        with Form(employee) as form:
            form.emergency_phone = '0456998877'
            form.private_phone = '0456112233'
        self.assertEqual(employee.emergency_phone, '0456998877')
        self.assertEqual(employee.private_phone, '0456112233')

    @freeze_time('2026-01-01')
    def test_expiring_work_permit_skips_nationals(self):
        """The work permit reminder follows the visibility of the "Visa & Work Permit"
        section: no reminder for an employee of the company's nationality, whose form hides
        the expiration date, but one when the nationality is foreign or not set."""
        company = self.env['res.company'].create({'name': 'Belgian Company', 'country_id': self.env.ref('base.be').id})
        employees = self.env['hr.employee'].create([{
            'name': name, 'company_id': company.id, 'country_id': country_id,
            'work_permit_expiration_date': date(2026, 1, 31),
        } for name, country_id in [('Belgian', self.env.ref('base.be').id), ('French', self.env.ref('base.fr').id), ('Stateless', False)]])
        self.assertEqual(employees.mapped('show_visa_work_permit'), [False, True, True])
        self.env['hr.employee'].notify_expiring_contract_work_permit()
        reminded = employees.filtered(
            lambda e: e.activity_ids.filtered(lambda a: a.technical_usage == 'hr_expiring_work_permit'))
        self.assertEqual(reminded.mapped('name'), ['French', 'Stateless'])

    @freeze_time('2025-12-01 09-00-00')
    def test_presence_state_groupby(self):
        """Grouping employees by presence state splits present, absent and out-of-working-hours ones."""
        present_user_a, present_user_b, absent_user = self.env['res.users'].create([
            {
                'name': 'Present User A',
                'login': 'present_user_a',
                'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
                'notification_type': 'email',
            },
            {
                'name': 'Present User B',
                'login': 'present_user_b',
                'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
                'notification_type': 'email',
            },
            {
                'name': 'Absent User',
                'login': 'absent_user_a',
                'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
                'notification_type': 'email',
            },
        ])
        present_user_a.action_create_employee()
        present_user_b.action_create_employee()
        absent_user.action_create_employee()

        present_absent_emps = present_user_a.employee_ids | present_user_b.employee_ids | absent_user.employee_ids
        present_absent_emps.write({
            'date_version': date(2025, 1, 1),
            'contract_date_start': date(2025, 1, 1)
        })

        out_working_emp = self.env['hr.employee'].create(
            {'name': 'Out of Office Employee', 'contract_date_start': False, 'contract_date_end': False}
        )

        self.env["mail.presence"]._update_presence(present_user_a)
        self.env["mail.presence"]._update_presence(present_user_b)

        employee_per_presence_state = self.env['hr.employee'].with_context(active_test=False)._read_group(
            domain=[('id', 'in', (present_user_a.employee_ids + present_user_b.employee_ids + absent_user.employee_ids + out_working_emp).ids)],
            groupby=['hr_presence_state'],
            aggregates=['id:recordset'],
        )
        self.assertEqual(len(employee_per_presence_state), 3)
        for presence_state, employees in employee_per_presence_state:
            if presence_state == 'present':
                self.assertEqual(employees.ids, [present_user_a.employee_ids.id, present_user_b.employee_ids.id])
            if presence_state == 'absent':
                self.assertEqual(employees.ids, [absent_user.employee_ids.id])
            if presence_state == 'out_of_working_hour':
                self.assertEqual(employees.ids, [out_working_emp.id])

    def test_unusual_days_historical_flexible_calendar(self):
        """Unusual days follow the calendar of each version: flexible weekends usual, fixed ones unusual."""
        flex_calendar = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'calendar_type': 'undefined',
        })
        employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'date_version': date(2025, 1, 1),
            'contract_date_start': date(2025, 1, 1),
            'contract_date_end': date(2025, 10, 31),
            'resource_calendar_id': flex_calendar.id,
            'tz': 'UTC',
        })
        employee.create_version({
            'date_version': date(2025, 11, 1),
            'resource_calendar_id': self.env.ref('resource.resource_calendar_std').id,
        })

        days = employee._get_unusual_days('2025-01-01 00:00:00', '2025-12-31 23:59:59')

        self.assertFalse(days['2025-01-04'])  # Flexible Saturday
        self.assertTrue(days['2025-11-08'])   # Fixed Saturday

    def test_exclude_archived_employees_from_direct_subordinate_filter(self):
        """ Test that archived subordinates aren't included when searching on child_ids. """
        employee_1, employee_2 = self.env['hr.employee'].create([
            {'name': 'first employee'},
            {'name': 'second employee'}
        ])
        employee_2.parent_id = employee_1

        result = self.env['hr.employee'].search([('child_ids', '!=', False)])
        self.assertIn(employee_1, result)

        employee_2.active = False

        result = self.env['hr.employee'].search([('child_ids', '!=', False)])
        self.assertNotIn(employee_1, result)

    def test_read_public_inherited_fields_without_hr_access(self):
        """Users without access to hr.employee can read the public fields inherited from the
        version, and searching on private fields raises an AccessError."""
        job = self.env['hr.job'].create({'name': 'Public Job'})
        department = self.env['hr.department'].create({'name': 'Public Department'})
        employee = self.env['hr.employee'].create({
            'name': 'Public Employee',
            'job_id': job.id,
            'department_id': department.id,
            'private_email': 'private@example.com',
        })
        internal_user = new_test_user(self.env, login='internal_user', groups='base.group_user')
        self.env.invalidate_all()
        employee_as_user = self.env['hr.employee'].with_user(internal_user).search([('id', '=', employee.id)])
        self.assertEqual(employee_as_user.job_id, job)
        self.assertEqual(employee_as_user.department_id, department)
        with self.assertRaises(AccessError):
            self.env['hr.employee'].with_user(internal_user).search([('private_email', '!=', False)])


@tagged('-at_install', 'post_install')
class TestHrEmployeeLinks(TransactionCase):
    def test_shared_private_link_permissions(self):
        """
        Employees not part of group_hr_user are not supposed to be able to see
        private employees pages (e.g.: from a shared link): opening one redirects
        them to the public employee list.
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
        with self.assertRaises(RedirectWarning) as redirect:
            self.env['hr.employee'].with_user(user_amy).get_views([(False, 'form')])
        message, action_id, button_text = redirect.exception.args[:3]
        self.assertEqual(
            ' '.join(message.split()),
            'You are not allowed to access "Employee" (hr.employee) records. We can redirect you to the public employee list.',
        )
        self.assertEqual(action_id, self.env.ref('hr.hr_employee_public_action').id)
        self.assertEqual(button_text, "Employees profile")
        self.assertEqual(self.env['hr.employee.public'].with_user(user_amy).browse(employee_sonic.id).name, 'Sonic the Hedgehog')


@tagged('-at_install', 'post_install')
class TestVersionCron(TransactionCase):
    """Test the behavior of CRONs affecting hr.version"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Will be used for default employee version address (contains phone)
        cls.env.user.company_id = cls.add_class_company(
            'base.test_company', {'name': 'Pokémon Center', 'phone': '+32404040404'}
        )

        # Employee has a default version that will be overridden
        with freeze_time("2020-10-07"):
            cls.employee = cls.env['hr.employee'].create(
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

    def test_version_cron_update_fields(self):
        """
        Employees should see some of their field be changed if the CRON changes
        their version.
        """
        with freeze_time('2023-10-06'):
            self.employee.create_version(
                {'date_version': '2023-10-07', "distance_home_work": 40}
            )
        current_home_distance = self.employee.distance_home_work
        current_version = self.employee.current_version_id
        # Should change to new version
        with freeze_time('2023-10-07'):
            self.env['hr.employee']._cron_update_current_version_id()

        self.assertNotEqual(
            current_version,
            self.employee.current_version_id,
            "current_version_id should have changed after calling _cron_update_current_version_id()",
        )
        self.assertNotEqual(
            current_home_distance,
            self.employee.distance_home_work,
            "distance_home_work should have changed after calling _cron_update_current_version_id()",
        )

    def test_get_version_without_any_version(self):
        """
        _get_version() should not raise an IndexError and should return an
        empty recordset when the employee has no version at all, neither
        active nor archived (e.g. an employee left over by a faulty
        migration script).
        """
        # Bypass the ORM guards preventing an employee from losing its last
        # version (_unlink_except_last_version, write() on 'active'), as
        # this is precisely the invalid state a bad migration can produce.
        self.env.cr.execute("DELETE FROM hr_version WHERE employee_id = %s", (self.employee.id,))
        self.employee.invalidate_recordset(['version_ids'])
        self.assertFalse(self.employee.version_ids)
        self.assertFalse(self.employee._get_version())


@tagged('-at_install', 'post_install')
class TestHrEmployeeWebJson(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # JSON route needs to be enabled for the tests
        cls.env['ir.config_parameter'].sudo().set_bool('web.json.enabled', True)

    def test_webjson_employees(self):
        """The /json employees endpoint answers 200 when web JSON is enabled."""
        # Check that json employees can be accessed
        url = "/json/1/employees"
        self.env['ir.config_parameter'].set_bool('web.json.enabled', True)
        self.authenticate('admin', 'admin')
        CSRF_USER_HEADERS = {
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": 'none',
            "Sec-Fetch-User": "?1",
        }
        res = self.url_open(url, headers=CSRF_USER_HEADERS)
        self.assertEqual(res.status_code, 200)
