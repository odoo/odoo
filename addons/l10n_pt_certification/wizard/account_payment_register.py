from odoo import Command, api, fields, models


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    l10n_pt_at_series_id = fields.Many2one(
        comodel_name="l10n_pt.at.series",
        string="AT Series",
        compute='_compute_l10n_pt_at_series_id',
        domain="[('id', 'in', available_l10n_pt_at_series_ids)]",
        readonly=False, store=True,
    )
    available_l10n_pt_at_series_ids = fields.Many2many('l10n_pt.at.series', compute="_compute_available_l10n_pt_at_series_ids")
    l10n_pt_issues_receipt = fields.Boolean(compute='_compute_l10n_pt_issues_receipt')

    @api.depends('payment_type', 'country_code', 'line_ids')
    def _compute_l10n_pt_issues_receipt(self):
        # An invoice-receipt (FR) is the receipt of its payment.
        for wizard in self:
            wizard.l10n_pt_issues_receipt = (
                wizard.country_code == 'PT'
                and wizard.payment_type == 'inbound'
                and not self._l10n_pt_are_invoice_receipts(wizard.line_ids.move_id)
            )

    @api.model
    def _l10n_pt_are_invoice_receipts(self, moves):
        return bool(moves) and all(move.l10n_pt_document_type == 'out_invoice_receipt' for move in moves)

    @api.depends('company_id', 'journal_id', 'l10n_pt_issues_receipt')
    def _compute_available_l10n_pt_at_series_ids(self):
        self.available_l10n_pt_at_series_ids = False
        receipt_wizards = self.filtered(lambda w: w.journal_id and w.l10n_pt_issues_receipt)
        for (company, journal), wizards in receipt_wizards.grouped(lambda w: (w.company_id, w.journal_id)).items():
            wizards.available_l10n_pt_at_series_ids = self.env['l10n_pt.at.series'].search([
                *self.env['l10n_pt.at.series']._l10n_pt_company_domain(company),
                ('document_type', '=', 'payment_receipt'),
                ('active', '=', True),
                ('journal_id', '=', journal.id),
            ])

    @api.depends('available_l10n_pt_at_series_ids', 'company_id', 'journal_id')
    def _compute_l10n_pt_at_series_id(self):
        for wizard in self:
            available_series = wizard.available_l10n_pt_at_series_ids
            if not available_series:
                wizard.l10n_pt_at_series_id = False
                continue

            # Reuse the series of the journal's latest receipt, else the first available one.
            last_payment = self.env['account.payment'].search([
                ('company_id', '=', wizard.company_id.id),
                ('payment_type', '=', 'inbound'),
                ('journal_id', '=', wizard.journal_id.id),
                ('l10n_pt_at_series_id', 'in', available_series.ids),
            ], order='id desc', limit=1)

            wizard.l10n_pt_at_series_id = last_payment.l10n_pt_at_series_id or available_series[0]._origin

    def _create_payments(self):
        # EXTENDS account
        # Checked before the payments exist: an invoice is only linked to one without journal entry after posting.
        self.line_ids.move_id._l10n_pt_ensure_issued(self.env._("A receipt"))
        return super()._create_payments()

    def _create_payment_vals_from_wizard(self, batch_result):
        # EXTENDS account
        payment_vals = super()._create_payment_vals_from_wizard(batch_result)
        payment_vals.update(self._l10n_pt_prepare_receipt_vals(batch_result))
        return payment_vals

    def _create_payment_vals_from_batch(self, batch_result):
        # EXTENDS account
        payment_vals = super()._create_payment_vals_from_batch(batch_result)
        payment_vals.update(self._l10n_pt_prepare_receipt_vals(batch_result))
        return payment_vals

    def _l10n_pt_prepare_receipt_vals(self, batch_result):
        """
        The AT series of the receipt. A payment that only pays invoice-receipts (FR) is linked to them before posting,
        when core does it after, so that it issues no receipt.
        """
        invoices = batch_result['lines'].move_id
        if self.payment_type == 'inbound' and self._l10n_pt_are_invoice_receipts(invoices):
            return {'l10n_pt_at_series_id': False, 'invoice_ids': [Command.set(invoices.ids)]}
        return {'l10n_pt_at_series_id': self.l10n_pt_at_series_id.id}
