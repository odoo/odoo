# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment_loyalty import const


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    code = fields.Selection(
        selection_add=[("gift_card", "Gift Card"), ("ewallet", "eWallet")],
        ondelete={"gift_card": "set default", "ewallet": "set default"},
    )

    # === CRUD METHODS === #

    def copy_data(self, default=None):
        """Override of `payment` to keep the copies of the loyalty card providers live.

        Loyalty cards have no test environment, so their providers are always live.
        """
        vals_list = super().copy_data(default=default)
        for provider, vals in zip(self, vals_list):
            if provider.code in const.PROVIDER_CODES:
                vals["is_live"] = True
        return vals_list

    # === COMPUTE METHODS === #

    def _compute_feature_support_fields(self):
        super()._compute_feature_support_fields()
        self.filtered(lambda p: p.code in const.PROVIDER_CODES).update({
            "support_manual_capture": "full_only",
            "support_refund": "partial",
        })

    def _get_default_payment_method_codes(self):
        self.ensure_one()

        if self.code not in const.PROVIDER_CODES:
            return super()._get_default_payment_method_codes()
        return {self.code}

    # === BUSINESS METHODS === #

    @api.model
    def _find_available_providers(
        self,
        company_id,
        partner_id,
        *args,
        currency_id=None,
        report=None,
        invoice_id=None,
        **kwargs,
    ):
        """Override of `payment` to show the loyalty card providers only in the payment forms of
        the documents that loyalty cards can pay.

        A document can be partially paid, so the card is debited from the payment form and the
        customer pays the rest with another payment method.

        :param int invoice_id: The paid invoice, if any, as an `account.move` id.
        """
        providers = super()._find_available_providers(
            company_id,
            partner_id,
            *args,
            currency_id=currency_id,
            report=report,
            invoice_id=invoice_id,
            **kwargs,
        )

        unfiltered_providers = providers
        if self._can_pay_with_loyalty_cards(invoice_id=invoice_id, **kwargs):
            providers = providers.filtered(
                lambda p: p.code != "ewallet" or p._get_spendable_ewallets(partner_id, currency_id)
            )
            reason = self.env._("The customer has no eWallet with a balance")
        else:
            providers = providers.filtered(lambda p: p.code not in const.PROVIDER_CODES)
            reason = self.env._("Loyalty cards are applied outside of the payment form")

        payment_utils.add_to_report(
            report, unfiltered_providers - providers, available=False, reason=reason
        )
        return providers

    @api.model
    def _can_pay_with_loyalty_cards(self, invoice_id=None, **kwargs):
        """Return whether the payment form can debit loyalty cards.

        Loyalty cards pay the documents from their payment form. Elsewhere, they are applied outside
        of the payment form (e.g., with their code in the shop).

        :param int invoice_id: The paid invoice, if any, as an `account.move` id.
        :param dict kwargs: The optional data passed to `_find_available_providers`.
        :return: Whether the loyalty card providers are available.
        :rtype: bool
        """
        return bool(invoice_id)

    def _get_spendable_ewallets(self, partner_id, currency_id):
        """Return the eWallets of the paying customer that the current user can spend.

        Only the customer can spend its eWallets: visitors who are not logged in can't, even with
        the access token of a document of the customer, and neither can the other contacts of its
        company. The customer spends only its own eWallets, not those of the other contacts.

        Note: self.ensure_one()

        :param int partner_id: The customer making the payment, as a `res.partner` id.
        :param int currency_id: The payment currency, as a `res.currency` id.
        :return: The eWallets with a balance, oldest first.
        :rtype: loyalty.card
        """
        self.ensure_one()

        partner = self.env["res.partner"].browse(partner_id)
        if self.env.user._is_public() or partner != self.env.user.partner_id:
            return self.env["loyalty.card"]

        return (
            self
            .env["loyalty.card"]
            .sudo()
            ._search_ewallets(
                partner,
                self.company_id,
                self.env["res.currency"].browse(currency_id),
                own_only=True,
            )
        )

    @api.model
    def _get_loyalty_provider(self, code, company):
        """Return the published loyalty card provider of the given company, if any.

        :param str code: The code of the provider, which is the type of the loyalty program.
        :param res.company company: The company of the provider.
        :return: The loyalty card provider.
        :rtype: payment.provider
        """
        if code not in const.PROVIDER_CODES:
            return self.browse()

        return self.search(
            [("code", "=", code), ("is_published", "=", True), ("company_id", "=", company.id)],
            limit=1,
        )
