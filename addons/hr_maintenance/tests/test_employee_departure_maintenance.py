# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import date
from odoo.tests import tagged
from odoo.tests import TransactionCase


@tagged('post_install', '-at_install')
class TestHrMaintenance(TransactionCase):

    def test_employee_departure_maintenance(self):
        self.new_employee = self.env['hr.employee'].create({
            'name': 'New Employee',
            'date_version': date(2025, 1, 1),
            'contract_date_start': date(2025, 1, 1),
        })
        self.laptop = self.env['maintenance.equipment'].create({
            'name': 'New Laptop',
            'employee_id': self.new_employee.id,
        })
        self.assertEqual(self.laptop.employee_id, self.new_employee, "Equipment is not assign to the employee")

        self.env['hr.employee.departure'].create([{
            'employee_id': self.new_employee.id,
            'dismissal_date': date.today(),
            'action_date': date.today(),
            'departure_reason_id': self.env.ref('hr.departure_fired').id,
        }]).action_register()
        self.assertFalse(self.laptop.employee_id, "Equipment was not unassigned after employee's departure")
        self.assertFalse(self.laptop.is_assigned, "Equipment was not unassigned after employee's departure")

    def test_multiple_employee_departures_maintenance(self):
        """ Registering several departures at once (as the cron does) must not
        raise an Expected singleton error, whatever the number of equipments. """
        employee_a, employee_b = self.env['hr.employee'].create([{
            'name': name,
            'date_version': date(2025, 1, 1),
            'contract_date_start': date(2025, 1, 1),
        } for name in ('Employee A', 'Employee B')])
        equipments = self.env['maintenance.equipment'].create([
            {'name': 'Laptop A', 'employee_id': employee_a.id},
            {'name': 'Laptop B', 'employee_id': employee_b.id},
            {'name': 'Monitor B', 'employee_id': employee_b.id},
        ])

        self.env['hr.employee.departure'].create([{
            'employee_id': employee.id,
            'dismissal_date': date.today(),
            'action_date': date.today(),
            'departure_reason_id': self.env.ref('hr.departure_fired').id,
        } for employee in (employee_a, employee_b)]).action_register()
        self.assertFalse(equipments.employee_id, "Equipments were not unassigned after the employees' departure")
