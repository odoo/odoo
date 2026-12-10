# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class LoyaltyRule(models.Model):
    _inherit = "loyalty.rule"

    website_id = fields.Many2one(related="program_id.website_id", store=True)

    @api.constrains("code", "website_id", "active")
    def _constrains_code(self):
        # Programs with the same code are allowed to coexist as long
        # as they are not both accessible from a website.
        with_code = self.filtered(lambda r: r.mode == "with_code" and r.active)
        mapped_codes = with_code.mapped("code")
        other_rules = self.env["loyalty.rule"].search([
            ("website_id", "in", [False] + [w.id for w in self.website_id]),
            ("mode", "=", "with_code"),
            ("code", "in", mapped_codes),
            ("id", "not in", with_code.ids),
            ("active", "=", True),
        ])
        # FIX: `website_id.id` gives a consistently-typed int/False value for every rule, whether
        # it comes from `other_rules` (a search) or `with_code` (already in `self`). The previous
        # implementation compared a `search_read` (id, display_name) tuple against a `website_id`
        # recordset, which are never equal, so a conflict was only ever detected via a shared
        # "global" sentinel - which happened to give the right answer for a single rule being
        # unarchived, but incorrectly flagged a conflict when *batch*-unarchiving same-code rules
        # on two different websites (which should be allowed to coexist).
        website_ids_per_code = defaultdict(list)
        for rule in other_rules | with_code:
            website_ids_per_code[rule.code].append(rule.website_id.id)
        for website_ids in website_ids_per_code.values():
            # A code is only a conflict if two rules would both be reachable from the same
            # website: either they share the exact same website, or at least one of them has no
            # website restriction at all (reachable from every website).
            if len(website_ids) > 1 and (
                False in website_ids or len(set(website_ids)) != len(website_ids)
            ):
                raise ValidationError(self.env._("The promo code must be unique."))
        # Prevent coupons and programs from sharing a code
        if self.env["loyalty.card"].search_count([
            ("code", "in", mapped_codes),
            ("active", "=", True),
        ]):
            raise ValidationError(self.env._("A coupon with the same code was found."))
