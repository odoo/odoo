from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    max_discount_limit = fields.Float(
        related="company_id.max_discount_limit", readonly=False
    )
    discount_approver_group_id = fields.Many2one(
        related="company_id.discount_approver_group_id", readonly=False
    )
