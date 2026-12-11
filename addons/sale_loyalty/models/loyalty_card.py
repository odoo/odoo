# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class LoyaltyCard(models.Model):
    _inherit = "loyalty.card"

    order_id = fields.Many2one(
        string="Order Reference",
        help="The sales order from which coupon is generated",
        comodel_name="sale.order",
        readonly=True,
        index="btree_not_null",
    )
    order_id_partner_id = fields.Many2one(
        string="Sale Order Customer", comodel_name="res.partner", related="order_id.partner_id"
    )

    def _get_default_template(self):  # TODO(loti): should this really be an override?
        default_template = super()._get_default_template()
        if not default_template:
            default_template = self.env.ref(
                "loyalty.mail_template_loyalty_card", raise_if_not_found=False
            )
        return default_template

    def _mail_get_partner_fields(self, introspect_fields=False):
        return super()._mail_get_partner_fields(introspect_fields=introspect_fields) + [
            "order_id_partner_id"
        ]

    def _get_mail_author(self):
        # Default author is the order's salesperson if available, else the order's company.
        if not self.order_id or self.order_id.sudo().company_id not in self.env.companies:
            return super()._get_mail_author()
        self.ensure_one()
        return (self.order_id.user_id or self.order_id.company_id).partner_id

    def _get_signature(self):
        return self.order_id.user_id.signature or super()._get_signature()

    def _compute_use_count(self):
        super()._compute_use_count()
        read_group_res = self.env["sale.order.line"]._read_group(
            [("coupon_id", "in", self.ids)], ["coupon_id"], ["__count"]
        )
        # NOTE(claude): this dict-then-map-back pattern is the standard idiom for aggregating a
        # _read_group result per record of a recordset - didn't find a way to avoid it here.
        count_per_coupon = {coupon.id: count for coupon, count in read_group_res}
        for card in self:
            card.use_count += count_per_coupon.get(card.id, 0)

    def _has_source_order(self):
        return super()._has_source_order() or bool(self.order_id)

    def action_archive(self):
        self.env["sale.order.coupon.points"].sudo().search([
            ("coupon_id", "in", self.ids),
            ("order_id.state", "=", "draft"),
        ]).unlink()
        return super().action_archive()
