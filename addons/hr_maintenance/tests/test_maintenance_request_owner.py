# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMaintenanceRequestOwner(TransactionCase):

    def test_owner_follows_equipment(self):
        user = self.env['res.users'].create({
            'name': 'Equipment User',
            'login': 'equipment_user',
            'email': 'equipment_user@example.com',
        })
        employee = self.env['hr.employee'].create({'name': 'Equipment Employee', 'user_id': user.id})
        equipment = self.env['maintenance.equipment'].create({
            'name': 'Laptop',
            'equipment_assign_to': 'employee',
            'employee_id': employee.id,
        })
        request = self.env['maintenance.request'].create({
            'name': 'Broken screen',
            'employee_id': employee.id,
        })
        self.assertFalse(request.owner_user_id)
        request.equipment_id = equipment
        self.assertEqual(request.owner_user_id, user)
