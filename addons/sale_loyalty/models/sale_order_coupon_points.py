# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class SaleOrderCouponPoints(models.Model):
    """The points a draft order would add to a coupon, on top of its own stored balance.

    This is a many-to-many-with-data relationship (same shape as sale.order.line between
    sale.order and product.product): a single loyalty.card can be referenced by several
    concurrent draft orders at once, each needing its own independent pending-points value, so
    `points` can't collapse into a field on either loyalty.card or sale.order. It also covers a
    lifecycle stage loyalty.history doesn't: history rows are only created once an order is
    confirmed (`state == "sale"`), so for any draft order this is the only place tracking its
    not-yet-confirmed point delta.
    """

    _name = "sale.order.coupon.points"
    _description = "Sale Order Coupon Points - Keeps track of how a sale order impacts a coupon"

    order_id = fields.Many2one(
        comodel_name="sale.order", ondelete="cascade", required=True, index=True
    )
    coupon_id = fields.Many2one(comodel_name="loyalty.card", ondelete="cascade", required=True)
    points = fields.Float(required=True)

    _order_coupon_unique = models.Constraint(
        "UNIQUE (order_id, coupon_id)", "The coupon points entry already exists."
    )
