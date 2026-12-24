# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.tools import date_utils


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_ma_dismissed_alerts = fields.Json(copy=False)

    @api.depends('invoice_line_ids.tax_ids', 'commercial_partner_id.vat', 'commercial_partner_id.l10n_ma_tax_certificate_date', 'l10n_ma_dismissed_alerts')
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
        dismissed_alerts = self.l10n_ma_dismissed_alerts or []
        # A certificate presented before the payment brings the VAT withheld to 75% when paying.
        if (
            100 in withheld_percentages
            and 'l10n_ma_vat_withholding_100' not in dismissed_alerts
            and not partner._l10n_ma_has_valid_tax_certificate(fields.Date.context_today(self))
        ):
            alerts['l10n_ma_vat_withholding_100'] = {
                'level': 'warning',
                'message': self.env._(
                    "%(partner)s has no valid tax compliance certificate, so 100%% of the VAT is withheld. "
                    "Add a certificate issued less than 6 months ago on the partner to withhold 75%%.",
                    partner=partner.display_name,
                ),
                'action_text': self.env._("View Partner"),
                'action': partner._get_records_action(),
                'dismiss_call': ('account.move', 'action_l10n_ma_dismiss_alert', [self.id, 'l10n_ma_vat_withholding_100']),
            }
        # The DGI statement of the VAT withheld identifies the suppliers by their Tax ID.
        if withheld_percentages and not partner.vat and 'l10n_ma_partner_vat_missing' not in dismissed_alerts:
            alerts['l10n_ma_partner_vat_missing'] = {
                'level': 'warning',
                'message': self.env._(
                    "%(partner)s has no Tax ID, so the VAT withheld from it can't be declared to the DGI.",
                    partner=partner.display_name,
                ),
                'action_text': self.env._("View Partner"),
                'action': partner._get_records_action(),
                'dismiss_call': ('account.move', 'action_l10n_ma_dismiss_alert', [self.id, 'l10n_ma_partner_vat_missing']),
            }
        return alerts

    @api.model_create_multi
    def create(self, vals_list):
        # EXTENDS 'account'
        moves = super().create(vals_list)
        moves._l10n_ma_update_vat_withholding_taxes()
        return moves

    def write(self, vals):
        # EXTENDS 'account'
        if not vals.keys() & {'partner_id', 'invoice_date', 'invoice_line_ids', 'line_ids'}:
            return super().write(vals)

        # The taxes are only set again when what decides them changes, so the user can change them on the bill.
        def get_vat_withholding_inputs(moves):
            return {
                move: (
                    move.commercial_partner_id,
                    move.invoice_date,
                    [
                        (line.product_id, line.price_subtotal, line.tax_ids.filtered(lambda tax: not tax.is_withholding_tax))
                        for line in move.invoice_line_ids
                    ],
                )
                for move in moves
            }

        moves = self.filtered(lambda move: move.country_code == 'MA' and move.state == 'draft')
        inputs_before = get_vat_withholding_inputs(moves)
        res = super().write(vals)
        inputs_after = get_vat_withholding_inputs(moves)
        moves.filtered(lambda move: inputs_before[move] != inputs_after[move])._l10n_ma_update_vat_withholding_taxes()
        return res

    def button_draft(self):
        # EXTENDS 'account'
        super().button_draft()
        # The alerts dismissed on the posted bill are shown again, as the bill can change.
        self.l10n_ma_dismissed_alerts = False
        self._l10n_ma_update_vat_withholding_taxes()

    def action_l10n_ma_dismiss_alert(self, alert_key):
        self.ensure_one()
        self.l10n_ma_dismissed_alerts = [*(self.l10n_ma_dismissed_alerts or []), alert_key]

    def _l10n_ma_get_vat_withheld_percentage(self):
        """ Return the percentage of the VAT of the services of the draft bill or invoice withheld at source, or None. """
        self.ensure_one()
        partner = self.commercial_partner_id
        # Partners without a country are Moroccan.
        if partner.country_code not in ('MA', False):
            return None
        invoice_date = self.invoice_date or fields.Date.context_today(self)
        if self.move_type == 'in_invoice':
            if partner.l10n_ma_supplier_type == 'exempt' or (
                # Every company withholds from individuals, only some companies withhold from companies.
                partner.l10n_ma_supplier_type == 'company' and not self.company_id.l10n_ma_vat_withholding
            ):
                return None
            has_valid_certificate = partner._l10n_ma_has_valid_tax_certificate(invoice_date)
        else:
            if partner.l10n_ma_customer_type == 'private':
                return None
            is_public_customer = partner.l10n_ma_customer_type != 'private_withholding'
            # Public customers always withhold 75%.
            has_valid_certificate = is_public_customer or self.company_id.partner_id._l10n_ma_has_valid_tax_certificate(invoice_date)

        # Services of 5,000 MAD or less are not withheld, unless the services of the supplier to the customer in the
        # month, up to this one, total more than 50,000 MAD.
        currency = self.company_currency_id
        amount = abs(self.amount_total_signed)
        if currency.compare_amounts(amount, 5000.0) <= 0:
            [(posted_amount,)] = self._read_group(
                [
                    ('move_type', '=', self.move_type),
                    ('state', '=', 'posted'),
                    ('company_id', '=', self.company_id.id),
                    ('commercial_partner_id', '=', partner.id),
                    ('invoice_date', '>=', date_utils.start_of(invoice_date, 'month')),
                    ('invoice_date', '<=', invoice_date),
                    ('invoice_line_ids.product_id.type', '=', 'service'),
                ],
                aggregates=['amount_total_signed:sum'],
            )
            if currency.compare_amounts(amount + abs(posted_amount or 0.0), 50000.0) <= 0:
                return None
        return 75 if has_valid_certificate else 100

    def _l10n_ma_update_vat_withholding_taxes(self):
        """ Set the VAT withholding tax due on the lines of services of the draft bills and invoices. """
        AccountTax = self.env['account.tax']
        for move in self.filtered(lambda move: (
            move.country_code == 'MA' and move.state == 'draft' and move.move_type in ('in_invoice', 'out_invoice')
        )):
            taxes = AccountTax._l10n_ma_get_vat_withholding_taxes(move.company_id, 'purchase' if move.move_type == 'in_invoice' else 'sale')
            withheld_percentage = move._l10n_ma_get_vat_withheld_percentage()
            tax_by_rate = {vat_rate: tax for tax, (percentage, vat_rate) in taxes.items() if percentage == withheld_percentage}
            for line in move.invoice_line_ids.filtered(lambda line: line.display_type == 'product' and line.product_id.type == 'service'):
                vat_taxes = line.tax_ids.filtered(lambda tax: tax not in taxes)
                vat_rates = {tax.amount for tax in vat_taxes.flatten_taxes_hierarchy() if tax.amount_type == 'percent' and tax.amount > 0}
                new_taxes = vat_taxes | AccountTax.union(*(tax_by_rate[rate] for rate in vat_rates if rate in tax_by_rate))
                if new_taxes != line.tax_ids:
                    line.tax_ids = new_taxes
