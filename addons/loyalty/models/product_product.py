# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain


class ProductProduct(models.Model):
    _inherit = "product.product"

    def write(self, vals):
        if not vals.get("active", True) and any(product.active for product in self):
            # Prevent archiving products used for giving rewards. This only covers discount
            # products (discount_line_product_id/discount_product_ids): a product set as
            # reward_product_id/referenced via reward_product_tag_id for a "Free Product" reward
            # is intentionally NOT blocked here, since there's no equivalent fallback for discount
            # products if their underlying product disappears, unlike free-product rewards whose
            # claimability already gracefully degrades when their product goes inactive (see
            # `sale.order._get_claimable_rewards()`).
            rewards = (
                self
                .env["loyalty.reward"]
                .sudo()
                .search(
                    Domain.AND([
                        [("active", "=", True)],
                        Domain.OR([
                            [("discount_line_product_id", "in", self.ids)],
                            [("discount_product_ids", "in", self.ids)],
                        ]),
                    ]),
                    limit=1,
                )
            )
            if rewards:
                raise ValidationError(
                    self.env._(
                        "This product may not be archived. It is being used for an active promotion"
                        " program."
                    )
                )
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_loyalty_products(self):
        default_loyalty_products = [
            self.env.ref("loyalty.gift_card_product_50", False),
            self.env.ref("loyalty.ewallet_product_50", False),
        ]
        for product in self.filtered(lambda p: p in default_loyalty_products):
            raise UserError(
                product.env._(
                    "You cannot delete %(name)s as it is used in 'Coupons & Loyalty'."
                    " Please archive it instead.",
                    name=product.with_context(display_default_code=False).display_name,
                )
            )
