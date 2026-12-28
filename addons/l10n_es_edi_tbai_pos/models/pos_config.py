from odoo import models, api


class PosConfig(models.Model):
    _inherit = 'pos.config'

    @api.model
    def _load_pos_data_read(self, records, config):
        data = super()._load_pos_data_read(records, config)

        if data and config.company_id.l10n_es_tbai_is_enabled:
            data[0]['_tbai_refund_reasons'] = [
                {'value': value, 'name': name}
                for value, name in self.env['pos.order']._l10n_es_refund_reason_selection()
                if value != 'R5'  # R5 is for simplified invoice
            ]

        return data

    def _has_fiscal_registration(self):
        return self.company_id.l10n_es_tbai_is_enabled or super()._has_fiscal_registration()
