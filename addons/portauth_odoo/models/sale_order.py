from odoo import api, fields, models
from ..supplier_scope import require_scope


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    portauth_supplier_scenario_id = fields.Many2one('portauth.supplier.scenario', copy=False, index=True, ondelete='restrict')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            scenario_id = vals.get('portauth_supplier_scenario_id', self.env.context.get('default_portauth_supplier_scenario_id'))
            if scenario_id:
                require_scope([scenario_id], actions=('seed',))
        return super().create(vals_list)

    def write(self, vals):
        for order in self.filtered('portauth_supplier_scenario_id'):
            require_scope(order.portauth_supplier_scenario_id.ids)
        if vals.get('portauth_supplier_scenario_id'):
            require_scope([vals['portauth_supplier_scenario_id']], actions=('seed',))
        return super().write(vals)

    def unlink(self):
        for order in self.filtered('portauth_supplier_scenario_id'):
            require_scope(order.portauth_supplier_scenario_id.ids, actions=('seed',))
        return super().unlink()

    def action_confirm(self):
        for order in self.filtered('portauth_supplier_scenario_id'):
            require_scope(order.portauth_supplier_scenario_id.ids, actions=('accept',))
        return super().action_confirm()


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            order = self.env['sale.order'].browse(vals.get('order_id', self.env.context.get('default_order_id')))
            if order.portauth_supplier_scenario_id:
                require_scope(order.portauth_supplier_scenario_id.ids)
        return super().create(vals_list)

    def write(self, vals):
        for line in self:
            if line.order_id.portauth_supplier_scenario_id:
                require_scope(line.order_id.portauth_supplier_scenario_id.ids)
        if vals.get('order_id'):
            order = self.env['sale.order'].browse(vals['order_id'])
            if order.portauth_supplier_scenario_id:
                require_scope(order.portauth_supplier_scenario_id.ids)
        return super().write(vals)

    def unlink(self):
        for line in self:
            if line.order_id.portauth_supplier_scenario_id:
                require_scope(line.order_id.portauth_supplier_scenario_id.ids)
        return super().unlink()
