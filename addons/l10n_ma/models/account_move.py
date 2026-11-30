# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.tools import date_utils

# The VAT of services of 5,000 MAD or less including taxes is not withheld, as long as the services of the supplier
# in the month don't exceed 50,000 MAD including taxes (CGI art. 117-V, NC 735).
VAT_WITHHOLDING_BILL_THRESHOLD = 5000.0
VAT_WITHHOLDING_MONTHLY_THRESHOLD = 50000.0


class AccountMove(models.Model):
    _inherit = 'account.move'

    @api.depends('invoice_line_ids.tax_ids', 'commercial_partner_id.vat')
    def _compute_alerts(self):
        # EXTENDS 'account'
        super()._compute_alerts()

    def _get_alerts(self):
        # EXTENDS 'account'
        alerts = super()._get_alerts()
        if self.country_code != 'MA' or not self.is_purchase_document(include_receipts=True):
            return alerts
        line_taxes = self.invoice_line_ids.tax_ids._origin
        withheld_percentages = {
            withheld_percentage
            for tax, (withheld_percentage, _vat_rate) in self.env['account.tax']._l10n_ma_get_vat_withholding_taxes(self.company_id).items()
            if tax in line_taxes
        }
        partner = self.commercial_partner_id
        if 100 in withheld_percentages:
            alerts['l10n_ma_vat_withholding_100'] = {
                'level': 'warning',
                'message': self.env._(
                    "%(partner)s has no tax compliance certificate issued less than 6 months before the bill date, "
                    "so 100%% of the VAT is withheld.",
                    partner=partner.display_name,
                ),
                'action_text': self.env._("View Partner"),
                'action': partner._get_records_action(),
            }
        # The DGI statement of the VAT withheld identifies the suppliers by their Tax ID.
        if withheld_percentages and not partner.vat:
            alerts['l10n_ma_partner_vat_missing'] = {
                'level': 'warning',
                'message': self.env._(
                    "%(partner)s has no Tax ID, so the VAT withheld from it can't be declared to the DGI.",
                    partner=partner.display_name,
                ),
                'action_text': self.env._("View Partner"),
                'action': partner._get_records_action(),
            }
        return alerts

    def _post(self, soft=True):
        # EXTENDS 'account'
        # Only when the bill is first posted, as its supplier, date and amount are known then. The user can change the
        # taxes afterwards, and when registering the payment.
        for bill in self.filtered(lambda move: move.country_code == 'MA' and move.move_type == 'in_invoice' and not move.posted_before):
            bill._l10n_ma_add_vat_withholding_taxes()
        return super()._post(soft=soft)

    def _l10n_ma_add_vat_withholding_taxes(self):
        """ Add the VAT withholding tax due to the lines of services of the bill, unless they already have one. """
        self.ensure_one()
        AccountTax = self.env['account.tax']
        vat_withholding_taxes = AccountTax.union(AccountTax._l10n_ma_get_vat_withholding_taxes(self.company_id))
        lines = self.invoice_line_ids.filtered(lambda line: (
            line.display_type == 'product'
            and line.product_id.l10n_ma_vat_withholding
            and not line.tax_ids & vat_withholding_taxes
        ))
        if not lines or not (withheld_percentage := self._l10n_ma_get_vat_withheld_percentage()):
            return
        for line in lines:
            vat_rates = {tax.amount for tax in line.tax_ids.flatten_taxes_hierarchy() if tax.amount_type == 'percent' and tax.amount > 0}
            if withholding_taxes := AccountTax.union(
                AccountTax._l10n_ma_get_vat_withholding_tax(self.company_id, withheld_percentage, vat_rate)
                for vat_rate in vat_rates
            ):
                line.tax_ids |= withholding_taxes

    def _l10n_ma_get_vat_withheld_percentage(self) -> int | None:
        """ Return the percentage of the VAT of its services withheld from the supplier of the bill, if any
        (CGI art. 117-V).
        """
        partner = self.commercial_partner_id
        if (
            partner.country_code != 'MA'
            or partner.l10n_ma_vat_withholding_exempt
            # Every company withholds from individuals, only some companies withhold from legal entities.
            or not (partner.l10n_ma_is_individual or self.company_id.l10n_ma_vat_withholding)
            or self._l10n_ma_is_below_vat_withholding_threshold()
        ):
            return None
        bill_date = self.invoice_date or fields.Date.context_today(self)
        return 75 if partner._l10n_ma_has_valid_tax_certificate(bill_date) else 100

    def _l10n_ma_is_below_vat_withholding_threshold(self) -> bool:
        """ Return whether the bill is too small for its VAT to be withheld: 5,000 MAD or less including taxes, and
        50,000 MAD or less with the other bills of services of the supplier in the month, up to this one (NC 735).
        """
        currency = self.company_currency_id
        amount = abs(self.amount_total_signed)
        if currency.compare_amounts(amount, VAT_WITHHOLDING_BILL_THRESHOLD) > 0:
            return False
        [(posted_amount,)] = self._read_group(
            self._l10n_ma_get_vat_withholding_monthly_domain(),
            aggregates=['amount_total_signed:sum'],
        )
        # The bills are negative.
        return currency.compare_amounts(amount - (posted_amount or 0.0), VAT_WITHHOLDING_MONTHLY_THRESHOLD) <= 0

    def _l10n_ma_get_vat_withholding_monthly_domain(self) -> list:
        """ Return the domain of the posted bills of services of the supplier in the month, up to the date of this
        bill, which count towards the monthly threshold of the VAT withholding.
        """
        bill_date = self.invoice_date or fields.Date.context_today(self)
        return [
            ('move_type', '=', 'in_invoice'),
            ('state', '=', 'posted'),
            ('company_id', '=', self.company_id.id),
            ('commercial_partner_id', '=', self.commercial_partner_id.id),
            ('invoice_date', '>=', date_utils.start_of(bill_date, 'month')),
            ('invoice_date', '<=', bill_date),
            ('invoice_line_ids.product_id.l10n_ma_vat_withholding', '=', True),
        ]
