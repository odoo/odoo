import time

from odoo.tests.common import tagged, TransactionCase


@tagged('attendance_searchbar_user_domain')
class TestHrAttendanceDomainTranslation(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.env.company.country_id = cls.env.ref('base.us')
        cls.hr_attendance = cls.env['hr.attendance']
        cls.hr_employee = cls.env['hr.employee']
        cls.employee_musa, employee_tecna = cls.hr_employee.create([{'name': 'Musa'}, {'name': 'Tecna'}])
        cls.hr_attendance.create({
            'employee_id': employee_tecna.id,
            'check_in': time.strftime('%Y-%m-10 10:00'),
        })

    def test_searchbar_with_user_domain(self):
        """A nested and/or domain on check-out and employee name excludes the other employee's open attendance."""
        # Checks that this domain returns no attendance
        self.assertEqual(
            self.hr_attendance.search([
                '&',
                    ('check_out', "!=", False),
                    '|',
                        ('employee_id', 'ilike', 'Musa'),
                        ('employee_id', 'ilike', 'Flora')
            ]),
            self.hr_attendance
        )
