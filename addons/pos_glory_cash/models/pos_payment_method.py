from odoo import fields, models


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    glory_websocket_address = fields.Char('Cash Machine IP')
    glory_username = fields.Char('Cash Machine Username')
    glory_password = fields.Char('Cash Machine Password')

    def _get_payment_method_type(self):
        return super()._get_payment_method_type() + [('glory_cash', 'Cash Machine (Glory)')]

    # Exclude new fields in `_load_pos_self_data_fields` if not needed in self order
    def _load_pos_data_fields(self, config_id):
        return super()._load_pos_data_fields(config_id) + ['glory_websocket_address', 'glory_username', 'glory_password']

    def _load_pos_self_data_fields(self, config):
        return [field for field in super()._load_pos_self_data_fields(config) if field not in ('glory_websocket_address', 'glory_username', 'glory_password')]
