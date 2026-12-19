# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models, api


class MrpWorkcenterGroup(models.Model):
    _name = 'mrp.workcenter.group'
    _description = 'Manufacturing Line'
    _check_company_auto = True

    name = fields.Char('Name', required=True)
    workcenter_ids = fields.Many2many('mrp.workcenter', check_company=True)
    workorder_ready_count = fields.Integer('# To Do Work Orders', compute='_compute_workorder_count')
    workorder_progress_count = fields.Integer('Total Running Orders', compute='_compute_workorder_count')
    company_id = fields.Many2one('res.company', 'Company', default=lambda self: self.env.company, index=True)

    @api.depends('workcenter_ids.workorder_ready_count', 'workcenter_ids.workorder_progress_count')
    def _compute_workorder_count(self):
        for group in self:
            group.workorder_ready_count = sum(group.workcenter_ids.mapped('workorder_ready_count'))
            group.workorder_progress_count = sum(group.workcenter_ids.mapped('workorder_progress_count'))
