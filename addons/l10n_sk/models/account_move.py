# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    taxable_supply_date = fields.Date()

    @api.depends('taxable_supply_date')
    def _compute_invoice_currency_rate(self):
        # EXTENDS 'account'
        super()._compute_invoice_currency_rate()

    @api.depends('taxable_supply_date')
    def _compute_expected_currency_rate(self):
        # EXTENDS 'account'
        super()._compute_expected_currency_rate()

    def _l10n_sk_get_currency_rate_date(self):
        # §26(1) of the VAT Act and §24(2) of the Accounting Act: the ECB/NBS reference rate
        # announced on the day before the taxable supply date.
        self.ensure_one()
        tax_point = self.taxable_supply_date or self.invoice_date
        return tax_point and tax_point - timedelta(days=1)

    def _get_invoice_currency_rate_date(self):
        # EXTENDS 'account'
        if self.country_code == 'SK' and (rate_date := self._l10n_sk_get_currency_rate_date()):
            return rate_date
        return super()._get_invoice_currency_rate_date()

    def _get_default_currency_rate_date(self):
        # EXTENDS 'account'
        if self.country_code == 'SK' and (rate_date := self._l10n_sk_get_currency_rate_date()):
            return rate_date
        return super()._get_default_currency_rate_date()
