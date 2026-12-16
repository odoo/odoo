from odoo import fields, models


class PosPaymentMethod(models.Model):
    _inherit = "pos.electronic.payment"

    cashmatic_ip = fields.Char('Cashmatic IP')
    cashmatic_username = fields.Char('Cashmatic Username')
    cashmatic_password = fields.Char('Cashmatic Password')
    cashmatic_use_lna = fields.Boolean('Cashmatic Local Network Access')

    def _get_cash_machine_selection(self):
        return super()._get_cash_machine_selection() + [("cashmatic", "Cashmatic")]

    def _init_payment_method(self):
        if self.payment_provider != "cashmatic":
            return super()._init_payment_method()

        return {
            "cashmatic_ip": self.cashmatic_ip,
            "cashmatic_username": self.cashmatic_username,
            "cashmatic_password": self.cashmatic_password,
            "cashmatic_use_lna": self.cashmatic_use_lna,
        }
