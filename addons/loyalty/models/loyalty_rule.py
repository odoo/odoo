# Part of Odoo. See LICENSE file for full copyright and licensing details.

import ast

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class LoyaltyRule(models.Model):
    _name = "loyalty.rule"
    _description = "Loyalty Rule"

    @api.model
    def default_get(self, fields):
        # Try to copy the values of the program types default's
        result = super().default_get(fields)
        if "program_type" in self.env.context:
            program_type = self.env.context["program_type"]
            program_default_values = self.env["loyalty.program"]._program_type_default_values()
            if (
                program_type in program_default_values
                and len(program_default_values[program_type]["rule_ids"]) == 2
                and isinstance(program_default_values[program_type]["rule_ids"][1][2], dict)
            ):
                result.update({
                    k: v
                    for k, v in program_default_values[program_type]["rule_ids"][1][2].items()
                    if k in fields
                })
        return result

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        default = dict(default or {})
        for line, vals in zip(self, vals_list):
            if "code" not in default and line.code:
                vals["code"] = self.env._("%s (copy)", line.code)
        return vals_list

    def _get_reward_point_mode_selection(self):
        # The value is provided in the loyalty program's view since we may not have a program_id yet
        #  and makes sure to display the currency related to the program instead of the company's.
        symbol = self.env.context.get("currency_symbol", self.env.company.currency_id.symbol)
        return [
            ("order", self.env._("per order")),
            ("money", self.env._("per %s spent", symbol)),
            ("unit", self.env._("per unit paid")),
        ]

    active = fields.Boolean(default=True)
    program_id = fields.Many2one(
        comodel_name="loyalty.program", ondelete="cascade", required=True, index=True
    )
    program_type = fields.Selection(related="program_id.program_type")
    # Stored for security rules
    company_id = fields.Many2one(related="program_id.company_id", store=True)
    currency_id = fields.Many2one(related="program_id.currency_id")

    # Only for dev mode
    # NOTE(claude): investigated, not actually useless - see loyalty.reward.user_has_debug for
    # why (used in views combined with `program_type` in a single `invisible` expression, which
    # can't call `self.env.user.has_group()` directly since it's evaluated client-side).
    user_has_debug = fields.Boolean(compute="_compute_user_has_debug")
    product_domain = fields.Char(default="[]")

    product_ids = fields.Many2many(string="Products", comodel_name="product.product")
    product_category_id = fields.Many2one(
        string="Category", comodel_name="product.category", check_company=True
    )
    product_tag_id = fields.Many2one(string="Product Tag", comodel_name="product.tag")

    reward_point_amount = fields.Float(string="Reward", default=1)
    reward_point_split = fields.Boolean(
        string="Split per unit",
        help="Whether to separate reward coupons per matched unit, only applies to 'future'"
        " programs and trigger mode per money spent or unit paid.",
        default=False,
    )
    reward_point_name = fields.Char(related="program_id.portal_point_name", readonly=True)
    reward_point_mode = fields.Selection(
        selection=_get_reward_point_mode_selection, required=True, default="order"
    )

    minimum_qty = fields.Integer(string="Minimum Quantity", default=1)
    minimum_amount = fields.Monetary(string="Minimum Purchase")
    minimum_amount_tax_mode = fields.Selection(
        selection=[("incl", "tax included"), ("excl", "tax excluded")],
        required=True,
        default="incl",
    )

    mode = fields.Selection(
        string="Application",
        selection=[("auto", "Automatic"), ("with_code", "With a promotion code")],
        compute="_compute_mode",
        store=True,
        readonly=False,
    )
    code = fields.Char(string="Discount code", compute="_compute_code", store=True, readonly=False)

    _reward_point_amount_positive = models.Constraint(
        "CHECK (reward_point_amount > 0)", "Rule points reward must be strictly positive."
    )

    @api.constrains("reward_point_split")
    def _constraint_trigger_multi(self):
        """Prevent setting trigger multi in case of nominative programs, it does not make sense to
        allow this.
        """
        for rule in self:
            if rule.reward_point_split:
                if rule.program_type in ["loyalty", "ewallet"]:
                    raise ValidationError(
                        rule.env._(
                            "Split per unit is not allowed for Loyalty and eWallet programs."
                        )
                    )
                if rule.reward_point_mode == "order" or rule.program_id.applies_on != "future":
                    raise ValidationError(
                        rule.env._(
                            "Split per unit is only allowed for rules that award points per"
                            " money spent or per unit paid, and programs that apply on"
                            " future orders."
                        )
                    )

    @api.constrains("code", "active")
    def _constrains_code_unique(self):
        mapped_codes = self.filtered(lambda r: r.code and r.active).mapped("code")
        # Program code must be unique
        if len(mapped_codes) != len(set(mapped_codes)) or self.env["loyalty.rule"].search_count([
            ("mode", "=", "with_code"),
            ("code", "in", mapped_codes),
            ("id", "not in", self.ids),
            ("active", "=", True),
        ]):
            raise ValidationError(self.env._("The promo code must be unique."))

    @api.constrains("code", "active")
    def _constrains_code_no_coupon_collision(self):
        # Prevent coupons and programs from sharing a code
        mapped_codes = self.filtered(lambda r: r.code and r.active).mapped("code")
        if self.env["loyalty.card"].search_count([
            ("code", "in", mapped_codes),
            ("active", "=", True),
        ]):
            # TODO(loti): why can both rules and loyalty cards have codes?
            # Rules -> to trigger the rule so you can get points and earn a reward (only discount
            # codes). I.e. to "earn" points from a program
            # Cards -> to "use" the card (could be any kind of card. Loyalty, eWallet, Gift Card,
            # coupon, etc.). I.e. to "spend" points from a program (and also earn them for
            # loyalty cards?)
            raise ValidationError(self.env._("A coupon with the same code was found."))

    @api.depends("mode")
    def _compute_code(self):
        # Reset code when mode is set to auto
        for rule in self:
            if rule.mode == "auto":
                rule.code = False

    @api.depends("code")
    def _compute_mode(self):
        for rule in self:
            if rule.code:
                rule.mode = "with_code"
            else:
                rule.mode = "auto"

    @api.depends_context("uid")
    @api.depends("mode")
    def _compute_user_has_debug(self):
        self.user_has_debug = self.env.user.has_group("base.group_no_one")

    def _get_valid_product_domain(self):
        self.ensure_one()
        constrains = []
        if self.product_ids:
            constrains.append([("id", "in", self.product_ids.ids)])
        if self.product_category_id:
            constrains.append([("categ_id", "child_of", self.product_category_id.id)])
        if self.product_tag_id:
            constrains.append([("all_product_tag_ids", "in", self.product_tag_id.id)])
        domain = Domain.OR(constrains) if constrains else Domain.TRUE
        if self.product_domain and self.product_domain != "[]":
            domain &= Domain(ast.literal_eval(self.product_domain))
        return domain

    def _compute_amount(self, currency_to):
        self.ensure_one()
        return self.currency_id._convert(
            self.minimum_amount, currency_to, self.company_id or self.env.company
        )
