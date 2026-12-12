# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class LoyaltyCard(models.Model):
    _inherit = "loyalty.card"

    @api.model
    def _search_gift_card(self, code, company):
        """Return the valid gift card with the given code, if any.

        :param str code: The code of the gift card.
        :param res.company company: The company in which the gift card must be valid.
        :return: The gift card.
        :rtype: loyalty.card
        """
        return self.search(
            [
                ("code", "=", code),
                ("program_id.program_type", "=", "gift_card"),
                ("program_id.company_id", "in", [False, company.id]),
                "|",
                ("expiration_date", "=", False),
                ("expiration_date", ">=", fields.Date.context_today(self)),
            ],
            limit=1,
        )

    @api.depends_context("show_balance")
    def _compute_display_name(self):
        if not self.env.context.get("show_balance"):
            return super()._compute_display_name()
        for card in self:
            card.display_name = f"{card.code} ({card.points_display})"

    def _get_available_amount(self):
        """Override of `loyalty` to exclude the amounts held by authorized transactions."""
        held_txs = (
            self
            .env["payment.transaction"]
            .sudo()
            .search([("loyalty_card_id", "=", self._origin.id), ("state", "=", "authorized")])
        )
        return super()._get_available_amount() - sum(held_txs.mapped("amount"))
