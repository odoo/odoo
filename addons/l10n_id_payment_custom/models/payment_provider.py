# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models

from odoo.addons.payment import utils as payment_utils


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    def _l10n_id_supports_qris(self):
        self.ensure_one()
        bank_account = self._get_custom_bank_account()
        return bool(
            self.qr_code
            and bank_account.country_code == 'ID'
            and bank_account.l10n_id_qris_api_key
            and bank_account.l10n_id_qris_mid,
        )

    def _get_default_payment_method_codes(self):
        """ Override of `payment` to enable QRIS along with wire transfers. """
        codes = super()._get_default_payment_method_codes()
        return codes | {'qris'} if self.custom_mode == 'wire_transfer' else codes

    def _find_available_payment_methods(self, *args, report=None, pos_order_id=None, **kwargs):
        """ Override of `payment` to only offer QRIS if the wire transfer provider is set up for it.

        PoS orders are excluded: an unpaid QR code would leave a pending transaction, which prevents
        paying the order with another method. PoS has its own QRIS payment method.
        """
        payment_methods = super()._find_available_payment_methods(
            *args, report=report, pos_order_id=pos_order_id, **kwargs,
        )
        unavailable_pms = payment_methods.filtered(
            lambda pm: (
                pm.code == 'qris'
                and pm.provider_id.custom_mode == 'wire_transfer'
                and (pos_order_id or not pm.provider_id.sudo()._l10n_id_supports_qris())
            ),
        )
        payment_utils.add_to_report(
            report,
            unavailable_pms,
            available=False,
            reason=self.env._("QR codes disabled, QRIS not set up on the bank account, or PoS order"),
        )
        return payment_methods - unavailable_pms
