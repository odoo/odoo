from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PosElectronicPayment(models.Model):
    _inherit = "pos.electronic.payment"

    pos_payment_method_ids = fields.One2many("pos.payment.method", "electronic_payment_id")

    @api.depends("pos_payment_method_ids")
    def _compute_allowed_types(self):
        super()._compute_allowed_types()
        for record in self:
            if record.pos_payment_method_ids:
                if record.pos_payment_method_ids[0].type == "cash":
                    record.allowed_types = ["cash_machine"]
                else:
                    record.allowed_types = ["terminal", "qr"]

    @api.constrains("pos_payment_method_ids", "integration_type")
    def _check_pos_types(self):
        for record in self:
            for pm in record.pos_payment_method_ids:
                if pm.type == "cash" and record.integration_type != "cash_machine":
                    raise ValidationError(self.env._("A Cash POS payment method cannot be linked to a non-cash electronic payment method."))
                if pm.type == "bank" and record.integration_type not in ["qr", "terminal"]:
                    raise ValidationError(self.env._("A Bank POS payment method cannot be linked to a cash electronic payment method."))
                if pm.type not in ["cash", "bank"]:
                    raise ValidationError(self.env._("Only a POS payment method of type Cash or Bank can be linked to an electronic payment method."))
