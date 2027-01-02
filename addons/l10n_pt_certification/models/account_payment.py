from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.l10n_pt_certification.models.l10n_pt_at_series import (
    AT_SERIES_ACCOUNTING_DOCUMENT_TYPES,
)


class AccountPayment(models.Model):
    _name = 'account.payment'
    _inherit = ['account.payment', 'l10n_pt.document.mixin']

    _l10n_pt_document_type_depends = ('country_code', 'payment_type', 'l10n_pt_receipted_by_invoice', 'invoice_ids.l10n_pt_document_type')

    l10n_pt_at_series_id = fields.Many2one(
        compute='_compute_l10n_pt_at_series_id',
        readonly=False, store=True,
        domain="[('journal_id', '=', journal_id)]",
    )
    l10n_pt_document_type = fields.Selection(selection_add=AT_SERIES_ACCOUNTING_DOCUMENT_TYPES)

    # Stored at posting: undoing the reconciliation unlinks the invoices.
    l10n_pt_receipted_by_invoice = fields.Boolean(
        string="Receipted by its Invoice", readonly=True, copy=False,
        help="This payment was posted for invoice-receipts (FR) or simplified invoices (FS), which are its receipt: it has none (RG) of its own.",
    )

    def _l10n_pt_country_ok(self):
        # Only an inbound payment is a PT document, a receipt (RG), unless its invoice-receipt (FR) already is its
        # receipt (FAQ 0899): the SAF-T (PT) would hold it twice.
        self.ensure_one()
        return (
            self.country_code == 'PT'
            and self.payment_type == 'inbound'
            and (bool(self.l10n_pt_document_number) or not (
                self.l10n_pt_receipted_by_invoice or self._l10n_pt_pays_invoice_receipt()
            ))
        )

    def _l10n_pt_pays_invoice_receipt(self):
        """Whether the payment only pays invoice-receipts (FR), which are its receipt."""
        self.ensure_one()
        return bool(self.invoice_ids) and all(
            invoice.l10n_pt_document_type == 'out_invoice_receipt' for invoice in self.invoice_ids
        )

    def _l10n_pt_is_cancelled(self):
        self.ensure_one()
        return self.state == 'canceled'

    def _l10n_pt_get_responsible_issuer(self):
        # When no person issues the receipt (e.g. an online payment's post-processing).
        self.ensure_one()
        return self._l10n_pt_first_person(self.invoice_ids.invoice_user_id)

    def _l10n_pt_get_document_type(self):
        self.ensure_one()
        return 'payment_receipt'

    ####################################
    # OVERRIDES
    ####################################

    def action_post(self):
        for payment in self.filtered(lambda p: p.country_code == 'PT' and p.payment_type == 'inbound'):
            receipted = not payment.l10n_pt_document_number and payment._l10n_pt_pays_invoice_receipt()
            if payment.l10n_pt_receipted_by_invoice != receipted:
                payment.l10n_pt_receipted_by_invoice = receipted
        pt_payments = self.filtered(lambda p: p._l10n_pt_country_ok()).sorted('date')
        # A receipt references the document number of the invoices it pays.
        pt_payments.invoice_ids._l10n_pt_ensure_issued(self.env._("A receipt"))
        to_issue = pt_payments.filtered(lambda p: not p.l10n_pt_document_number)
        to_issue._check_l10n_pt_dates()
        to_issue._check_l10n_pt_at_series_id()
        pt_payments._set_l10n_pt_document_number()
        return super().action_post()

    def action_draft(self):
        issued = self._l10n_pt_issued()
        if not issued:
            return super().action_draft()
        if not self.env.context.get('bypass_batch_payment_online_status_protection'):
            raise UserError(self.env._(
                "An issued Portuguese receipt cannot be reset to draft (%(receipts)s). Cancel it instead.",
                receipts=issued.mapped('l10n_pt_document_number'),
            ))
        # Undoing the bank reconciliation of a batch payment resets its payments and reposts them at once, under this
        # context key, to have them in process again. Issued receipts get there without the draft: any client can send
        # the key.
        issued.filtered(lambda p: p.state != 'canceled').state = 'in_process'
        return super(AccountPayment, self - issued).action_draft()

    def action_cancel(self):
        res = super(AccountPayment, self._l10n_pt_unlocked()).action_cancel()
        self.filtered(lambda p: p.state == 'canceled')._l10n_pt_record_cancellation()
        return res

    def _l10n_pt_issued_locked_fields(self):
        # EXTENDS l10n_pt_certification (mixin)
        return super()._l10n_pt_issued_locked_fields() | {
            'amount', 'currency_id', 'date', 'journal_id', 'partner_id', 'partner_type', 'payment_type',
        }

    def _l10n_pt_is_state_locked(self, new_state):
        # EXTENDS l10n_pt_certification (mixin)
        # Reconciling moves a receipt between in process and paid. Only `action_cancel` annuls it, on record.
        return super()._l10n_pt_is_state_locked(new_state) or new_state in (False, 'draft', 'canceled')

    def write(self, vals):
        if 'l10n_pt_at_series_id' in vals and self.filtered(lambda p: (
            p._l10n_pt_country_ok()
            and p.state in ('in_process', 'paid', 'canceled')
            and p.l10n_pt_at_series_id.id != vals['l10n_pt_at_series_id']
        )):
            raise UserError(self.env._("The AT Series of a payment being processed, paid or canceled cannot be changed."))
        return super().write(vals)

    def action_print_receipt(self):
        if self.filtered(lambda p: p.country_code == 'PT' and p.l10n_pt_print_version):
            return self.env['ir.actions.act_window']._for_xml_id('l10n_pt_certification.action_open_reprint_wizard')
        return self.env.ref('account.action_report_payment_receipt').report_action(self)

    ####################################
    # PT FIELDS - ATCUD, AT SERIES
    ####################################

    @api.depends('payment_type', 'company_id', 'date', 'journal_id', 'l10n_pt_receipted_by_invoice', 'invoice_ids.l10n_pt_document_type')
    def _compute_l10n_pt_at_series_id(self):
        today = fields.Date.context_today(self)
        at_series_model = self.env['l10n_pt.at.series']
        unissued = self.filtered(lambda p: not p.l10n_pt_document_number)
        # Only receipts (RG) are numbered in an AT series.
        unissued.filtered(lambda p: not p._l10n_pt_country_ok()).l10n_pt_at_series_id = False
        # A receipt not issued yet moves on from a series that has ended, so a series can be closed.
        payments = unissued.filtered(lambda p: p._l10n_pt_country_ok() and (
            not p.l10n_pt_at_series_id.active
            or p.l10n_pt_at_series_id.journal_id != p.journal_id
            or not p.l10n_pt_at_series_id._l10n_pt_is_valid_on(p.date or today)
        ))
        for (company, journal, date), grouped_payments in payments.grouped(
            lambda p: (p.company_id, p.journal_id, p.date or today),
        ).items():
            last_payment = self.env['account.payment'].search([
                ('company_id', '=', company.id),
                ('payment_type', '=', 'inbound'),
                ('journal_id', '=', journal.id),
                ('l10n_pt_document_type', '=', 'payment_receipt'),
                ('l10n_pt_at_series_id.active', '=', True),
                *at_series_model._l10n_pt_validity_domain(date, prefix='l10n_pt_at_series_id.'),
            ], order='id desc', limit=1)
            grouped_payments.l10n_pt_at_series_id = (
                last_payment.l10n_pt_at_series_id
                or at_series_model._l10n_pt_find(company, journal, 'payment_receipt', date)
            )

    @api.constrains('l10n_pt_at_series_id')
    def _check_l10n_pt_at_series_id(self):
        """Also checked on save: a receipt always has a series valid on its date."""
        super()._check_l10n_pt_at_series_id()
