# Part of Odoo. See LICENSE file for full copyright and licensing details.

from uuid import uuid4

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)


class LoyaltyProgram(models.Model):
    _name = "loyalty.program"
    _description = "Loyalty Program"
    _order = "sequence"
    _rec_name = "name"

    @api.model
    def default_get(self, fields):
        defaults = super().default_get(fields)
        program_type = defaults.get("program_type")
        if program_type:
            program_default_values = self._program_type_default_values()
            if program_type in program_default_values:
                default_values = program_default_values[program_type]
                defaults.update({k: v for k, v in default_values.items() if k in fields})
        return defaults

    name = fields.Char(string="Program Name", translate=True, required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(copy=False)
    company_id = fields.Many2one(
        string="Company", comodel_name="res.company", default=lambda self: self.env.company
    )
    currency_id = fields.Many2one(
        string="Currency",
        comodel_name="res.currency",
        compute="_compute_currency_id",
        precompute=True,
        store=True,
        readonly=False,
        required=True,
        index=True,
    )
    currency_symbol = fields.Char(related="currency_id.symbol")
    pricelist_ids = fields.Many2many(
        string="Pricelist",
        help="This program is specific to this pricelist set.",
        comodel_name="product.pricelist",
        ui_domain="[('currency_id', '=', currency_id)]",
    )

    total_order_count = fields.Integer(
        string="Total Order Count", compute="_compute_total_order_count"
    )

    rule_ids = fields.One2many(
        string="Conditional rules",
        comodel_name="loyalty.rule",
        inverse_name="program_id",
        compute="_compute_from_program_type",
        store=True,
        readonly=False,
        copy=True,
    )
    reward_ids = fields.One2many(
        string="Rewards",
        comodel_name="loyalty.reward",
        inverse_name="program_id",
        compute="_compute_from_program_type",
        store=True,
        readonly=False,
        copy=True,
    )
    communication_plan_ids = fields.One2many(
        comodel_name="loyalty.mail",
        inverse_name="program_id",
        compute="_compute_from_program_type",
        store=True,
        readonly=False,
        copy=True,
    )

    # These fields are used for the simplified view of gift_card and ewallet
    mail_template_id = fields.Many2one(
        string="Email template",
        comodel_name="mail.template",
        compute="_compute_mail_template_id",
        inverse="_inverse_mail_template_id",
        readonly=False,
    )
    trigger_product_ids = fields.Many2many(related="rule_ids.product_ids", readonly=False)

    coupon_ids = fields.One2many(comodel_name="loyalty.card", inverse_name="program_id")
    coupon_count = fields.Integer(compute="_compute_coupon_count")
    coupon_count_display = fields.Char(string="Items", compute="_compute_coupon_count_display")

    program_type = fields.Selection(
        selection=[
            ("coupons", "Coupons"),
            ("gift_card", "Gift Card"),
            ("loyalty", "Loyalty Cards"),
            ("promotion", "Promotions"),
            ("ewallet", "eWallet"),
            ("promo_code", "Discount Code"),
            ("buy_x_get_y", "Buy X Get Y"),
            ("next_order_coupons", "Next Order Coupons"),
        ],
        required=True,
        default="promotion",
    )
    # NOTE: investigated whether this should be a separate model for gift_card/ewallet instead of
    # a field. Against: of this model's ~27 fields, only `payment_program_discount_product_id` is
    # gift_card/ewallet-specific - a split would duplicate most of the schema. The split is
    # already cleanly expressed via `is_payment_program`, which is the established discriminator
    # used throughout sale_loyalty/pos_loyalty (Python and JS alike). `program_type` itself is
    # also a genuine runtime field, not just a creation-time initializer: it's read well past
    # creation (point/reward computation, view visibility) and locked (`readonly="coupon_count !=
    # 0"`) once a program has real coupons, which wouldn't make sense for a one-shot input.
    #
    # One real gap found, deliberately left unaddressed for now: coupon/card creation in
    # `_update_applied_programs` doesn't condition on program_type, so a one-shot,
    # non-nominative "promotion" program still gets a real `loyalty.card` row created to hold its
    # single point entry. That card is only deleted if the program later becomes inapplicable
    # again; if it stays applied, it persists indefinitely as a per-order artifact that's never
    # shown to anyone and never reused - unlike an actual reusable gift card/ewallet/loyalty card.
    date_from = fields.Date(
        string="Start Date",
        help="The start date is included in the validity period of this program",
    )
    date_to = fields.Date(
        string="End date", help="The end date is included in the validity period of this program"
    )
    limit_usage = fields.Boolean(string="Limit Usage")
    max_usage = fields.Integer()
    once_per_user = fields.Boolean(string="Once per user")
    partner_ids = fields.Many2many(string="Used by", comodel_name="res.partner")
    # Dictates when the points can be used:
    # current: if the order gives enough points on that order, the reward may directly be claimed,
    #     points lost otherwise.
    # future: if the order gives enough points on that order, a coupon is generated for a next
    #     order.
    # both: points are accumulated on the coupon to claim rewards, the reward may directly be
    #     claimed.
    applies_on = fields.Selection(
        selection=[
            ("current", "Current order"),
            ("future", "Future orders"),
            ("both", "Current & Future orders"),
        ],
        compute="_compute_from_program_type",
        store=True,
        readonly=False,
        required=True,
        default="current",
    )
    trigger = fields.Selection(
        help="""
        Automatic: Customers will be eligible for a reward automatically in their cart.
        Use a code: Customers will be eligible for a reward if they enter a code.
        """,
        selection=[("auto", "Automatic"), ("with_code", "Use a code")],
        compute="_compute_from_program_type",
        store=True,
        readonly=False,
    )
    portal_visible = fields.Boolean(
        help="""
        Show in web portal, PoS customer ticket, eCommerce checkout, the number of points available
         and used by reward.
        """,
        default=False,
    )
    portal_point_name = fields.Char(
        translate=True,
        compute="_compute_portal_point_name",
        store=True,
        readonly=False,
        default="Points",
    )
    expire_after = fields.Integer()
    is_nominative = fields.Boolean(compute="_compute_is_nominative")
    is_payment_program = fields.Boolean(compute="_compute_is_payment_program")

    payment_program_discount_product_id = fields.Many2one(
        string="Discount Product",
        help="Product used in the sales order to apply the discount.",
        comodel_name="product.product",
        compute="_compute_payment_program_discount_product_id",
        readonly=True,
    )

    # Technical field used for a label
    available_on = fields.Boolean(
        string="Available On",
        help="Manage where your program should be available for use.",
        store=False,
    )

    _check_max_usage = models.Constraint(
        "CHECK (limit_usage = False OR max_usage > 0)",
        "Max usage must be strictly positive if a limit is used.",
    )
    _check_expire_after = models.Constraint(
        "CHECK (expire_after >= 0)", "The points validity cannot be negative."
    )

    @api.constrains("currency_id", "pricelist_ids")
    def _check_pricelist_currency(self):
        if any(
            pricelist.currency_id != program.currency_id
            for program in self
            for pricelist in program.pricelist_ids
        ):
            raise UserError(
                self.env._(
                    "The loyalty program's currency must be the same as all its pricelists'"
                    " currencies."
                )
            )

    @api.constrains("date_from", "date_to")
    def _check_date_from_date_to(self):
        if any(p.date_to and p.date_from and p.date_from > p.date_to for p in self):
            raise UserError(
                self.env._(
                    "The validity period's start date must be anterior or equal to its end date."
                )
            )

    @api.constrains("reward_ids")
    def _constrains_reward_ids(self):
        if self.env.context.get("loyalty_skip_reward_check"):
            return
        if any(not program.reward_ids for program in self):
            raise ValidationError(self.env._("A program must have at least one reward."))

    @api.constrains("program_type", "applies_on")
    def _check_applies_on_both(self):
        if any(p.applies_on == "both" and p.program_type != "loyalty" for p in self):
            raise ValidationError(
                self.env._(
                    "Points may only be used on both current and future orders for Loyalty"
                    " Cards programs."
                )
            )

    def _compute_total_order_count(self):
        self.total_order_count = 0

    @api.depends("coupon_count", "program_type")
    def _compute_coupon_count_display(self):
        program_items_name = self._program_items_name()
        for program in self:
            program.coupon_count_display = "%i %s" % (
                program.coupon_count or 0,
                program_items_name[program.program_type] or "",
            )

    @api.depends("communication_plan_ids.mail_template_id")
    def _compute_mail_template_id(self):
        for program in self:
            program.mail_template_id = program.communication_plan_ids.mail_template_id[:1]

    def _inverse_mail_template_id(self):
        for program in self:
            if not program.is_payment_program:
                continue
            if not program.mail_template_id:
                program.communication_plan_ids = [Command.clear()]
            elif not program.communication_plan_ids:
                program.communication_plan_ids = self.env["loyalty.mail"].create({
                    "program_id": program.id,
                    "trigger": "create",
                    "mail_template_id": program.mail_template_id.id,
                })
            else:
                program.communication_plan_ids.write({
                    "trigger": "create",
                    "mail_template_id": program.mail_template_id.id,
                })

    @api.depends("company_id")
    def _compute_currency_id(self):
        for program in self:
            program.currency_id = program.company_id.currency_id or program.currency_id

    @api.depends("coupon_ids")
    def _compute_coupon_count(self):
        read_group_data = self.env["loyalty.card"]._read_group(
            domain=[("program_id", "in", self.ids)], groupby=["program_id"], aggregates=["__count"]
        )
        count_per_program = {program.id: count for program, count in read_group_data}
        for program in self:
            program.coupon_count = count_per_program.get(program.id, 0)

    @api.depends("program_type", "applies_on")
    def _compute_is_nominative(self):
        for program in self:
            # eWallets and loyalty cards are tied to a specific customer, unless restricted to
            # the current order only. `_check_applies_on_both` guarantees no other program type
            # can apply on both current and future orders, so this covers every case.
            program.is_nominative = (
                program.program_type in ("ewallet", "loyalty") and program.applies_on != "current"
            )

    @api.depends("program_type")
    def _compute_is_payment_program(self):
        for program in self:
            program.is_payment_program = program.program_type in ("gift_card", "ewallet")

    @api.depends("reward_ids.discount_line_product_id")
    def _compute_payment_program_discount_product_id(self):
        for program in self:
            if program.is_payment_program:
                program.payment_program_discount_product_id = program.reward_ids[
                    :1
                ].discount_line_product_id
            else:
                program.payment_program_discount_product_id = False

    @api.model
    def _program_items_name(self):
        return {
            "coupons": _lt("Coupons"),
            "promotion": _lt("Promos"),
            "gift_card": _lt("Gift Cards"),
            "loyalty": _lt("Loyalty Cards"),
            "ewallet": _lt("eWallets"),
            "promo_code": _lt("Discounts"),
            "buy_x_get_y": _lt("Promos"),
            "next_order_coupons": _lt("Coupons"),
        }

    @api.model
    def _program_type_default_values(self):
        # All values to change when program_type changes
        # NOTE: any field used in `rule_ids`, `reward_ids` and `communication_plan_ids` MUST be
        # present in the kanban view for it to work properly.
        first_sale_product = self.env["product.product"].search(
            [("company_id", "in", [False, self.env.company.id]), ("sale_ok", "=", True)], limit=1
        )
        loyalty_card_mail_template = (
            self.env.ref("loyalty.mail_template_loyalty_card", raise_if_not_found=False)
            or self.env["mail.template"]
        )
        return {
            "coupons": {
                "applies_on": "current",
                "trigger": "with_code",
                "portal_visible": False,
                "portal_point_name": self.env._("Coupon point(s)"),
                "rule_ids": [Command.clear()],
                "reward_ids": [
                    Command.clear(),
                    Command.create({"required_points": 1, "discount": 10}),
                ],
                "communication_plan_ids": [
                    Command.clear(),
                    Command.create({
                        "trigger": "create",
                        "mail_template_id": loyalty_card_mail_template.id,
                    }),
                ],
            },
            "promotion": {
                "applies_on": "current",
                "trigger": "auto",
                "portal_visible": False,
                "portal_point_name": self.env._("Promo point(s)"),
                "rule_ids": [
                    Command.clear(),
                    Command.create({
                        "reward_point_amount": 1,
                        "reward_point_mode": "order",
                        "minimum_amount": 50,
                        "minimum_qty": 0,
                    }),
                ],
                "reward_ids": [
                    Command.clear(),
                    Command.create({"required_points": 1, "discount": 10}),
                ],
                "communication_plan_ids": [Command.clear()],
            },
            "gift_card": {
                "applies_on": "future",
                "trigger": "auto",
                "portal_visible": True,
                "portal_point_name": self.env.company.currency_id.symbol,
                "rule_ids": [
                    Command.clear(),
                    Command.create({
                        "reward_point_amount": 1,
                        "reward_point_mode": "money",
                        "reward_point_split": True,
                        "product_ids": self.env.ref(
                            "loyalty.gift_card_product_50", raise_if_not_found=False
                        ),
                        "minimum_qty": 0,
                    }),
                ],
                "reward_ids": [
                    Command.clear(),
                    Command.create({
                        "reward_type": "discount",
                        "discount_mode": "per_point",
                        "discount": 1,
                        "discount_applicability": "order",
                        "required_points": 1,
                        "description": self.env._("Gift Card"),
                    }),
                ],
                "communication_plan_ids": [
                    Command.clear(),
                    Command.create({
                        "trigger": "create",
                        "mail_template_id": (
                            self.env.ref(
                                "loyalty.mail_template_gift_card", raise_if_not_found=False
                            )
                            or self.env["mail.template"]
                        ).id,
                    }),
                ],
            },
            "loyalty": {
                "applies_on": "future",
                "trigger": "auto",
                "portal_visible": True,
                "portal_point_name": self.env._("Loyalty point(s)"),
                "rule_ids": [Command.clear(), Command.create({"reward_point_mode": "money"})],
                "reward_ids": [
                    Command.clear(),
                    Command.create({"discount": 5, "required_points": 200}),
                ],
                "communication_plan_ids": [Command.clear()],
            },
            "ewallet": {
                "trigger": "auto",
                "applies_on": "future",
                "portal_visible": True,
                "portal_point_name": self.env.company.currency_id.symbol,
                "rule_ids": [
                    Command.clear(),
                    Command.create({
                        "reward_point_amount": "1",
                        "reward_point_mode": "money",
                        "reward_point_split": False,
                        "product_ids": self.env.ref(
                            "loyalty.ewallet_product_50", raise_if_not_found=False
                        ),
                    }),
                ],
                "reward_ids": [
                    Command.clear(),
                    Command.create({
                        "reward_type": "discount",
                        "discount_mode": "per_point",
                        "discount": 1,
                        "discount_applicability": "order",
                        "required_points": 1,
                        "description": self.env._("eWallet"),
                    }),
                ],
                "communication_plan_ids": [Command.clear()],
            },
            "promo_code": {
                "applies_on": "current",
                "trigger": "with_code",
                "portal_visible": False,
                "portal_point_name": self.env._("Discount point(s)"),
                "rule_ids": [
                    Command.clear(),
                    Command.create({
                        "mode": "with_code",
                        # TODO(claude): only 4 hex chars of entropy (~65536 combinations) for
                        # something explicitly meant to avoid a unique-constraint collision. Rule
                        # codes share a global uniqueness namespace with loyalty card codes too
                        # (see loyalty.rule._constrains_code_no_coupon_collision), so the
                        # collision surface is bigger than just other promo_code programs.
                        "code": "PROMO_CODE_"
                        + str(uuid4())[:4],  # We should try not to trigger any unicity constraint
                        "minimum_qty": 0,
                    }),
                ],
                "reward_ids": [
                    Command.clear(),
                    Command.create({
                        "discount_applicability": "order",
                        "discount_mode": "percent",
                        "discount": 10,
                    }),
                ],
                "communication_plan_ids": [Command.clear()],
            },
            "buy_x_get_y": {
                "applies_on": "current",
                "trigger": "auto",
                "portal_visible": False,
                "portal_point_name": self.env._("Credit(s)"),
                "rule_ids": [
                    Command.clear(),
                    Command.create({
                        "reward_point_mode": "unit",
                        "product_ids": first_sale_product,
                        "minimum_qty": 2,
                    }),
                ],
                "reward_ids": [
                    Command.clear(),
                    Command.create({
                        "reward_type": "product",
                        "reward_product_id": first_sale_product.id,
                        "required_points": 2,
                    }),
                ],
                "communication_plan_ids": [Command.clear()],
            },
            "next_order_coupons": {
                "applies_on": "future",
                "trigger": "auto",
                "portal_visible": True,
                "portal_point_name": self.env._("Coupon point(s)"),
                "rule_ids": [
                    Command.clear(),
                    Command.create({"minimum_amount": 100, "minimum_qty": 0}),
                ],
                "reward_ids": [
                    Command.clear(),
                    Command.create({
                        "reward_type": "discount",
                        "discount_mode": "percent",
                        "discount": 15,
                        "discount_applicability": "order",
                    }),
                ],
                "communication_plan_ids": [
                    Command.clear(),
                    Command.create({
                        "trigger": "create",
                        "mail_template_id": loyalty_card_mail_template.id,
                    }),
                ],
            },
        }

    @api.depends("program_type")
    def _compute_from_program_type(self):
        program_type_defaults = self._program_type_default_values()
        for program_type, programs in self.grouped("program_type").items():
            if program_type in program_type_defaults:
                # this enables to clear reward_ids
                programs.with_context(loyalty_skip_reward_check=True).update(
                    program_type_defaults[program_type]
                )

    @api.depends("currency_id", "is_payment_program")
    def _compute_portal_point_name(self):
        for program in self:
            if not program.is_payment_program:
                continue
            program.portal_point_name = program.currency_id.symbol or ""

    def action_open_loyalty_cards(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("loyalty.loyalty_card_action")
        action["name"] = self._program_items_name()[self.program_type]
        action["display_name"] = action["name"]
        action["context"] = {
            "program_type": self.program_type,
            "program_item_name": self._program_items_name()[self.program_type],
            "default_program_id": self.id,
            # For the wizard
            "default_mode": (self.program_type == "ewallet" and "selected") or "anonymous",
        }
        return action

    @api.ondelete(at_uninstall=False)
    def _unlink_except_active(self):
        if any(program.active for program in self):
            raise UserError(self.env._("You can not delete a program in an active state"))

    def write(self, vals):
        # There is an issue when we change the program type, since we clear the rewards and create
        # new ones. The ORM actually does it in this order upon writing, triggering the constraint
        # before creating the new rewards. However, we can check that the result of reward_ids would
        # actually be empty or not, and if not, skip the constraint.
        if "reward_ids" in vals and self._fields["reward_ids"].convert_to_cache(
            vals["reward_ids"], self.browse()
        ):
            records = self.with_context(loyalty_skip_reward_check=True)
            # We need add the program type to the context to avoid getting the default value
            # ('discount') for reward type when calling the `default_get` method of
            # `loyalty.reward`.
            if "program_type" in vals:
                res = super(
                    LoyaltyProgram, records.with_context(program_type=vals["program_type"])
                ).write(vals)
            else:
                for program in records:
                    super(
                        LoyaltyProgram, program.with_context(program_type=program.program_type)
                    ).write(vals)
                res = True
        else:
            res = super().write(vals)

        # Propagate active state to children
        if "active" in vals:
            for program in self.with_context(active_test=False):
                program.rule_ids.active = program.active
                program.reward_ids.active = program.active
                program.communication_plan_ids.active = program.active
                program.reward_ids.discount_line_product_id.active = program.active

        return res

    def create_from_template(self, template_id):
        """Create the program from the given template id (see `_get_template_values`). Called on
        an empty recordset by the loyalty help view (see `loyalty_program_view_help`).

        Returns an action leading to that new record.
        """
        template_values = self._get_template_values()
        if template_id not in template_values:
            return False
        program = self.create(template_values[template_id])
        action = {}
        if self.env.context.get("menu_type") == "gift_ewallet":
            action = self.env["ir.actions.act_window"]._for_xml_id(
                "loyalty.loyalty_program_gift_ewallet_action"
            )
            action["views"] = [[False, "form"]]
        else:
            action = self.env["ir.actions.act_window"]._for_xml_id(
                "loyalty.loyalty_program_discount_loyalty_action"
            )
            view_id = self.env.ref("loyalty.loyalty_program_view_form").id
            action["views"] = [[view_id, "form"]]
        action["view_mode"] = "form"
        action["res_id"] = program.id
        return action

    @api.model
    def _get_template_values(self):
        """Return the values to create a program using the template keys defined above."""
        program_type_defaults = self._program_type_default_values()
        # For programs that require a product get the first sellable.
        product = self.env["product.product"].search([("sale_ok", "=", True)], limit=1)
        return {
            "gift_card": {
                "name": self.env._("Gift Card"),
                "program_type": "gift_card",
                **program_type_defaults["gift_card"],
            },
            "ewallet": {
                "name": self.env._("eWallet"),
                "program_type": "ewallet",
                **program_type_defaults["ewallet"],
            },
            "loyalty": {
                "name": self.env._("Loyalty Cards"),
                "program_type": "loyalty",
                **program_type_defaults["loyalty"],
            },
            "coupons": {
                "name": self.env._("Coupons"),
                "program_type": "coupons",
                **program_type_defaults["coupons"],
            },
            "promotion": {
                "name": self.env._("Promotional Program"),
                "program_type": "promotion",
                **program_type_defaults["promotion"],
            },
            "promo_code": {
                "name": self.env._("Discount code"),
                "program_type": "promo_code",
                **program_type_defaults["promo_code"],
            },
            "buy_x_get_y": {
                "name": self.env._("2+1 Free"),
                "program_type": "buy_x_get_y",
                **program_type_defaults["buy_x_get_y"],
            },
            "next_order_coupons": {
                "name": self.env._("Next Order Coupons"),
                "program_type": "next_order_coupons",
                **program_type_defaults["next_order_coupons"],
            },
            "fidelity": {
                "name": self.env._("Reward Cards"),
                "program_type": "loyalty",
                "applies_on": "both",
                "trigger": "auto",
                "rule_ids": [Command.create({"reward_point_mode": "unit", "product_ids": product})],
                "reward_ids": [
                    Command.create({
                        "discount_mode": "per_order",
                        "required_points": 11,
                        "discount_applicability": "specific",
                        "discount_product_ids": product,
                        "discount": 10,
                    })
                ],
            },
        }

    @api.model_create_multi
    def create(self, vals_list):
        """`trigger_product_ids` will overwrite product ids defined in a loyalty rule in certain
        instances. Thus, it should be explicitly removed from an incoming vals dict unless, of
        course, it was actually a visible field.
        """
        for vals in vals_list:
            if "trigger_product_ids" in vals and vals.get("program_type") not in [
                "gift_card",
                "ewallet",
            ]:
                del vals["trigger_product_ids"]

        return super().create(vals_list)
