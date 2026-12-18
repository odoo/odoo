# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class LoyaltyProgram(models.Model):
    _inherit = "loyalty.program"

    order_count = fields.Integer(compute="_compute_order_count")
    sale_ok = fields.Boolean(string="Sales", default=True)

    def _compute_order_count(self):
        # An order should count only once PER program but may appear in multiple programs
        order_count_per_program = dict(
            self.env["sale.order.line"]._read_group(
                domain=[("reward_id.program_id", "in", self.ids)],
                groupby=["reward_id.program_id"],
                aggregates=["order_id:count_distinct"],
            )
        )
        for program in self:
            program.order_count = order_count_per_program.get(program, 0)

    def _compute_total_order_count(self):
        super()._compute_total_order_count()
        for program in self:
            program.total_order_count += program.order_count

    def _get_valid_products(self, products):
        """Return a dict containing the products that match per rule of the program."""
        rule_products = {}
        for rule in self.rule_ids:
            domain = rule._get_valid_product_domain()
            if domain:
                rule_products[rule] = products.filtered_domain(domain)
            elif not domain and not rule.program_id.is_payment_program:
                # A gift_card/ewallet rule with no product restriction must never match: that
                # would let it earn points (i.e. credit its card) on any purchase.
                rule_products[rule] = products
            else:
                continue
        return rule_products
