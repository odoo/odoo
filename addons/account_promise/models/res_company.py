from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    promise_grace_period = fields.Integer(
        string="Payment Promise Grace Period",
        default=2,
    )
