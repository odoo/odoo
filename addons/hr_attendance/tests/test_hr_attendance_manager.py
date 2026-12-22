# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import new_test_user
from odoo.tests.common import TransactionCase, tagged
from odoo.tools.safe_eval import expr_eval


@tagged('post_install', '-at_install')
class TestAttendanceManager(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Create an attendance manager
        cls.luisa = new_test_user(cls.env, login='luisa', groups='hr_attendance.group_hr_attendance_manager')

        # Create a normal user
        cls.marc = new_test_user(cls.env, login='marc', groups='base.group_user')
        cls.marc_employee = cls.env['hr.employee'].create({
            'name': 'Marc Employee',
            'user_id': cls.marc.id,
        })
        cls.marc_employee.attendance_manager_id = cls.marc

        cls.ryan = new_test_user(cls.env, login='ryan', groups='base.group_user')

        # Create another employee
        cls.abigail_employee, cls.ryan_employee = cls.env['hr.employee'].create([
            {
                'name': 'Abigail Employee',
                'attendance_manager_id': cls.marc.id,
            },
            {
                'name': 'Ryan Employee',
                'attendance_manager_id': cls.luisa.id,
                'user_id': cls.ryan.id,
            },
        ])

        # Create an attendance for Marc Demo's employee
        cls.attendance = cls.env['hr.attendance'].create({
            'employee_id': cls.marc_employee.id,
            'check_in': '2025-09-09 08:00:00',
            'check_out': '2025-09-09 12:00:00',
        })

    def test_attendance_officer_rights(self):
        """Marc Demo should NOT be able to change the employee on his attendance
        if he is not assigned as attendance manager of that employee.
        """
        attendance_as_marc = self.attendance.with_user(self.marc)

        # Marc can change the employee to Abigail
        attendance_as_marc.write({'employee_id': self.abigail_employee.id})
        self.assertEqual(self.attendance.employee_id, self.abigail_employee)

        # Marc cannot change the employee to Ryan
        with self.assertRaises(AccessError):
            attendance_as_marc.write({'employee_id': self.ryan_employee.id})

    def test_attendance_manager_rights(self):
        """Luisa should be able to change the employee on attendance without the need
        of being set as attendance_manager since she has the attendance_manager group.
        """
        attendance_as_luisa = self.attendance.with_user(self.luisa)

        attendance_as_luisa.write({'employee_id': self.abigail_employee.id})
        self.assertEqual(self.attendance.employee_id, self.abigail_employee)

        attendance_as_luisa.write({'employee_id': self.ryan_employee.id})
        self.assertEqual(self.attendance.employee_id, self.ryan_employee)

    def test_employee_attendance_smart_button(self):
        """
        Ensures that attendance visibility depends correctly on the user's role:
            - Users with the "see own attendance" (`hr_attendance.group_hr_attendance_own_reader`)
        group can only see their own attendances
            - Users without any group cannot see anyone's attendances
            - Users with the "attendance officers" (`hr_attendance.group_hr_attendance_officer`)
        group can see everyone's attendances
        """
        # "See own attendances" group
        self.assertFalse(self.marc_employee.with_user(self.ryan).display_attendances)
        self.assertTrue(self.ryan_employee.with_user(self.ryan).display_attendances)

        # No attendance-related group
        self.ryan.group_ids = [
            Command.unlink(self.env.ref('hr_attendance.group_hr_attendance_own_reader').id),
            Command.unlink(self.env.ref('base.group_user').id),
        ]
        self.assertFalse(self.marc_employee.with_user(self.ryan).display_attendances)
        self.assertFalse(self.ryan_employee.with_user(self.ryan).display_attendances)

        # Attendance Officer
        self.ryan.group_ids = [
            Command.link(self.env.ref('hr_attendance.group_hr_attendance_officer').id),
            Command.link(self.env.ref('base.group_user').id),
        ]
        self.marc_employee.attendance_manager_id = self.ryan.id
        self.assertTrue(self.marc_employee.with_user(self.ryan).display_attendances)
        self.assertTrue(self.ryan_employee.with_user(self.ryan).display_attendances)

    def test_attendance_officer_without_hr_access_can_open_employees_menu(self):
        """The Attendance app's "Overview > Employees" menu must stay usable by a user
        who only has Attendance Officer rights and no access to the Employees app
        (no hr.group_hr_user).
        """
        officer = new_test_user(
            self.env, login='oscar',
            groups='base.group_user,hr_attendance.group_hr_attendance_officer',
        )
        self.assertFalse(officer.has_group('hr.group_hr_user'))

        menu = self.env.ref('hr_attendance.menu_hr_attendance_employee')
        action = menu.action
        action_res_model = action.with_user(officer).run().get('res_model')

        self.assertEqual(
            action_res_model, 'hr.employee.public',
            "The Attendance 'Employees' menu must point to the public/safe employees action",
        )

        kanban_fields = ['name', 'avatar_128', 'job_id', 'work_location_id', 'attendance_state']
        try:
            self.env[action_res_model].with_user(officer).search_read([], kanban_fields)
        except AccessError:
            self.fail("Attendance officer without Employees app access could not open the Employees menu")

    def test_attendance_manager_domain_includes_officers(self):
        """Users with the "Officer: Manage attendances" (`group_hr_attendance_officer`)
        group must be selectable as attendance approver, even without the "Self Attendance Edit" level: the officer
        group is an extra right that does not imply it.
        """
        """
        Ensures that users with groups "Officer: Manage (all) attendances"
        """
        domain = expr_eval(
            self.env['hr.employee']._get_attendance_manager_domain(),
            {'company_id': self.env.company.id},
        )
        candidates = self.env['res.users'].search(domain)
        self.assertIn(self.marc, candidates)     # Officer: Manage attendances
        self.assertIn(self.luisa, candidates)    # Officer: Manage all attendances
        self.assertNotIn(self.ryan, candidates)  # User: Read his own attendances (no rights to manage attendances)
