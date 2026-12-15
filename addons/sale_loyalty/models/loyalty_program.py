# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class LoyaltyProgram(models.Model):
    _inherit = "loyalty.program"

    order_count = fields.Integer(compute="_compute_order_count")
    sale_ok = fields.Boolean(string="Sales", default=True)

    def _compute_order_count(self):
        # An order should count only once PER program but may appear in multiple programs
        read_group_res = self.env["sale.order.line"]._read_group(
            domain=[("reward_id", "in", self.reward_ids.ids)],
            groupby=["order_id"],
            aggregates=["reward_id:array_agg"],
        )
        for program in self:  # TODO(loti): ugly and unclear. Find a better way.
            program_reward_ids = program.reward_ids.ids
            program.order_count = sum(
                any(id_ in reward_ids for id_ in program_reward_ids)
                for __, reward_ids in read_group_res
            )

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
            elif not domain and rule.program_type != "gift_card":
                # TODO(loti): why not gift card? (see
                # https://www.odoo.com/odoo/project.task/3415384) Probably also true for eWallet,
                # but fixed in sale/SO model (fix in SO seems nicer)
                rule_products[rule] = products
            else:
                continue
        return rule_products
