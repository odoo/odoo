# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.payment_loyalty import const


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    gift_card_code = fields.Char(string="Gift Card Code")
    loyalty_card_id = fields.Many2one(
        string="Gift Card",
        comodel_name="loyalty.card",
        compute="_compute_loyalty_card_id",
        store=True,
        readonly=False,
    )
    available_ewallet_ids = fields.Many2many(
        comodel_name="loyalty.card", compute="_compute_available_ewallet_ids", compute_sudo=True
    )

    # === COMPUTE METHODS === #

    @api.depends("payment_method_code", "partner_id", "company_id", "currency_id")
    def _compute_available_ewallet_ids(self):
        for wizard in self:
            if wizard.payment_method_code == "ewallet" and wizard.partner_id:
                wizard.available_ewallet_ids = self.env["loyalty.card"]._search_ewallets(
                    wizard.partner_id, wizard.company_id, wizard.currency_id
                )
            else:
                wizard.available_ewallet_ids = False

    @api.depends("gift_card_code", "payment_method_code", "company_id", "available_ewallet_ids")
    def _compute_loyalty_card_id(self):
        for wizard in self:
            if wizard.payment_method_code == "gift_card" and wizard.gift_card_code:
                wizard.loyalty_card_id = (
                    self
                    .env["loyalty.card"]
                    .sudo()
                    ._search_gift_card(
                        code=wizard.gift_card_code.strip(), company=wizard.company_id
                    )
                )
            elif wizard.payment_method_code == "ewallet":
                if wizard.loyalty_card_id not in wizard.available_ewallet_ids:
                    wizard.loyalty_card_id = wizard.available_ewallet_ids[:1]
            else:
                wizard.loyalty_card_id = False

    @api.depends("loyalty_card_id")
    def _compute_amount(self):
        super()._compute_amount()
        for wizard in self:
            card = wizard.loyalty_card_id
            if card and not wizard.custom_user_amount and card.currency_id == wizard.currency_id:
                wizard.amount = min(wizard.amount, card.sudo()._get_available_amount())

    # === BUSINESS METHODS === #

    def _create_payments(self):
        if self.payment_method_code in const.PROVIDER_CODES:
            if not self.can_edit_wizard or (self.can_group_payments and not self.group_payment):
                raise UserError(self.env._("Gift card payments must be registered one at a time."))
            if self.payment_method_code == "ewallet" and not self.loyalty_card_id:
                raise UserError(self.env._("The customer has no eWallet with a balance."))
            if not self.loyalty_card_id:
                raise UserError(
                    self.env._(
                        "No valid gift card matches the code %(code)s.",
                        code=self.gift_card_code or "",
                    )
                )
        return super()._create_payments()

    def _create_payment_vals_from_wizard(self, batch_result):
        payment_vals = super()._create_payment_vals_from_wizard(batch_result)
        if self.loyalty_card_id:
            payment_vals["loyalty_card_id"] = self.loyalty_card_id.id
            # Link the invoices to the transaction, which is created before the reconciliation
            payment_vals["invoice_ids"] = [Command.set(batch_result["lines"].move_id.ids)]
        return payment_vals
