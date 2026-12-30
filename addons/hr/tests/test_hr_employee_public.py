# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64

from odoo import tools
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import AccessError
from odoo.tests import tagged

from odoo.addons.hr.models.hr_employee import _ALLOW_READ_HR_EMPLOYEE
from odoo.addons.hr.tests.common import TestHrCommon


class TestHrEmployee(TestHrCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.res_users_without_hr_right = mail_new_test_user(
            cls.env,
            email='nhr@example.com',
            login='nhr',
            groups='base.group_user,base.group_partner_manager',
            name='No HR Right',
        )

    def test_access_related_field_to_hr_employee(self):
        # Check if a related field related to hr_employee is accessible.
        self.env['hr.employee.public'].with_user(self.res_users_without_hr_right).search([("email", "!=", False)])

    def test_access_search_on_users_department(self):
        dep = self.env['hr.department'].create({'name': 'test'})
        emp = self.env['hr.employee'].create({'department_id': dep.id, 'name': 'Joe'})
        # the search can be performed on the user (without access error)
        User = self.env['res.users'].with_user(self.res_users_without_hr_right)
        User.search([('employee_id.department_id', '=', dep.id)])
        # the search on the resource should find the user
        res = self.env['resource.resource'].with_user(self.res_users_without_hr_right)
        res = res.search([('employee_id.department_id', '=', dep.id)])
        self.assertIn(emp.resource_id, res, "Resource should be found")

    def test_hr_mixin_access_cache(self):
        """ The read access given by hr.mixin is only cached for its context key. """
        dep = self.env['hr.department'].create({'name': 'test'})
        employee = self.env['hr.employee'].create({
            'department_id': dep.id,
            'name': 'Joe',
        }).with_user(self.res_users_without_hr_right)
        self.env.invalidate_all()

        # hr.mixin sets this key during create() and write(), and the ORM then caches that employees are readable,
        # both for the records and for the model
        mixin_employee = employee.with_context(_allow_read_hr_employee=_ALLOW_READ_HR_EMPLOYEE)
        self.assertTrue(mixin_employee.has_access('read'))
        self.assertTrue(mixin_employee.browse().has_access('read'))

        # without the key, the user must be denied again, and read the version fields from hr.employee.public
        self.assertFalse(employee.has_access('read'))
        self.assertFalse(employee.browse().has_access('read'))
        self.assertEqual(employee.department_id, dep)

    def test_read_group_private_fields(self):
        dep = self.env['hr.department'].create({'name': 'test'})
        manager = self.env['hr.employee'].create({'name': 'Manager', 'private_email': 'manager@example.com'})
        self.env['hr.employee'].create({
            'name': 'Joe',
            'department_id': dep.id,
            'parent_id': manager.id,
            'private_email': 'joe@example.com',
            'identification_id': '123456',
            'wage': 5000,
        })
        Employee = self.env['hr.employee'].with_user(self.res_users_without_hr_right)
        self.assertEqual(
            Employee._read_grouping_sets([('department_id', '=', dep.id)], [['department_id']], ['__count']),
            [[(dep, 1)]],
        )
        for groupby, aggregates in [
            (['name'], ['wage:sum']),
            (['private_email'], ['__count']),
            (['identification_id'], ['__count']),
            (['parent_id.private_email'], ['__count']),
            (['version_id'], ['__count']),
        ]:
            with self.subTest(groupby=groupby, aggregates=aggregates):
                with self.assertRaises(AccessError):
                    Employee.web_read_group([], groupby, aggregates)
                with self.assertRaises(AccessError):
                    Employee.formatted_read_grouping_sets([], [groupby], aggregates)

    def test_resource_avatar_without_hr_right(self):
        with tools.file_open("base/static/img/avatar.png", "rb") as f:
            image = base64.b64encode(f.read()).decode()
        emp = self.env["hr.employee"].create({"name": "Joe", "image_1920": image})
        resource = emp.resource_id.with_user(self.res_users_without_hr_right)
        self.assertEqual(resource.avatar_128, emp.avatar_128)
