# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo import fields, models


class L10n_IdQrisTransaction(models.Model):
    _inherit = 'l10n_id.qris.transaction'

    last_status_check = fields.Datetime(readonly=True)

    def _get_supported_models(self):
        return super()._get_supported_models() + ['payment.transaction']

    def _get_pointless_transactions_domain(self):
        # The cron checks the QR codes of payment transactions for 2 hours
        return super()._get_pointless_transactions_domain() & (
            fields.Domain('model', '!=', 'payment.transaction')
            | fields.Domain('qris_creation_datetime', '<=', fields.Datetime.now() - timedelta(days=1))
        )

    def _process_payment(self, data):
        if self.model != 'payment.transaction':
            super()._process_payment(data)
        elif not self.paid:  # QRIS could notify the same payment again
            self.paid = True
            if tx := self.env[self.model].browse(int(self.model_id)).exists():
                tx._l10n_id_confirm_qris_payment(self, data)

    def _l10n_id_fetch_payment(self):
        """ Register the payment of the QR code of a payment transaction, if it has been paid. """
        self.ensure_one()
        data = self.bank_id._l10n_id_qris_fetch_status(self)['data']
        if data.get('qris_status') == 'paid':
            self._process_payment(data)
