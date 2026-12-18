# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'
    _check_company_auto = True

    sequence = fields.Integer(string="Partner Sequence")
    property_stock_customer = fields.Many2one(
        'stock.location', string="Customer Location", company_dependent=True, check_company=True,
        ui_domain="['|', ('company_id', '=', False), ('company_id', '=', allowed_company_ids[0])]",
        help="The stock location used as destination when sending goods to this contact.")
    property_stock_supplier = fields.Many2one(
        'stock.location', string="Vendor Location", company_dependent=True, check_company=True,
        ui_domain="['|', ('company_id', '=', False), ('company_id', '=', allowed_company_ids[0])]",
        help="The stock location used as source when receiving goods from this contact.")
    picking_warn_msg = fields.Text('Message for Stock Picking')

    @property
    def _order(self):
        res = super()._order
        order_prefix = self.env.context.get('custom_order_prefix')
        if order_prefix:
            res = order_prefix + ',' + res
        return res

    def action_view_stock_serial(self):
        action = self.env["ir.actions.act_window"]._for_xml_id("stock.action_production_lot_form")
        action['domain'] = [('partner_ids', 'child_of', self.ids)]
        action["context"] = {
            "display_complete": True,
            "create": True,
            "default_partner_ids": self.ids,
        }
        return action

    def write(self, vals):
        res = super().write(vals)
        company_id = vals.get('company_id')
        if company_id:
            # The partner may be edited by a user without access to lots
            lots_sudo = self.env['stock.lot'].sudo().search([
                ('company_id', '!=', False),
                ('company_id', '!=', company_id),
                ('partner_ids', 'in', self.ids),
            ])
            for lot_sudo in lots_sudo:
                invalid_partners = lot_sudo.partner_ids & self
                if invalid_partners:
                    lot_sudo.partner_ids -= invalid_partners
        return res
