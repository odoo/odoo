# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class HrEmployeeChild(models.Model):
    """Child of an employee. The localizations add the fields their rules need."""
    _name = 'hr.employee.child'
    _description = 'Child of an Employee'
    _order = 'birthdate, id'

    employee_id = fields.Many2one('hr.employee', string="Employee", required=True, index=True, ondelete='cascade')
    name = fields.Char(string="Name", required=True)
    birthdate = fields.Date(string="Birth Date", required=True)
