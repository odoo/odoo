# -*- coding: utf-8 -*-

from freezegun import freeze_time
import time

from odoo.exceptions import ValidationError
from odoo.tests.common import tagged, TransactionCase
from odoo.tools import format_datetime


@tagged('jesaispas')
class TestHrAttendance(TransactionCase):
    """Tests for attendance date ranges validity"""

    @classmethod
    def setUpClass(cls):
        super(TestHrAttendance, cls).setUpClass()
        cls.attendance = cls.env['hr.attendance']
        cls.test_employee = cls.env['hr.employee'].create({'name': "Jacky"})
        # demo data contains set up for cls.test_employee
        cls.open_attendance = cls.attendance.create({
            'employee_id': cls.test_employee.id,
            'check_in': time.strftime('%Y-%m-10 10:00'),
        })

    def test_attendance_in_before_out(self):
        """An attendance with check-out before check-in is refused."""
        # Make sure check_out is before check_in
        with self.assertRaises(Exception):
            self.my_attend = self.attendance.create({
                'employee_id': self.test_employee.id,
                'check_in': time.strftime('%Y-%m-10 12:00'),
                'check_out': time.strftime('%Y-%m-10 11:00'),
            })

    def test_attendance_no_check_out(self):
        """A second open attendance without check-out cannot be created for the same employee."""
        # Make sure no second attandance without check_out can be created
        with self.assertRaises(Exception):
            self.attendance.create({
                'employee_id': self.test_employee.id,
                'check_in': time.strftime('%Y-%m-10 11:00'),
            })

    # 5 next tests : Make sure that when attendances overlap an error is raised
    def test_attendance_1(self):
        """Creating an attendance overlapping an existing one of the same employee is refused."""
        self.attendance.create({
            'employee_id': self.test_employee.id,
            'check_in': time.strftime('%Y-%m-10 07:30'),
            'check_out': time.strftime('%Y-%m-10 09:00'),
        })
        with self.assertRaises(Exception):
            self.attendance.create({
                'employee_id': self.test_employee.id,
                'check_in': time.strftime('%Y-%m-10 08:30'),
                'check_out': time.strftime('%Y-%m-10 09:30'),
            })

    def test_new_attendances(self):
        """Closing an open attendance so that it overlaps another attendance is refused."""
        # Make sure attendance modification raises an error when it causes an overlap
        self.attendance.create({
            'employee_id': self.test_employee.id,
            'check_in': time.strftime('%Y-%m-10 11:00'),
            'check_out': time.strftime('%Y-%m-10 12:00'),
        })
        with self.assertRaises(Exception):
            self.open_attendance.write({
                'check_out': time.strftime('%Y-%m-10 11:30'),
            })

    def test_overlap_error_names_conflicting_check_in(self):
        """The overlap error message shows the check-in of the conflicting attendance."""
        employee = self.env['hr.employee'].create({'name': "Overlap"})
        existing = self.attendance.create({
            'employee_id': employee.id,
            'check_in': '2024-02-05 07:30:00',
            'check_out': '2024-02-05 12:00:00',
        })
        with self.assertRaises(ValidationError) as error:
            self.attendance.create({
                'employee_id': employee.id,
                'check_in': '2024-02-05 10:00:00',
                'check_out': '2024-02-05 13:00:00',
            })
        self.assertIn(format_datetime(self.env, existing.check_in, dt_format=False), str(error.exception))

    @freeze_time("2024-02-05 11:00:00")
    def test_attendance_in_the_future(self):
        """Closing an older open attendance before a later closed one switches the employee to checked out."""
        employee = self.env['hr.employee'].create({'name': "Test"})
        self.attendance.create({
            'employee_id': employee.id,
            'check_in': time.strftime('2024-02-10 11:00'),
            'check_out': time.strftime('2024-02-10 12:00'),
        })
        open_attendance = self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': time.strftime('2024-02-05 10:00'),
        })

        self.assertEqual(employee.attendance_state, 'checked_in')

        open_attendance.write({
            'check_out': time.strftime('2024-02-05 11:30'),
        })

        self.assertEqual(employee.attendance_state, 'checked_out')

    def test_time_format_attendance(self):
        """The attendance display name shows the employee and the worked duration, e.g. 'A - 1h'."""
        # on a working day of the employee: a weekend day or a day before the first version
        # (created today) would be counted as overtime by the default time rule
        self.test_employee.version_id.date_version = '2024-01-01'
        attendance_id = self.attendance.create({
            'employee_id': self.test_employee.id,
            'check_in': '2024-02-05 08:00',  # a Monday
            'check_out': '2024-02-05 09:00',
        })
        self.assertEqual(attendance_id.display_name, "A - 1h")
