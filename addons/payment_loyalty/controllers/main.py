# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import ValidationError
from odoo.http import route

from odoo.addons.payment.controllers.payment_status import PaymentStatus
from odoo.addons.payment_loyalty import const


class PaymentLoyaltyController(PaymentStatus):
    @route("/payment/loyalty/pay", type="jsonrpc", auth="public")
    def loyalty_pay(self, reference, gift_card_code=None, ewallet_id=None):
        """Debit the gift card or eWallet of the current transaction.

        :param str reference: The reference of the transaction to pay.
        :param str gift_card_code: The code of the gift card, for gift card transactions.
        :param int ewallet_id: The eWallet, as a `loyalty.card` id, for eWallet transactions.
        :return: None
        :raise ValidationError: If the transaction or the card is not valid.
        """
        # Only the transaction that the visitor just created can be paid
        tx_sudo = self._get_monitored_transaction()
        if (
            not tx_sudo
            or tx_sudo.reference != reference
            or tx_sudo.provider_code not in const.PROVIDER_CODES
            or not tx_sudo._can_pay_with_loyalty_card()
        ):
            raise ValidationError(self.env._("The transaction is not valid."))

        card_sudo = self.env["loyalty.card"].sudo()
        if tx_sudo.provider_code == "gift_card" and gift_card_code:
            card_sudo = card_sudo._search_gift_card(gift_card_code.strip(), tx_sudo.company_id)
        elif tx_sudo.provider_code == "ewallet":
            card_sudo = tx_sudo.provider_id._get_spendable_ewallets(
                tx_sudo.partner_id.id, tx_sudo.currency_id.id
            ).filtered(lambda w: w.id == ewallet_id)

        if not card_sudo:
            raise ValidationError(self.env._("No valid card matches the given data."))

        tx_sudo._pay_with_loyalty_card(card_sudo)
