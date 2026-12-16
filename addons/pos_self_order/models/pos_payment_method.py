from odoo import api, models
from odoo.exceptions import UserError


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    @api.model
    def _load_pos_self_data_domain(self, data):
        config = data['pos.config']
        if config.self_ordering_mode == 'kiosk':
            return [('id', 'in', config.payment_method_ids.ids), '|', ('type', '=', 'cash'), ('payment_provider', '!=', False)]
        return [('id', '=', False)]

    @api.constrains("config_ids", "electronic_payment_id")
    def _check_is_kiosk_compatible(self):
        for record in self:
            for config in record.config_ids:
                if config.self_ordering_mode != "kiosk":
                    continue
                if record.electronic_payment_id and not record.electronic_payment_id._is_supported_in_kiosk():
                    raise UserError(self.env._("This payment method not supported in Self Order Kiosks."))
