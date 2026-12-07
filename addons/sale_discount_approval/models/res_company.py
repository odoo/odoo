from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    max_discount_limit = fields.Float(
        string="Max discount without Approval (%)",
        default=10.0,
    )
    discount_approver_group_id = fields.Many2one(
        comodel_name="res.groups",
        string="Discount Approvers",
        default=lambda self: self.env.ref(
            "sales_team.group_sale_manager", raise_if_not_found=False
        ),
    )
