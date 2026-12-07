from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    approved_discount = fields.Float(
        string="Approved Discount (%)",
        copy=False,
        readonly=True,
    )
    is_discount_over_limit = fields.Boolean(
        string="Is Discount Over Limit",
        compute="_compute_is_discount_over_limit",
    )

    @api.depends("discount", "display_type", "order_id.company_id.max_discount_limit")
    def _compute_is_discount_over_limit(self):
        for line in self:
            if line.display_type in ("line_section", "line_note"):
                line.is_discount_over_limit = False
                continue
            limit = line.order_id.company_id.max_discount_limit
            if not limit or limit <= 0.0 or limit >= 100.0:
                line.is_discount_over_limit = False
            else:
                line.is_discount_over_limit = line.discount > limit

    def write(self, vals):
        res = super().write(vals)
        if "discount" in vals or "product_id" in vals:
            orders_to_check = self.mapped("order_id").filtered(
                lambda o: o.approval_state == "approved",
            )
            for order in orders_to_check:
                order._check_approved_discounts_exceeded()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        orders_to_check = lines.mapped("order_id").filtered(
            lambda o: o.approval_state == "approved",
        )
        for order in orders_to_check:
            order._check_approved_discounts_exceeded()
        return lines
