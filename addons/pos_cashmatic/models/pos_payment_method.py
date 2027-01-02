from odoo import fields, models


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    cashmatic_ip = fields.Char('Cashmatic IP')
    cashmatic_username = fields.Char('Cashmatic Username')
    cashmatic_password = fields.Char('Cashmatic Password')
    cashmatic_use_lna = fields.Boolean('Cashmatic Local Network Access')

    def _get_payment_method_type(self):
        return super()._get_payment_method_type() + [('cashmatic', 'Cash Machine (cashmatic)')]

    # Exclude new fields in `_load_pos_self_data_fields` if not needed in self order
    def _load_pos_data_fields(self, config_id):
        return super()._load_pos_data_fields(config_id) + ['cashmatic_ip', 'cashmatic_username', 'cashmatic_password', 'cashmatic_use_lna']

    def _load_pos_self_data_fields(self, config):
        return [field for field in super()._load_pos_self_data_fields(config) if field not in ('cashmatic_ip', 'cashmatic_username', 'cashmatic_password', 'cashmatic_use_lna')]
