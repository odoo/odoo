# Part of Odoo. See LICENSE file for full copyright and licensing details.
from __future__ import annotations

from odoo import api, models


class ProductProduct(models.Model):
    _inherit = "product.product"

    def write(self, vals):
        res = super().write(vals)
        if 'self_order_available' in vals:
            for record in self:
                record._send_availability_status()
        return res

    @api.model
    def _load_pos_self_data_fields(self, config):
        return super()._load_pos_self_data_fields(config) + ['image_128']

    @api.model
    def _load_pos_self_data_read(self, records, config):
        products = super()._load_pos_self_data_read(records, config)
        for product in products:
            product['image_128'] = bool(product['image_128'])
        return products

    def _send_availability_status(self):
        config_self = self.env['pos.config'].sudo().search([('self_ordering_mode', '!=', 'nothing')])
        for config in config_self:
            if config.access_token and config.current_session_id:
                # The writer may not be logged in the config's company: load as that company
                records = self.env["product.template"].sudo().with_company(config.company_id).load_product_from_pos(config.id, [('id', '=', self.product_tmpl_id.id)])
                payload = {}
                self_models = self.env["pos.config"]._load_self_data_models()
                for model in records:
                    if model in self_models:
                        payload[model] = records[model]
                for variant in payload.get('product.product', []):
                    variant['image_128'] = bool(self.sudo().browse(variant['id']).image_128)
                config._notify('PRODUCT_CHANGED', payload)

    def _can_return_content(self, field_name=None, access_token=None):
        if field_name == "image_512" and self.sudo().self_order_available:
            return True
        return super()._can_return_content(field_name, access_token)
