# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, Command, fields, models, _
from odoo.exceptions import ValidationError


class ProjectMilestone(models.Model):
    _inherit = 'project.milestone'

    def _default_sale_line_ids(self):
        project_id = self.env.context.get('default_project_id')
        if not project_id:
            return []
        # default_get only returns the ones the user can read
        project = self.env['project.project'].sudo().browse(project_id)
        return self.env['sale.order.line'].sudo().search([
            ('order_id', '=', project.sale_order_id.id),
            ('qty_delivered_method', '=', 'milestones'),
        ])

    allow_billable = fields.Boolean(related='project_id.allow_billable', export_string_translation=False)
    project_partner_id = fields.Many2one(related='project_id.partner_id', export_string_translation=False)
    project_sale_order_id = fields.Many2one(related='project_id.sale_order_id', export_string_translation=False)

    sale_line_ids = fields.Many2many('sale.order.line', string='Sales Order Items', default=_default_sale_line_ids, help='Sales Order Items that will be updated once the milestone is reached.',
        ui_domain="[('order_id', '=?', project_sale_order_id), ('order_partner_id', '=?', project_partner_id), ('qty_delivered_method', '=', 'milestones')]")
    quantity_percentage = fields.Float('Quantity (%)', default=1.0, copy=True, help='Percentage of the ordered quantity that will automatically be delivered once the milestone is reached.')

    sale_line_display_name = fields.Char("Sale Line Display Name", compute='_compute_sale_line_display_name', compute_sudo=True, export_string_translation=False)

    @api.depends('sale_line_ids.display_name')
    def _compute_sale_line_display_name(self):
        for milestone in self:
            milestone.sale_line_display_name = ', '.join(milestone.sale_line_ids.mapped('display_name'))

    @api.model
    def default_get(self, fields):
        defaults = super().default_get(fields)
        if sale_line_commands := defaults.pop('sale_line_ids', None):
            # Writing a many2many requires read access on its comodel, even for
            # an empty value: only keep the field if there is something to link.
            sale_line_ids = self._fields['sale_line_ids'].convert_to_cache(sale_line_commands, self.browse(), validate=False)
            if sale_lines := self.env['sale.order.line'].browse(sale_line_ids)._filtered_access('read'):
                defaults['sale_line_ids'] = [Command.set(sale_lines.ids)]
        return defaults

    @api.model_create_multi
    def create(self, vals_list):
        milestones = super().create(vals_list)
        if not self.env.su:
            milestones._link_inaccessible_default_sale_lines()
        return milestones

    def _link_inaccessible_default_sale_lines(self):
        """ Link the default SOLs that the current user can't read, as they were
            left out of the values of the new milestones.
        """
        # sudo() removes the default values from the context
        defaults = self.sudo().with_context(self.env.context).default_get(['sale_line_ids'])
        if 'sale_line_ids' not in defaults:
            return
        [(_command, _id, sale_line_ids)] = defaults['sale_line_ids']
        sale_lines = self.env['sale.order.line'].browse(sale_line_ids)
        inaccessible_lines = (sale_lines - sale_lines._filtered_access('read')).sudo()
        if not inaccessible_lines:
            return
        for milestone in self.sudo():
            if milestone.sale_line_ids:
                continue
            # The defaults may come from the context, hence from the client: only
            # trust the SOLs of the sales orders already linked to the project.
            project = milestone.project_id
            orders = project.sale_order_id | project._get_sale_orders()
            if lines := inaccessible_lines.filtered(lambda sol: sol.order_id in orders):
                milestone.sale_line_ids = lines

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        if 'sale_line_ids' not in (default or {}) and not self.env['sale.order.line'].has_access('read'):
            for vals in vals_list:
                if vals:
                    vals.pop('sale_line_ids', None)  # set in copy
        return vals_list

    def copy(self, default=None):
        new_milestones = super().copy(default)
        if 'sale_line_ids' not in (default or {}):
            # copy_data leaves out the SOLs that the current user can't read
            for milestone, new_milestone in zip(self.sudo(), new_milestones.sudo()):
                if new_milestone.sale_line_ids != milestone.sale_line_ids:
                    new_milestone.sale_line_ids = milestone.sale_line_ids
        return new_milestones

    @api.model
    def _get_fields_to_export(self):
        return super()._get_fields_to_export() + ['allow_billable', 'quantity_percentage', 'sale_line_display_name']

    @api.constrains('sale_line_ids')
    def _check_sale_line_ids_single_order(self):
        for milestone in self:
            if len(milestone.sale_line_ids.order_id) > 1:
                raise ValidationError(self.env._(
                    "The sales order items of milestone '%(milestone)s' must all belong to the same sales order.",
                    milestone=milestone.name,
                ))

    def action_view_sale_order(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Sales Order'),
            'res_model': 'sale.order',
            'res_id': self.sale_line_ids.order_id.id,
            'view_mode': 'form',
        }
