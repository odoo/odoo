# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models


class BarcodeNomenclature(models.Model):
    _name = 'barcode.nomenclature'
    _inherit = ['barcode.nomenclature', 'pos.load.mixin']

    @api.model
    def _load_pos_data_domain(self, data):
        config = data['pos.config']
        return [('id', 'in', (config.company_id.nomenclature_id | config.fallback_nomenclature_id).ids)]

    @api.model
    def _load_pos_data_fields(self, config):
        return ['id', 'name', 'rule_ids', 'upc_ean_conv', 'is_gs1_nomenclature', 'gs1_separator_fnc1']

    @api.model
    def load_pos_data_force_loading(self):
        return True
