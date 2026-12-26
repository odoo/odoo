# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': "Timesheets vs Attendances",
    'summary': 'Compare timesheet hours with attendance hours',
    'description': """
Adds a report comparing, per employee and day, the hours logged in timesheets with the hours checked in, and their costs.
""",
    'category': 'Services/Timesheets',
    'version': '1.1',

    'depends': ['hr_timesheet', 'hr_attendance'],
    'data': [
        'report/hr_timesheet_attendance_report_view.xml',
        'security/ir.access.csv',
    ],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
