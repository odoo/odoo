from odoo import models, api


class BarcodeRule(models.Model):
    _name = 'barcode.rule'
    _inherit = ['barcode.rule', 'pos.load.mixin']

    @api.model
    def _load_pos_self_data_fields(self, config):
        return ["name", "sequence", "type", "encoding", "pattern", "alias", "gs1_content_type", "gs1_decimal_usage", "associated_uom_id"]

    @api.model
    def _load_pos_self_data_domain(self, data):
        return [('id', 'in', data['pos.config'].company_id.nomenclature_id.rule_ids.ids)]
