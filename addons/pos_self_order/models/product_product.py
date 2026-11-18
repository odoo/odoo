# Part of Odoo. See LICENSE file for full copyright and licensing details.
from __future__ import annotations

from odoo import models


class ProductProduct(models.Model):
    _inherit = "product.product"

    def write(self, vals):
        res = super().write(vals)
        if 'self_order_available' in vals:
            for record in self:
                record._send_availability_status()
        return res

    def _send_availability_status(self):
        config_self = self.env['pos.config'].sudo().search([('self_ordering_mode', '!=', 'nothing')])
        for config in config_self:
<<<<<<< 6fe8fb7070e45b9c07091de915c36f79d5b8ff9e
            if config.access_token and config.current_session_id:
                # The writer may not be logged in the config's company: load as that company
                records = self.env["product.template"].sudo().with_company(config.company_id).load_product_from_pos(config.id, [('id', '=', self.product_tmpl_id.id)])
||||||| aa35056d871e8aeb244aa153f75d933f0a7d9024
            if config.access_token:
                records = self.env["product.template"].load_product_from_pos(config.id, [('id', '=', self.product_tmpl_id.id)])
=======
            if config.access_token and config.current_session_id:
                records = self.env["product.template"].load_product_from_pos(config.id, [('id', '=', self.product_tmpl_id.id)])
>>>>>>> 578ef42b5f9e266a59a5ad3ce850e5a6ab5da0a4
                payload = {}
                self_models = self.env["pos.config"]._load_self_data_models()
                for model in records:
                    if model in self_models:
                        payload[model] = records[model]
                config._notify('PRODUCT_CHANGED', payload)

    def _can_return_content(self, field_name=None, access_token=None):
        if field_name == "image_512" and self.sudo().self_order_available:
            return True
        return super()._can_return_content(field_name, access_token)
