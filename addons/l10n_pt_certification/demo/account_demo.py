import logging

from odoo import fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    def _post_load_demo_data(self, company=False):
        # EXTENDS account, called per company when its chart's demo data is loaded
        self._l10n_pt_post_load_demo_data(company or self.env['res.company'])
        return super()._post_load_demo_data(company)

    def _l10n_pt_post_load_demo_data(self, companies):
        """Post the demo invoices of the PT companies among ``companies``."""
        for company in companies.filtered(lambda c: c.account_fiscal_country_id.code == 'PT'):
            # Posting requires the VAT exemption reasons, which on install `_post_init_hook` only loads later.
            self._l10n_pt_load_certification_tax_data(company)
            self._l10n_pt_create_at_series_demo(company)
            invoices = self.env['account.move'].search([
                ('company_id', '=', company.id),
                ('state', '=', 'draft'),
            ]).sorted('date')
            self._l10n_pt_link_demo_credit_notes(invoices)
            # The AT series were created after the demo moves.
            invoices._compute_l10n_pt_at_series_id()
            self._l10n_pt_post_demo_invoices(invoices)

    def _l10n_pt_link_demo_credit_notes(self, invoices):
        """A PT credit note must reference the invoice it reverses: pick one of the same customer."""
        out_invoices = invoices.filtered(lambda m: m.move_type == 'out_invoice')
        for refund in invoices.filtered(lambda m: m.move_type == 'out_refund' and not m.reversed_entry_id):
            reversed_invoice = out_invoices.filtered(
                lambda inv: inv.partner_id == refund.partner_id and not inv.reversal_move_ids,
            )[:1]
            if reversed_invoice:
                refund.write({
                    'reversed_entry_id': reversed_invoice.id,
                    'ref': 'Reversal demo',
                })

    def _l10n_pt_post_demo_invoices(self, invoices):
        """Post the ``invoices`` that can be. Credit notes stay in draft: they need an issued, signed invoice."""
        unposted, error = self.env['account.move'], None
        for move in invoices:
            if move.move_type == 'out_refund' and not move.reversed_entry_id.l10n_pt_document_number:
                continue
            try:
                with self.env.cr.savepoint():
                    move.action_post()
            except (UserError, ValidationError) as e:
                unposted |= move
                error = e
        if unposted:
            _logger.warning("%s Portuguese demo invoices were left in draft: %s", len(unposted), error)

    def _l10n_pt_create_at_series_demo(self, company):
        # Demo moves date from the current and previous month, which can fall in the previous year.
        today = fields.Date.context_today(self)
        years = (str(today.year), str(today.year - 1)) if today.month == 1 else (str(today.year),)
        AccountJournal = self.env['account.journal']
        sale_journal, bank_journal = (
            AccountJournal.search([*AccountJournal._check_company_domain(company), ('type', '=', journal_type)], limit=1)
            for journal_type in ('sale', 'bank')
        )
        existing_series = {
            (series.document_type, series.prefix, series.journal_id, series.name): series
            for series in self.env['l10n_pt.at.series'].search([
                ('company_id', '=', company.id),
                ('name', 'in', years),
                ('journal_id', 'in', (sale_journal + bank_journal).ids),
            ])
        }

        vals_list = []
        for year in years:
            for document_type, prefix, journal in (
                ('out_invoice', 'INV', sale_journal),
                ('out_refund', 'RINV', sale_journal),
                ('payment_receipt', 'RG', bank_journal),
            ):
                training_vals = {
                    'training_series': True,
                    # AT validation codes are unique across companies.
                    'at_code': f'AT-{prefix}{year}-{company.id}',
                }
                if series := existing_series.get((document_type, prefix, journal, year)):
                    series.write(training_vals)
                else:
                    vals_list.append({
                        **training_vals,
                        'name': year,
                        'company_id': company.id,
                        'date_start': f'{year}-01-01',
                        'journal_id': journal.id,
                        'document_type': document_type,
                        'prefix': prefix,
                    })
        self.env['l10n_pt.at.series'].create(vals_list)
