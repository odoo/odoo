from odoo import fields, models
from odoo.tools.misc import format_date, format_time, formatLang


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_bd_issue_datetime = fields.Datetime(
        string="Issued On",
        readonly=True,
        copy=False,
        help="When the invoice was posted. Printed as the date and time of issue on the Mushak 6.3 tax invoice.",
    )

    def _l10n_bd_is_mushak_invoice(self):
        """ Mushak 6.3 is the sales tax invoice: credit notes, debit notes and POS invoices keep the standard invoice. """
        self.ensure_one()
        return (
            self.country_code == 'BD'
            and self.move_type == 'out_invoice'
            and not self.is_debit_note()
            and not ('pos_order_ids' in self._fields and self.sudo().pos_order_ids)
        )

    def _post(self, soft=True):
        # EXTENDS account
        posted = super()._post(soft=soft)
        posted.filtered(lambda move: move._l10n_bd_is_mushak_invoice()).l10n_bd_issue_datetime = fields.Datetime.now()
        return posted

    def _get_invoice_pdf_proforma(self):
        # EXTENDS account
        # Downloaded from the portal before the invoice is sent, the pro-forma follows the report it will be sent with.
        # To remove once account renders the pro-forma with _get_default_pdf_report_id.
        if not self._l10n_bd_is_mushak_invoice():
            return super()._get_invoice_pdf_proforma()
        report = self.env['account.move.send']._get_default_pdf_report_id(self)
        content, report_type = self.env['ir.actions.report']._pre_render_qweb_pdf(report, self.ids, data={'proforma': True})
        content_by_id = self.env['ir.actions.report']._get_splitted_report(report, content, report_type)
        return {
            'filename': self._get_invoice_proforma_pdf_report_filename(),
            'filetype': 'pdf',
            'content': content_by_id[self.id],
        }

    def _l10n_bd_get_mushak_values(self):
        """
        Prepare the rows, totals and date of issue printed on the Mushak 6.3 tax invoice.

        Taxes with category code 'BD' are supplementary duty (SD), the others are VAT; withholding taxes
        are left out. Amounts are in BDT, as booked in the journal entry, whatever the invoice currency.
        """
        self.ensure_one()
        base_lines, _tax_lines = self._get_rounded_base_and_tax_lines()
        base_line_per_aml = {base_line['record']: base_line for base_line in base_lines}
        currency = self.company_currency_id

        def format_rates(taxes_data):
            return ", ".join(
                formatLang(self.env, tax_data['tax'].amount, currency_obj=self.currency_id) if tax_data['tax'].amount_type == 'fixed' else f"{tax_data['tax'].amount:g}%"
                for tax_data in taxes_data
            )

        def get_amounts(base_line):
            tax_details = base_line['tax_details']
            sd_taxes_data = []
            vat_taxes_data = []
            for tax_data in tax_details['taxes_data']:
                if tax_data['tax'].ubl_cii_tax_category_code == 'BD':
                    sd_taxes_data.append(tax_data)
                elif not tax_data['tax'].is_withholding_tax:
                    vat_taxes_data.append(tax_data)
            total_value = tax_details['total_excluded']
            sd_amount = sum(tax_data['tax_amount'] for tax_data in sd_taxes_data)
            vat_amount = sum(tax_data['tax_amount'] for tax_data in vat_taxes_data)
            return {
                'sd_rate': format_rates(sd_taxes_data),
                'vat_rate': format_rates(vat_taxes_data),
                'total_value': total_value,
                'sd_amount': sd_amount,
                'vat_amount': vat_amount,
                'total': total_value + sd_amount + vat_amount,
            }

        lines = []
        totals = dict.fromkeys(('total_value', 'sd_amount', 'vat_amount', 'total'), 0.0)
        sl_no = 0
        for line in self.invoice_line_ids:
            if line.display_type != 'product':
                lines.append({'display_type': line.display_type, 'name': line.label})
                continue
            amounts = get_amounts(base_line_per_aml.pop(line))
            sl_no += 1
            lines.append({
                **amounts,
                'display_type': 'product',
                'sl_no': sl_no,
                'name': line.label,
                'uom': line.product_uom_id.name,
                'quantity': line.quantity,
                'price_unit': amounts['total_value'] / line.quantity if line.quantity else 0.0,
            })
            for key in totals:
                totals[key] += amounts[key]

        # The early payment discount and cash rounding lines are not invoice lines, but they change the
        # amounts booked: we print a row for each, so that the columns add up to the totals.
        adjustment_per_type = {}
        for aml, base_line in base_line_per_aml.items():
            amounts = get_amounts(base_line)
            adjustment = adjustment_per_type.setdefault(aml.display_type, {
                'display_type': 'adjustment',
                'name': aml.name,
                **dict.fromkeys(totals, 0.0),
            })
            for key in totals:
                adjustment[key] += amounts[key]
                totals[key] += amounts[key]
        lines += adjustment_per_type.values()

        # Rounded globally, the untaxed amount booked can differ from the sum of the rows: as on the
        # standard invoice, each row shows its own amount and the totals the amounts booked.
        rounding_delta = sum(base_line['tax_details']['delta_total_excluded'] for base_line in base_lines)
        totals['total_value'] += rounding_delta
        totals['total'] += rounding_delta

        issue_datetime = self.l10n_bd_issue_datetime and fields.Datetime.context_timestamp(self.with_context(tz='Asia/Dhaka'), self.l10n_bd_issue_datetime)
        return {
            'lines': lines,
            'totals': {key: currency.round(amount) for key, amount in totals.items()},
            'currency_rate': self.currency_id != currency and self.invoice_currency_rate and 1 / self.invoice_currency_rate,
            'issue_date': format_date(self.env, issue_datetime.date()) if issue_datetime else format_date(self.env, self.invoice_date),
            'issue_time': format_time(self.env, issue_datetime.timetz()) if issue_datetime else '',
        }
