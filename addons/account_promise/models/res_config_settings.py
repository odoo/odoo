from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    promise_grace_period = fields.Integer(
        related="company_id.promise_grace_period",
        readonly=False,
    )
