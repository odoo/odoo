# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class LoyaltyGenerateWizard(models.TransientModel):
    _name = "loyalty.generate.wizard"
    _description = "Generate Coupons"

    program_id = fields.Many2one(
        "loyalty.program",
        required=True,
        default=lambda self: (
            self.env.context.get("active_id", False)
            or self.env.context.get("default_program_id", False)
        ),
    )
    program_type = fields.Selection(related="program_id.program_type")

    mode = fields.Selection(
        [("anonymous", "Anonymous Customers"), ("selected", "Selected Customers")],
        string="Mode",
        compute="_compute_mode",
        readonly=False,
        store=True,
        precompute=True,
        required=True,
    )

    customer_ids = fields.Many2many("res.partner", string="Customers")

    coupon_qty = fields.Integer(
        string="Generate", compute="_compute_coupon_qty", readonly=False, store=True
    )
    points_granted = fields.Float(
        string="Value",
        compute="_compute_points_granted",
        readonly=False,
        store=True,
        precompute=True,
        required=True,
    )
    points_name = fields.Char(related="program_id.portal_point_name", readonly=True)
    valid_until = fields.Date(string="Expiration")
    will_send_mail = fields.Boolean(compute="_compute_will_send_mail")
    description = fields.Text(string="Reason")

    def _get_partners(self):
        self.ensure_one()
        if self.mode != "selected":
            return self.env["res.partner"]
        # No customer selected means all of them
        return self.customer_ids or self.env["res.partner"].search([])

    @api.depends("program_type", "customer_ids")
    def _compute_mode(self):
        for wizard in self:
            if wizard.customer_ids:
                wizard.mode = "selected"
            elif wizard.program_type != "ewallet":
                wizard.mode = "anonymous"
            else:
                wizard.mode = wizard.mode or "anonymous"

    @api.depends("customer_ids", "mode")
    def _compute_coupon_qty(self):
        for wizard in self:
            if wizard.mode == "selected":
                wizard.coupon_qty = len(wizard._get_partners())
            else:
                wizard.coupon_qty = wizard.coupon_qty or 1

    @api.depends("program_type")
    def _compute_points_granted(self):
        default_values = {"gift_card": 50, "ewallet": 0}
        for wizard in self:
            wizard.points_granted = default_values.get(wizard.program_type, 1)

    @api.depends("mode", "program_id")
    def _compute_will_send_mail(self):
        for wizard in self:
            wizard.will_send_mail = (
                wizard.mode == "selected"
                and "create" in wizard.program_id.mapped("communication_plan_ids.trigger")
            )

    def _get_coupon_values(self, partner):
        self.ensure_one()
        return {
            "program_id": self.program_id.id,
            "expiration_date": self.valid_until,
            "partner_id": partner.id if self.mode == "selected" else False,
        }

    def generate_coupons(self):
        if any(not wizard.program_id for wizard in self):
            raise ValidationError(self.env._("Can not generate coupon, no program is set."))
        if any(wizard.coupon_qty <= 0 for wizard in self):
            raise ValidationError(self.env._("Invalid quantity."))
        coupon_create_vals = []
        for wizard in self:
            customers = wizard._get_partners() or range(wizard.coupon_qty)
            coupon_create_vals.extend(wizard._get_coupon_values(partner) for partner in customers)
        # The creation communication is sent once the points are granted, so that it shows them
        coupons = (
            self.env["loyalty.card"]
            .with_context(loyalty_no_mail=True)
            .create(coupon_create_vals)
            .with_env(self.env)
        )
        values = {"description": self.description or self.env._("Initial balance")}
        LoyaltyHistory = self.env["loyalty.history"]
        LoyaltyHistory.create([
            line_values
            for coupon in coupons
            for line_values in LoyaltyHistory._get_history_lines_values(
                coupon, values, self.points_granted
            )
        ])
        coupons._send_creation_communication()
        return coupons
