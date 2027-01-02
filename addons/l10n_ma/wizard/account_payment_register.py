# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    @api.depends('payment_date')
    def _compute_withholding_line_ids(self):
        # EXTENDS 'l10n_account_withholding_tax'
        # The certificate that counts is the one valid on the payment date: the supplier can present it up to the
        # payment, and the one valid on the bill date can have expired since.
        super()._compute_withholding_line_ids()
        AccountTax = self.env['account.tax']
        for wizard in self.filtered(lambda wizard: wizard.company_id.country_code == 'MA' and wizard.withholding_line_ids):
            partner = wizard.partner_id.commercial_partner_id
            if wizard.payment_type == 'outbound':
                type_tax_use = 'purchase'
                withholds_75 = partner._l10n_ma_has_valid_tax_certificate(wizard.payment_date)
            else:
                type_tax_use = 'sale'
                # Public customers always withhold 75%.
                withholds_75 = (
                    partner.l10n_ma_customer_type not in ('private', 'private_withholding')
                    or wizard.company_id.partner_id._l10n_ma_has_valid_tax_certificate(wizard.payment_date)
                )
            taxes = AccountTax._l10n_ma_get_vat_withholding_taxes(wizard.company_id, type_tax_use)
            due_percentage = 75 if withholds_75 else 100
            due_tax_by_rate = {vat_rate: tax for tax, (percentage, vat_rate) in taxes.items() if percentage == due_percentage}
            # The lines added by hand have no source currency: they are left as the user set them.
            for line in wizard.withholding_line_ids.filtered('source_currency_id'):
                percentage, vat_rate = taxes.get(line.tax_id._origin, (None, None))
                if percentage in (None, due_percentage) or not (due_tax := due_tax_by_rate.get(vat_rate)):
                    continue
                line.update({
                    'name': due_tax.name,
                    'tax_id': due_tax.id,
                    'source_tax_id': due_tax.id,
                    'source_tax_amount_currency': line.source_currency_id.round(line.source_base_amount_currency * -due_tax.amount / 100),
                    'source_tax_amount': wizard.company_currency_id.round(line.source_base_amount * -due_tax.amount / 100),
                })
