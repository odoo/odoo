from uuid import uuid4

from odoo import fields, models
from odoo.exceptions import UserError


class PosElectronicPayment(models.Model):
    _inherit = "pos.electronic.payment"

    l10n_in_upi_identifier = fields.Char(string='UPI ID', help="UPI ID to be used for UPI QR payments.")
    l10n_in_qr_payment_icon_ids = fields.Many2many(
        comodel_name='ir.attachment',
        string='QR Payment Icons',
        help="Icons that will be displayed in the QR dialog to indicate the available payment options.",
        bypass_search_access=True,
    )

    _check_unique_upi_identifier = models.Constraint(
        'unique(l10n_in_upi_identifier)',
        "Payment Method with this UPI ID already exist.",
    )

    def _start_payment(self, amount: float, currency, extra_args: dict):
        if self.payment_provider != "bank_qr" or self.qr_code_method != "upi":
            return super()._start_payment(amount, currency, extra_args)

        if not self.l10n_in_upi_identifier:
            raise UserError(self.env._("Please set a UPI ID for the payment method '%s'.", self.name))
        qr_code = f"upi://pay?pa={self.l10n_in_upi_identifier}&am={amount}&cu={currency.name}"

        return {
            "transaction_id": str(uuid4()),
            "qr_code_data": qr_code,
        }
