# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class MrpWorkcenterGroup(models.Model):
    _name = 'mrp.workcenter.group'
    _description = 'Manufacturing Line'
    _check_company_auto = True

    name = fields.Char('Name', required=True)
    workcenter_ids = fields.Many2many('mrp.workcenter', check_company=True)
    company_id = fields.Many2one('res.company', 'Company', default=lambda self: self.env.company, index=True)
    color = fields.Integer('Color')
