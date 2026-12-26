import re
from itertools import groupby

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import RedirectWarning, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import float_repr
from odoo.tools.misc import format_date, format_datetime

from odoo.addons.l10n_pt_certification.const import (
    PT_POSTAL_CODE_RE,
    PT_SIMPLIFIED_INVOICE_GOODS_LIMIT,
    PT_SIMPLIFIED_INVOICE_SERVICES_LIMIT,
)
from odoo.addons.l10n_pt_certification.models.l10n_pt_at_series import (
    AT_SERIES_ACCOUNTING_DOCUMENT_TYPES,
)
from odoo.addons.l10n_pt_certification.models.l10n_pt_document_mixin import (
    L10N_PT_DOCUMENT_NUMBER_RE,
)
from odoo.addons.l10n_pt_certification.utils import hashing as pt_hash_utils

AT_SERIES_TYPE_SAFT_TYPE_MAP = {
    'out_invoice': 'FT',
    'out_receipt': 'FS',
    'out_invoice_receipt': 'FR',
    'out_refund': 'NC',
    'debit_note': 'ND',
}

# Context value letting issued PT documents through core's transient draft while `button_cancel` annuls them.
# An object, compared with `is`: a context received over RPC only holds JSON values, so no client can forge it.
BYPASS_HASH_CHECK = object()

# What a transport document states, locked once it is issued.
L10N_PT_TRANSPORT_FIELDS = {
    'l10n_pt_is_transport_document', 'l10n_pt_start_transport_date', 'l10n_pt_loading_partner_id', 'partner_shipping_id',
}

# What a credit or debit note states about the invoice it rectifies, checked when it is posted and locked from then on.
L10N_PT_RECTIFICATION_FIELDS = {'reversed_entry_id', 'debit_origin_id', 'l10n_pt_reversal_reason'}


class AccountMove(models.Model):
    _name = "account.move"
    # Not `l10n_pt.hashed.document.mixin`: core `account` chains the signatures of moves, in `inalterable_hash`.
    _inherit = ["account.move", "l10n_pt.priced.document.mixin"]

    _l10n_pt_date_field = "invoice_date"
    _l10n_pt_hash_field = "inalterable_hash"
    _l10n_pt_document_type_depends = ('move_type',)

    l10n_pt_document_type = fields.Selection(selection_add=AT_SERIES_ACCOUNTING_DOCUMENT_TYPES)
    l10n_pt_at_series_id = fields.Many2one(
        comodel_name="l10n_pt.at.series",
        string="AT Series",
        compute='_compute_l10n_pt_at_series_id',
        readonly=False, store=True, copy=False,
        domain="[('journal_id', '=', journal_id)]",
    )

    # Exported in the SAF-T (PT) References of the credit note.
    l10n_pt_reversal_reason = fields.Char(string="Reversal Reason", readonly=True, copy=False)

    # An invoice may be the document its goods travel with (art. 2(1)(b) of the RBC, DL 147/2003): it then states
    # the places of loading and unloading (the delivery address), and when the transport starts (RBC art. 4(4)).
    l10n_pt_is_transport_document = fields.Boolean(
        string="Transport Document",
        copy=False,
        help="The goods travel with this invoice: it states the places of loading and unloading and the "
             "start of transport, and they need no other transport document.",
    )
    l10n_pt_start_transport_date = fields.Datetime(string="Start of Transport", copy=False)
    l10n_pt_loading_partner_id = fields.Many2one(
        comodel_name='res.partner',
        string="Loading Place",
        compute='_compute_l10n_pt_loading_partner_id', store=True, readonly=False, copy=False,
    )

    l10n_pt_saft_missing_data = fields.Text(compute='_compute_l10n_pt_saft_missing_data')

    ####################################
    # COMPUTES
    ####################################

    @api.depends('move_type', 'l10n_pt_document_type', 'invoice_date', 'journal_id', 'company_id')
    def _compute_l10n_pt_at_series_id(self):
        today = fields.Date.context_today(self)
        at_series_model = self.env['l10n_pt.at.series']
        moves_to_compute = self.filtered(
            lambda m: (
                m._l10n_pt_country_ok()
                and m.journal_id
                # A numbered invoice keeps its series, also back in draft.
                and not m._l10n_pt_is_numbered()
                and (
                    not m.l10n_pt_at_series_id
                    or m.l10n_pt_at_series_id.journal_id != m.journal_id
                    or m.l10n_pt_at_series_id.document_type != m.l10n_pt_document_type
                    or not m.l10n_pt_at_series_id.active
                    or not m.l10n_pt_at_series_id._l10n_pt_is_valid_on(m.invoice_date or today)
                )
            ),
        )
        for (company, journal, document_type, date), moves in moves_to_compute.grouped(
            lambda m: (m.company_id, m.journal_id, m.l10n_pt_document_type, m.invoice_date or today),
        ).items():
            # Reuse the series of the latest move of the journal and type, else any valid series of the journal.
            last_move = self.env['account.move'].search([
                ('id', 'not in', moves._origin.ids),
                ('company_id', '=', company.id),
                ('journal_id', '=', journal.id),
                ('l10n_pt_document_type', '=', document_type),
                ('l10n_pt_at_series_id', '!=', False),
                ('l10n_pt_at_series_id.active', '=', True),
                *at_series_model._l10n_pt_validity_domain(date, prefix='l10n_pt_at_series_id.'),
            ], order='id desc', limit=1)
            moves.l10n_pt_at_series_id = last_move.l10n_pt_at_series_id or at_series_model._l10n_pt_find(
                company, journal, document_type, date,
            )

    @api.depends('l10n_pt_is_transport_document', 'company_id')
    def _compute_l10n_pt_loading_partner_id(self):
        for move in self:
            if not move.l10n_pt_is_transport_document:
                move.l10n_pt_loading_partner_id = False
            elif not move.l10n_pt_loading_partner_id:
                move.l10n_pt_loading_partner_id = move.company_id.partner_id

    @api.depends(
        'state', 'move_type', 'company_id.vat', 'company_id.zip',
        'invoice_line_ids.display_type', 'invoice_line_ids.product_id.default_code', 'invoice_line_ids.product_id.name',
        'invoice_line_ids.tax_ids.amount', 'invoice_line_ids.tax_ids.l10n_pt_tax_exemption_reason',
    )
    def _compute_l10n_pt_saft_missing_data(self):
        """Warn, while the draft can still change, about data the SAF-T (PT) requires (Despacho 8632/2014 3.4.1)."""
        for move in self:
            issues = []
            if move.state == 'draft' and move._l10n_pt_country_ok():
                lines = move._l10n_pt_get_lines()
                if no_reference := lines.product_id.filtered(lambda product: not product.default_code):
                    issues.append(self.env._(
                        "These products have no Internal Reference: %(products)s.",
                        products=no_reference.mapped('display_name'),
                    ))
                if short_name := lines.product_id.filtered(lambda product: len(product.name or '') < 2):
                    issues.append(self.env._(
                        "These products need a name of two characters at least: %(products)s.",
                        products=short_name.mapped('display_name'),
                    ))
                if no_reason := lines.tax_ids.filtered(lambda tax: tax._l10n_pt_lacks_exemption_reason()):
                    issues.append(self.env._(
                        "These taxes charge nothing and have no VAT exemption reason: %(taxes)s.",
                        taxes=no_reason.mapped('name'),
                    ))
                company = move.company_id
                if not company._l10n_pt_has_valid_vat():
                    issues.append(self.env._("The company's VAT is missing or invalid: it should read like PT123456789."))
                if company.zip and not re.fullmatch(PT_POSTAL_CODE_RE, company.zip):
                    issues.append(self.env._("The company's postal code should read like 1234-789."))
            move.l10n_pt_saft_missing_data = "\n".join(issues) or False

    @api.depends('country_code', 'move_type')
    def _compute_show_delivery_date(self):
        # EXTENDS 'account'
        # Exported as the SAF-T (PT) TaxPointDate (Despacho 8632/2014 3.2.12).
        super()._compute_show_delivery_date()
        for move in self.filtered(lambda m: m.country_code == 'PT'):
            move.show_delivery_date = move.is_sale_document()

    @api.depends('state', 'l10n_pt_document_number')
    def _compute_show_reset_to_draft_button(self):
        super()._compute_show_reset_to_draft_button()
        for move in self:
            # An issued document is cancelled, never reset to draft: it stays in the hash chain.
            if move.l10n_pt_document_number:
                move.show_reset_to_draft_button = False

    ####################################
    # ONCHANGE
    ####################################

    @api.onchange('name')
    def _onchange_l10n_pt_name(self):
        if self._l10n_pt_country_ok() and self.name and not re.match(L10N_PT_DOCUMENT_NUMBER_RE, self.name):
            raise ValidationError(self.env._(
                "The document number (%s) is invalid. It must start with the internal code of the document type, "
                "a space, the name of the series followed by a single slash and the number of the "
                "document within the series (e.g. INV 2025A/1).",
                self.name,
            ))

    ####################################
    # CRUD
    ####################################

    def write(self, vals):
        self._l10n_pt_check_write(vals)
        return super().write(vals)

    def _l10n_pt_check_write(self, vals):
        # Changing the series of a numbered document would leave a gap in it.
        if 'l10n_pt_at_series_id' in vals and self.filtered(lambda m: (
            (m.state in ('posted', 'cancel') or m._l10n_pt_is_numbered())
            and self._field_will_change(m, vals, 'l10n_pt_at_series_id')
        )):
            raise UserError(self.env._("The AT Series of a posted document cannot be changed."))
        # So would changing its number, except when resequencing invoices not issued yet.
        if 'name' in vals and not self.env.context.get('l10n_pt_resequence') and self.filtered(lambda m: (
            m._l10n_pt_country_ok() and m._l10n_pt_is_numbered() and self._field_will_change(m, vals, 'name')
        )):
            raise UserError(self.env._("The number of a Portuguese invoice is taken in its AT series and cannot be changed."))
        # Exported as the TaxPointDate.
        if 'delivery_date' in vals and self.filtered(lambda m: (
            m.l10n_pt_document_number
            and m.country_code == 'PT'
            and m.delivery_date != fields.Date.to_date(vals['delivery_date'])
        )):
            raise UserError(self.env._("The delivery date of an issued Portuguese document cannot be changed."))
        if transport_fields := L10N_PT_TRANSPORT_FIELDS & vals.keys():
            if self.filtered(lambda m: (
                m.l10n_pt_document_number
                and m.country_code == 'PT'
                and (m.l10n_pt_is_transport_document or vals.get('l10n_pt_is_transport_document'))
                and any(self._field_will_change(m, vals, name) for name in transport_fields)
            )):
                raise UserError(self.env._(
                    "What an issued Portuguese invoice states as transport document (loading and unloading "
                    "places, start of transport) cannot be changed.",
                ))
        # The invoice a note rectifies is stated in it (CIVA art. 36(6)) and exported in the SAF-T (PT), and its
        # limits were checked against that invoice (Despacho 8632/2014 1.11, 3.2.7).
        if rectification_fields := L10N_PT_RECTIFICATION_FIELDS & vals.keys():
            if self.filtered(lambda m: (
                (m.state != 'draft' or m.l10n_pt_document_number)
                and m._l10n_pt_country_ok()
                and any(self._field_will_change(m, vals, name) for name in rectification_fields)
            )):
                raise UserError(self.env._(
                    "The invoice a posted Portuguese credit or debit note rectifies, and the reason, cannot be changed.",
                ))

    def _l10n_pt_issued_locked_fields(self):
        # EXTENDS l10n_pt_certification (mixin)
        # Core locks the dates and the currency of a posted move only, and by a context key any client can send.
        return super()._l10n_pt_issued_locked_fields() | {
            'currency_id', 'date', 'fiscal_position_id', 'invoice_currency_rate', 'sequence_number', 'sequence_prefix',
        }

    def _l10n_pt_is_state_locked(self, new_state):
        # EXTENDS l10n_pt_certification (mixin)
        # Only `button_cancel` changes the state of an issued invoice, through a transient draft.
        return not self._l10n_pt_is_annulling()

    ####################################
    # PT DOCUMENT MIXINS HOOKS
    ####################################

    def _l10n_pt_country_ok(self):
        self.ensure_one()
        return self.country_code == 'PT' and self.is_sale_document(include_receipts=True)

    def _l10n_pt_get_document_date(self):
        # Not `date`: an undated invoice is dated the day it is posted, not the day it was drafted.
        self.ensure_one()
        return self.invoice_date or fields.Date.context_today(self)

    def _l10n_pt_get_responsible_issuer(self):
        # When no person issues the invoice (e.g. an online payment's post-processing).
        self.ensure_one()
        return self._l10n_pt_first_person(self.invoice_user_id)

    def _l10n_pt_get_document_type(self):
        self.ensure_one()
        if 'debit_origin_id' in self._fields and self.debit_origin_id:  # noqa: OLS03028
            return 'debit_note'
        return self.move_type

    def _l10n_pt_get_lines(self):
        return self.invoice_line_ids.filtered(lambda line: line.display_type == 'product')

    def _l10n_pt_get_saft_doc_type(self):
        self.ensure_one()
        return AT_SERIES_TYPE_SAFT_TYPE_MAP[self.l10n_pt_document_type]

    def _l10n_pt_qr_rate_date(self):
        # `O:` must equal the signed total, `amount_total_signed`, which core converts at the invoice date, else
        # at the accounting date (`account.move.line._compute_currency_rate`).
        self.ensure_one()
        return self.invoice_date or self.date

    def _l10n_pt_qr_get_totals(self):
        self.ensure_one()
        return (
            self._l10n_pt_qr_format_amount(self.tax_totals['tax_amount_currency']),
            self._l10n_pt_qr_format_amount(self.tax_totals['total_amount_currency']),
        )

    def _l10n_pt_get_gross_total(self):
        # A foreign-currency document is signed over its counter value in EUR, as exported in the SAF-T (PT).
        self.ensure_one()
        return abs(self.amount_total_signed)

    def _l10n_pt_assign_document_number(self, number):
        # Posting takes the number, as the name; it becomes the document number when issued (`_l10n_pt_issue`).
        self.ensure_one()
        self.name = number

    def _l10n_pt_is_numbered(self):
        # EXTENDS l10n_pt_certification (mixin)
        # Numbered when posted, before it is issued; `posted_before` holds through a reset to draft.
        return super()._l10n_pt_is_numbered() or bool(self.posted_before and self.l10n_pt_at_series_id)

    @api.model
    def _l10n_pt_numbered_domain(self):
        # EXTENDS l10n_pt_certification (mixin)
        return super()._l10n_pt_numbered_domain() | (Domain('posted_before', '=', True) & Domain('l10n_pt_at_series_id', '!=', False))

    ####################################
    # CORE OVERRIDES
    ####################################

    def _post(self, soft=True):
        """
        A PT invoice takes its number in its AT series when posted, but is only issued (given its document
        number and signed) when first generated for the customer (`_l10n_pt_issue`).
        """
        today = fields.Date.context_today(self)
        pt_moves = self.filtered(lambda m: m._l10n_pt_country_ok()).sorted('invoice_date')
        # A soft post leaves future-dated moves in draft: they take no number yet.
        to_number = pt_moves.filtered(lambda m: not m._l10n_pt_is_numbered() and not (soft and m.date > today))
        for move in pt_moves:
            if move in to_number:
                if move._l10n_pt_is_invoice_receipt():
                    move.l10n_pt_document_type = 'out_invoice_receipt'
                if not move.l10n_pt_at_series_id or not move.invoice_date:
                    # Pick up a series created since the move was computed, or the one valid today for an undated draft.
                    move._compute_l10n_pt_at_series_id()
            if not move.l10n_pt_at_series_id:
                raise move._l10n_pt_missing_at_series_warning()

        pt_moves._check_l10n_pt_lines()
        pt_moves._check_l10n_pt_at_series_id()
        pt_moves._check_l10n_pt_transport_document()
        pt_moves._check_l10n_pt_dates()
        to_number._l10n_pt_take_series_numbers()
        pt_moves._check_l10n_pt_reversal()
        posted = super()._post(soft)
        if self.env.context.get('l10n_pt_issue_automatically'):
            posted._l10n_pt_issue()
        return posted

    def _deduce_sequence_number_reset(self, name):
        # EXTENDS account
        # An AT series counts on until it ends, whatever year or month core would read in its name ("LOJA01", "2025").
        at_series = self.l10n_pt_at_series_id
        if at_series and (name or '').startswith(f'{at_series.document_identifier}/'):
            return 'never'
        return super()._deduce_sequence_number_reset(name)

    def _get_last_sequence_domain(self, relaxed=False):
        # EXTENDS account
        if self.l10n_pt_at_series_id:
            return "WHERE l10n_pt_at_series_id = %(at_series_id)s AND name != '/'", {'at_series_id': self.l10n_pt_at_series_id.id}
        return super()._get_last_sequence_domain(relaxed)

    def _get_starting_sequence(self):
        self.ensure_one()
        if self._l10n_pt_country_ok():
            if self.l10n_pt_at_series_id:
                return f"{self.l10n_pt_at_series_id.document_identifier}/00000"
            standard = super()._get_starting_sequence()
            if self.l10n_pt_document_type == 'out_receipt':
                standard = 'S' + standard
            elif self.l10n_pt_document_type == 'out_invoice_receipt':
                standard = 'REC' + standard
            if re.match(r'^[A-Z0-9]+/\d.+/\d+$', standard):  # "INV/2026/00000" → "INV 2026/00000"
                return standard.replace('/', ' ', 1)
            return standard
        return super()._get_starting_sequence()

    def _l10n_pt_is_annulling(self):
        """Whether `button_cancel` is annulling the moves of this environment (see `BYPASS_HASH_CHECK`)."""
        return self.env.context.get('l10n_pt_bypass_hash_check') is BYPASS_HASH_CHECK

    def _check_draftable(self):
        # EXTENDS account
        # An issued PT document is annulled through a transient draft (`button_cancel`): skip core's refusal of
        # hashed moves for it, and keep every check for any other move met while annulling.
        if self._l10n_pt_is_annulling():
            return super(AccountMove, self.filtered(lambda m: not m._l10n_pt_country_ok()))._check_draftable()
        return super()._check_draftable()

    def button_draft(self):
        # EXTENDS account
        if not self._l10n_pt_is_annulling() and self._l10n_pt_issued():
            raise UserError(self.env._("You cannot reset to draft a Portuguese certified document with a document number."))
        return super().button_draft()

    def button_cancel(self):
        """A numbered invoice is annulled, not discarded: it is issued as cancelled, so its series keeps no gap."""
        pt_moves = self.filtered(lambda m: m._l10n_pt_country_ok())
        if not pt_moves:
            return super().button_cancel()
        if pt_moves.filtered(lambda m: m.payment_state == 'reversed' or m.state == 'cancel'):
            raise UserError(self.env._("You cannot cancel an invoice that has already been fully reversed or cancelled."))
        # A document is annulled only once the notes rectifying it are (Despacho 8632/2014 3.3.8).
        rectifying = pt_moves.reversal_move_ids
        if 'debit_note_ids' in self._fields:
            rectifying |= pt_moves.debit_note_ids  # noqa: OLS03028
        if rectifying := rectifying.filtered(lambda m: m.state == 'posted'):
            raise UserError(self.env._(
                "You cannot cancel an invoice while a credit or debit note rectifies it. Cancel %(notes)s first.",
                notes=rectifying.mapped('name'),
            ))
        if others := self - pt_moves:
            super(AccountMove, others).button_cancel()
        # An invoice reset to draft is signed as it now reads: check it as posting would.
        numbered_drafts = pt_moves.filtered(lambda m: m.state == 'draft' and m._l10n_pt_is_numbered())
        numbered_drafts.filtered(lambda m: not m.invoice_date).invoice_date = fields.Date.context_today(self)
        numbered_drafts._check_l10n_pt_lines()
        numbered_drafts._check_l10n_pt_dates()
        # Let signed moves through the transient draft. The flag stays on this call: what follows runs without it.
        annulling = pt_moves.with_context(l10n_pt_bypass_hash_check=BYPASS_HASH_CHECK)
        res = super(AccountMove, annulling).button_cancel()
        cancelled = pt_moves.filtered(lambda m: m.state == 'cancel')
        cancelled._l10n_pt_issue()
        cancelled._l10n_pt_record_cancellation()
        return res

    def _refunds_origin_required(self):
        if self.country_code == 'PT':
            return True
        return super()._refunds_origin_required()

    def _get_name_invoice_report(self):
        self.ensure_one()
        if self._l10n_pt_country_ok():
            return 'l10n_pt_certification.report_invoice_document'
        return super()._get_name_invoice_report()

    def _l10n_pt_get_invoice_legal_document(self):
        """Render the invoice PDF rather than read core's stored one: rendering marks this print's version."""
        filename = self._get_invoice_report_filename()
        if self.env.context.get('l10n_pt_legal_document_exists_only'):
            # See `get_extra_print_items`.
            return {'filename': filename, 'filetype': 'pdf', 'content': None}
        content, report_type = self.env['ir.actions.report'].with_company(self.company_id) \
            ._pre_render_qweb_pdf('account.report_invoice_with_payments', self.ids)
        content_by_id = self.env['ir.actions.report']._get_splitted_report(
            'account.report_invoice_with_payments', content, report_type,
        )
        return {
            'filename': filename,
            'filetype': 'pdf',
            'content': content_by_id[self.id],
        }

    def _get_invoice_legal_documents(self, filetype, allow_fallback=False):
        # EXTENDS account
        self.ensure_one()
        if filetype == 'pdf' and self._l10n_pt_country_ok():
            return self._l10n_pt_get_invoice_legal_document()
        return super()._get_invoice_legal_documents(filetype, allow_fallback=allow_fallback)

    def _get_invoice_legal_documents_all(self, allow_fallback=False):
        # EXTENDS account
        # No fallback is asked of core: its pro-forma would render the PT invoice too.
        self.ensure_one()
        if not self._l10n_pt_country_ok():
            return super()._get_invoice_legal_documents_all(allow_fallback=allow_fallback)
        others = [
            document for document in super()._get_invoice_legal_documents_all() or []
            if document['filetype'] not in ('pdf', 'application/pdf')
        ]
        return [self._l10n_pt_get_invoice_legal_document(), *others]

    def _get_invoice_proforma_pdf_report_filename(self):
        # EXTENDS account
        # An issued invoice is never rendered as a pro-forma, so its file is not named as one.
        if self._l10n_pt_issued():
            return self._get_invoice_report_filename()
        return super()._get_invoice_proforma_pdf_report_filename()

    def get_extra_print_items(self):
        # EXTENDS account
        # Core only checks that each move has a document: rendering it would be slow and count as a print.
        return super(AccountMove, self.with_context(l10n_pt_legal_document_exists_only=True)).get_extra_print_items()

    ####################################
    # ACTIONS
    ####################################

    def action_reverse(self):
        if self.filtered(lambda m: m._l10n_pt_country_ok() and (m.payment_state == 'reversed' or m.state == 'cancel')):
            raise UserError(self.env._("You cannot reverse an invoice that has already been fully reversed or cancelled."))
        return super().action_reverse()

    def preview_invoice(self):
        """A preview issues the invoice: PT forbids printing a document before its completion and signing."""
        self._l10n_pt_issue()
        return super().preview_invoice()

    def action_print_pdf(self):
        """PT requirement: reprinting a document needs a reason."""
        self.ensure_one()
        if (
            self._l10n_pt_country_ok()
            and self.l10n_pt_print_version
            and not self.env.context.get('l10n_pt_has_reprint_reason')
        ):
            return self.env['ir.actions.act_window']._for_xml_id('l10n_pt_certification.action_open_reprint_wizard')
        return super().action_print_pdf()

    ####################################
    # ISSUING
    ####################################

    def _l10n_pt_is_invoice_receipt(self):
        """Whether the invoice is paid when issued: it is then an invoice-receipt (FR), its own receipt."""
        self.ensure_one()
        return self._l10n_pt_country_ok() and self.move_type == 'out_invoice' and self._l10n_pt_is_paid_at_issue()

    def _l10n_pt_is_paid_at_issue(self):
        """Whether the PT customer invoice is paid when issued. To extend where it is paid otherwise."""
        self.ensure_one()
        if self.payment_state == 'paid':
            return True
        payments = self.matched_payment_ids.filtered(
            # A payment with a receipt of its own (RG) is not receipted again by an FR.
            lambda p: p.state in ('in_process', 'paid') and p.payment_type == 'inbound' and not p.l10n_pt_document_number,
        )
        if not payments:
            return False
        total_paid = sum(
            payment.currency_id._convert(
                payment.amount,
                self.currency_id,
                self.company_id,
                payment.date or self.invoice_date or fields.Date.context_today(self),
            )
            for payment in payments
        )
        return self.currency_id.compare_amounts(total_paid, self.amount_total) >= 0

    def _l10n_pt_issue(self):
        """
        Issue the numbered PT invoices of ``self``: their name becomes their document number, and they are signed
        (FAQ R23, Despacho 8632/2014 2.1.1). Each signature chains to the previous one, so the earlier unissued
        invoices of their series are issued with them.
        """
        to_issue = self.filtered(lambda m: (
            m.state in ('posted', 'cancel')
            and m._l10n_pt_country_ok()
            and not m.l10n_pt_document_number
            and m._l10n_pt_is_numbered()
        ))
        if not to_issue:
            return
        # sudo: whoever generates an invoice issues it (a salesperson, a cron), and a series shared across branches
        # holds invoices of companies the user may not see.
        to_issue = to_issue.sudo() | self.env['account.move'].sudo().search(
            Domain.OR(
                Domain('l10n_pt_at_series_id', '=', at_series.id)
                & Domain('sequence_number', '<', max(moves.mapped('sequence_number')))
                for at_series, moves in to_issue.grouped('l10n_pt_at_series_id').items()
            )
            & self._l10n_pt_numbered_domain()
            & Domain('state', 'in', ('posted', 'cancel'))
            & Domain('l10n_pt_document_number', '=', False),
        )
        to_issue._l10n_pt_check_series_continuity()
        to_issue.company_id._l10n_pt_check_company_vat()
        for move in to_issue:
            move.l10n_pt_document_number = move.name
        to_issue._l10n_pt_record_issue()
        to_issue._check_l10n_pt_document_number()
        # Sign in each invoice's own company, which `_get_move_hash_domain` reads, and in number order, the order
        # core locks a sequence prefix in: the invoices of a shared series may alternate between companies.
        in_number_order = to_issue.sorted(lambda m: (m.l10n_pt_at_series_id.id, m.sequence_number))
        for company, moves in groupby(in_number_order, key=lambda m: m.company_id):
            moves = to_issue.browse().concat(*moves)
            if company.id not in self.env.user._get_company_ids():
                # Core logs the signing as the user, who may not access this branch: log it as the system.
                moves = moves.with_user(SUPERUSER_ID)
            moves.with_company(company).button_hash()
        if unsigned := to_issue.filtered(lambda m: not m.inalterable_hash):
            raise UserError(self.env._("These invoices could not be signed: %(invoices)s", invoices=unsigned.mapped('name')))

    def _l10n_pt_check_series_continuity(self):
        """Signatures chain in number order and a series has no gap (Despacho 8632/2014 1.6, 2.2.1)."""
        # sudo: a series shared across branches holds invoices of companies the user may not see.
        moves_sudo = self.env['account.move'].sudo()
        last_issued_numbers = dict(moves_sudo._read_group(
            [('l10n_pt_at_series_id', 'in', self.l10n_pt_at_series_id.ids), ('l10n_pt_document_number', '!=', False)],
            groupby=['l10n_pt_at_series_id'],
            aggregates=['sequence_number:max'],
        ))
        missing_by_series = {}
        for at_series, moves in self.grouped('l10n_pt_at_series_id').items():
            numbers = set(moves.mapped('sequence_number'))
            first_missing = (last_issued_numbers.get(at_series) or 0) + 1
            if missing := set(range(first_missing, max(numbers))) - numbers:
                missing_by_series[at_series] = missing
        if not missing_by_series:
            return
        waiting = moves_sudo.search([
            ('l10n_pt_at_series_id', 'in', [series.id for series in missing_by_series]),
            *self._l10n_pt_numbered_domain(),
            ('l10n_pt_document_number', '=', False),
            ('sequence_number', 'in', list(set().union(*missing_by_series.values()))),
        ], order='sequence_number')
        messages = []
        for at_series, missing in missing_by_series.items():
            series_waiting = waiting.filtered(lambda m: m.l10n_pt_at_series_id == at_series and m.sequence_number in missing)
            if series_waiting:
                messages.append(self.env._(
                    "Issue %(invoices)s first: the invoices of a series are issued in the order of their numbers.",
                    invoices=series_waiting.mapped('name'),
                ))
            if lost := missing - set(series_waiting.mapped('sequence_number')):
                messages.append(self.env._(
                    "The AT series %(series)s has a gap: no invoice holds the numbers %(numbers)s. "
                    "Resequence the invoices not issued yet that follow them to close it.",
                    series=at_series.document_identifier,
                    numbers=[str(number) for number in sorted(lost)],
                ))
        raise UserError("\n".join(messages))

    def _l10n_pt_ensure_issued(self, needed_by):
        """
        Refuse to go on while PT invoices of ``self`` are not issued, or issue them under the context key
        ``l10n_pt_issue_automatically`` (PoS, online payments).

        :param needed_by: what needs them to be issued, e.g. "A credit note", for the error
        """
        unissued = self.filtered(lambda m: m._l10n_pt_country_ok() and not m.l10n_pt_document_number)
        if unissued and self.env.context.get('l10n_pt_issue_automatically'):
            unissued._l10n_pt_issue()
            unissued = unissued.filtered(lambda m: not m.l10n_pt_document_number)
        if unissued:
            raise UserError(self.env._(
                "%(needed_by)s needs these invoices to be issued first: %(invoices)s. "
                "An invoice is issued when it is first printed, sent or previewed.",
                needed_by=needed_by,
                invoices=unissued.mapped('display_name'),
            ))

    ####################################
    # CHECKS
    ####################################

    def _check_l10n_pt_dates(self):
        # EXTENDS l10n_pt_certification (mixin)
        # An invoice reset to draft keeps its number: its date must stay between those of its neighbours.
        renumbered = self.filtered(lambda m: m._l10n_pt_country_ok() and m.l10n_pt_at_series_id and m._l10n_pt_is_numbered())
        super(AccountMove, self - renumbered)._check_l10n_pt_dates()
        if not renumbered:
            return
        # sudo: the chronology covers every invoice of the series, whatever the user may see.
        neighbours = self.sudo().search([
            ('l10n_pt_at_series_id', 'in', renumbered.l10n_pt_at_series_id.ids),
            *self._l10n_pt_numbered_domain(),
            ('sequence_number', 'in', list({
                number for move in renumbered for number in (move.sequence_number - 1, move.sequence_number + 1)
            })),
        ])
        dates = {(m.l10n_pt_at_series_id, m.sequence_number): m._l10n_pt_get_document_date() for m in neighbours}
        for move in renumbered:
            date = move._l10n_pt_get_document_date()
            if not move.l10n_pt_at_series_id._l10n_pt_is_valid_on(date):
                raise UserError(self.env._(
                    "%(invoice)s keeps its number in the AT series %(series)s, which does not cover its date, %(date)s.",
                    invoice=move.name,
                    series=move.l10n_pt_at_series_id.display_name,
                    date=format_date(self.env, date),
                ))
            previous_date = dates.get((move.l10n_pt_at_series_id, move.sequence_number - 1))
            next_date = dates.get((move.l10n_pt_at_series_id, move.sequence_number + 1))
            if (previous_date and date < previous_date) or (next_date and date > next_date):
                raise UserError(self.env._(
                    "%(invoice)s keeps its number in the AT series %(series)s: its date must stay between "
                    "those of the invoices numbered right before and after it (%(previous)s, %(next)s).",
                    invoice=move.name,
                    series=move.l10n_pt_at_series_id.display_name,
                    previous=(previous_date and format_date(self.env, previous_date)) or "-",
                    next=(next_date and format_date(self.env, next_date)) or "-",
                ))

    def _l10n_pt_get_unloading_partner(self):
        """Where the goods of a transport document are unloaded."""
        self.ensure_one()
        return self.partner_shipping_id

    def _check_l10n_pt_transport_document(self):
        """
        Refuse to post an invoice as transport document unless it can be one (RBC art. 4): an FT or FR (the
        content of CIVA art. 36(5)), with full addresses, starting in the future, unloaded in Portugal (art. 3).
        """
        reasons = [
            self.env._(
                "%(document)s (%(partner)s): %(reasons)s",
                document=move.display_name,
                partner=move.partner_id.display_name,
                reasons=move_reasons,
            )
            for move in self.filtered('l10n_pt_is_transport_document')
            if (move_reasons := move._l10n_pt_get_transport_document_issues())
        ]
        if reasons:
            raise UserError(self.env._(
                "These documents cannot be posted as transport documents:\n%(reasons)s",
                reasons="\n".join(reasons),
            ))

    def _l10n_pt_get_transport_document_issues(self):
        self.ensure_one()
        issues = []
        if self.move_type != 'out_invoice':
            issues.append(self.env._("only an invoice (FT, FR) can be the transport document"))
        start = self.l10n_pt_start_transport_date
        if not start:
            issues.append(self.env._("no Start of Transport was entered"))
        elif start <= fields.Datetime.now():
            issues.append(self.env._(
                "its Start of Transport, %(date)s, has passed",
                date=format_datetime(self.env, start, tz=self.company_id._l10n_pt_get_legal_tz(), dt_format='dd-MM-yyyy HH:mm'),
            ))
        unloading = self._l10n_pt_get_unloading_partner()
        places = {
            self.env._("Loading Place"): self.l10n_pt_loading_partner_id,
            self.env._("Unloading Place"): unloading,
        }
        for label, place in places.items():
            if not place:
                issues.append(self.env._("no %(place)s was entered", place=label))
            elif missing := [
                name for name, value in (
                    (self.env._("street"), place.street),
                    (self.env._("city"), place.city),
                    (self.env._("country"), place.country_id),
                ) if not value
            ]:
                issues.append(self.env._(
                    "its %(place)s, %(partner)s, has no %(missing)s",
                    place=label, partner=place.display_name, missing=missing,
                ))
        if unloading.country_id and unloading.country_id.code != 'PT':
            issues.append(self.env._(
                "its Unloading Place is not in Portugal: goods sent abroad do not travel with a Portuguese transport document",
            ))
        return issues

    def _check_l10n_pt_lines(self):
        """What the lines must state before their invoice is numbered or annulled."""
        for move in self:
            move._check_l10n_pt_simplified_invoice_limit()
            move._check_l10n_pt_lines_taxes()
            move._check_l10n_pt_lines_products()

    def _check_l10n_pt_lines_products(self):
        """The SAF-T (PT) needs lines, each with a ProductCode, and an issued document cannot be corrected."""
        self.ensure_one()
        if not self._l10n_pt_country_ok():
            return
        lines = self._l10n_pt_get_lines()
        if not lines:
            raise UserError(self.env._("A Portuguese invoice needs at least one product line."))
        if lines := lines.filtered(lambda line: not line.product_id):
            raise UserError(self.env._(
                "Every line of a Portuguese invoice needs a product, which the SAF-T (PT) exports as its "
                "product code. Set one on these lines: %(lines)s",
                lines=lines.mapped(lambda line: line.name or '/'),
            ))

    def _check_l10n_pt_simplified_invoice_limit(self):
        self.ensure_one()
        if not self._l10n_pt_country_ok() or self.move_type != 'out_receipt':
            return

        total_amount_in_eur = self.currency_id._convert(
            self.amount_total,
            self.env.ref('base.EUR'),
            self.company_id,
            self.invoice_date or fields.Date.context_today(self),
        )
        limit = self._l10n_pt_simplified_invoice_limit(self._l10n_pt_get_lines())
        if total_amount_in_eur > limit:
            raise UserError(self.env._(
                "A sales receipt (simplified invoice) cannot exceed %(limit)s EUR. "
                "Please issue a regular invoice instead.",
                limit=float_repr(limit, 2),
            ))

    @api.model
    def _l10n_pt_simplified_invoice_limit(self, lines):
        """
        The EUR limit of a simplified invoice: 1000 for goods, 100 as soon as a service is involved (CIVA art. 40(1)).

        :param lines: any records with ``product_id`` and ``tax_ids``
        """
        # Without product type nor tax scope, assume a service, to be safe.
        has_services = any(
            (
                line.product_id.type == 'service'
                or line.tax_ids.filtered(lambda t: t.tax_scope == 'service')
                or (
                    not line.product_id.type
                    and not line.tax_ids.filtered(lambda t: t.tax_scope)
                )
            )
            for line in lines
        )
        return PT_SIMPLIFIED_INVOICE_SERVICES_LIMIT if has_services else PT_SIMPLIFIED_INVOICE_GOODS_LIMIT

    def _check_l10n_pt_reversal(self):
        pt_moves = self.filtered(lambda m: m._l10n_pt_country_ok())
        if any(m.move_type == 'out_refund' and not m.reversed_entry_id for m in pt_moves):
            raise UserError(self.env._("You cannot post a credit note without referencing the original invoice."))
        # A note references the document number of the invoice it rectifies, which must still be in force
        # (Despacho 8632/2014 3.3.7).
        origins = pt_moves.filtered(lambda m: m.move_type == 'out_refund').reversed_entry_id
        origins._l10n_pt_ensure_issued(self.env._("A credit note"))
        if 'debit_origin_id' in self._fields:
            pt_moves.debit_origin_id._l10n_pt_ensure_issued(self.env._("A debit note"))  # noqa: OLS03028
            origins |= pt_moves.debit_origin_id  # noqa: OLS03028
        if annulled := origins.filtered(lambda m: m.state == 'cancel'):
            raise UserError(self.env._(
                "A credit or debit note cannot rectify an annulled document: %(documents)s.",
                documents=annulled.mapped('display_name'),
            ))
        pt_moves._check_l10n_pt_origin_customer()
        # Exchange rates would blur the limits of the credit notes, which core only checks within one currency
        # (Despacho 8632/2014 3.2.7).
        if other_currency := pt_moves.filtered(lambda m: m.move_type == 'out_refund' and m.currency_id != m.reversed_entry_id.currency_id):
            raise UserError(self.env._(
                "A credit note must be in the currency of the invoice it rectifies:\n%(notes)s",
                notes="\n".join(
                    self.env._(
                        "%(note)s is in %(currency)s, %(invoice)s in %(invoice_currency)s",
                        note=note.display_name,
                        currency=note.currency_id.name,
                        invoice=note.reversed_entry_id.display_name,
                        invoice_currency=note.reversed_entry_id.currency_id.name,
                    )
                    for note in other_currency
                ),
            ))
        pt_moves._check_reversal_amounts_and_quantities(only_reconciled=False)

    def _check_l10n_pt_origin_customer(self):
        """
        Refuse a credit or debit note to another customer than that of the invoice it rectifies (CIVA art. 36(6)).
        A buyer the invoice does not identify may be identified in the note: core requires a customer on a credit
        note, not on a sales receipt.
        """
        final_consumer = self.env['res.partner']._l10n_pt_final_consumer()
        issues = []
        for move in self:
            origin = move.reversed_entry_id
            if 'debit_origin_id' in self._fields:
                origin |= move.debit_origin_id  # noqa: OLS03028
            for invoice in origin:
                customer = invoice.commercial_partner_id
                if customer and customer not in (final_consumer, move.commercial_partner_id):
                    issues.append(self.env._(
                        "%(note)s is to %(customer)s, %(invoice)s to %(invoice_customer)s",
                        note=move.display_name,
                        customer=move.commercial_partner_id.display_name,
                        invoice=invoice.display_name,
                        invoice_customer=customer.display_name,
                    ))
        if issues:
            raise UserError(self.env._(
                "A credit or debit note must be to the customer of the invoice it rectifies:\n%(notes)s",
                notes="\n".join(issues),
            ))

    ####################################
    # AT SERIES
    ####################################

    def _l10n_pt_missing_at_series_warning(self):
        """Offer to create the missing series, prefilled: the AT must validate it before a document is issued."""
        self.ensure_one()
        vals = self._l10n_pt_prepare_at_series_vals()
        document_type_name = dict(self._fields['l10n_pt_document_type']._description_selection(self.env)).get(vals['document_type'])
        return RedirectWarning(
            self.env._(
                "There is no AT series for %(document_type)s in the journal %(journal)s on %(date)s. "
                "Create it, and communicate it to the AT, before issuing this document.",
                document_type=document_type_name,
                journal=self.journal_id.display_name,
                date=fields.Date.to_string(self._l10n_pt_get_document_date()),
            ),
            self.env['l10n_pt.at.series']._l10n_pt_action_new([vals['document_type']], **vals),
            self.env._('Create the AT Series'),
        )

    def _l10n_pt_deduce_series_name(self):
        """
        Deduce from the move's sequence the AT series it needs.

        :return: ``(prefix, name, date_start, date_end)``
        """
        self.ensure_one()

        if self.name and self.name != '/':
            seq_source = self.name
        else:
            seq_source = self._get_starting_sequence()

        _, format_values = self._get_sequence_format_param(seq_source)

        prefix1 = format_values.get('prefix1', '')
        prefix = re.sub(r'[^a-zA-Z0-9]', '', prefix1.strip())

        sequence_number_reset = self._deduce_sequence_number_reset(seq_source)
        date_start, date_end, forced_year_start, forced_year_end = self._get_sequence_date_range(sequence_number_reset)

        year = forced_year_start or format_values.get('year') or date_start.year
        year_end = forced_year_end or format_values.get('year_end') or ''

        month = str(format_values.get('month', '00')).zfill(2)

        if sequence_number_reset == 'month':
            series_name = f"{year}{month}"
        elif sequence_number_reset == 'year_range_month':
            series_name = f"{year}{year_end}{month}"
        elif sequence_number_reset == 'year_range':
            series_name = f"{year}{year_end}"
        elif sequence_number_reset == 'year':
            series_name = str(year)
        else:
            series_name = f"{prefix}{year}"

        # The sequence regex group (`sequence.mixin`) between the date and the number: its letters are kept.
        suffix_key_map = {
            'year': 'prefix2',
            'month': 'prefix3',
            'year_range': 'prefix3',
            'year_range_month': 'prefix4',
        }
        if suffix_key := suffix_key_map.get(sequence_number_reset):
            raw_suffix = format_values.get(suffix_key, '') or ''
            alpha_suffix = re.sub(r'[^a-zA-Z]', '', raw_suffix)
            series_name = f"{series_name}{alpha_suffix}"
        return prefix, series_name, date_start, date_end

    def _l10n_pt_prepare_at_series_vals(self):
        self.ensure_one()
        prefix, series_name, date_start, date_end = self._l10n_pt_deduce_series_name()
        at_series_model = self.env['l10n_pt.at.series']
        vals = {
            'name': at_series_model._l10n_pt_proposed_name(series_name),
            'prefix': prefix,
            'document_type': self.l10n_pt_document_type,
            'journal_id': self.journal_id.id,
            'company_id': self.company_id.id,
            'date_start': fields.Date.to_string(date_start),
            'date_end': fields.Date.to_string(date_end) if date_end else False,
        }
        # A name is unique per document type (whatever its case) and per prefix within the company, whatever the
        # journal: on a clash, add the journal code.
        # sudo: a clash with any series of the company counts, ended or not, whatever the user may read.
        if at_series_model.sudo().with_context(active_test=False).search_count(
            Domain('company_id', '=', vals['company_id'])
            & Domain('name', '=ilike', vals['name'])
            & (Domain('document_type', '=', vals['document_type']) | Domain('prefix', '=', vals['prefix'])),
            limit=1,
        ):
            vals['name'] = at_series_model._l10n_pt_proposed_name(
                re.sub(r'[^a-zA-Z0-9]', '', self.journal_id.code).upper() + vals['name'],
            )
        return vals

    @api.model
    def _l10n_pt_create_at_series(self, journal, document_type, date):
        """
        Create the AT series ``journal`` needs for ``document_type`` on ``date``, as its form would propose it.
        Unless the AT webservice registers it, it has no validation code yet, and numbering refuses it.
        """
        draft = self.new({
            'move_type': 'out_invoice' if document_type == 'out_invoice_receipt' else document_type,
            'journal_id': journal.id,
            'company_id': journal.company_id.id,
            'date': date,
            'invoice_date': date,
        })
        draft.l10n_pt_document_type = document_type
        draft.l10n_pt_at_series_id = False
        draft.name = '/'
        # sudo: PoS users cannot create series themselves.
        return self.env['l10n_pt.at.series'].sudo().create(draft._l10n_pt_prepare_at_series_vals()).sudo(False)

    ####################################
    # HASH
    ####################################

    def _l10n_pt_is_signed_for_at(self):
        """
        Whether ``self``, one hash chain, is signed for the AT: the documents a PT company issues. Its other
        entries (e.g. vendor bills) are hashed by core.
        """
        return bool(self) and self[0]._l10n_pt_country_ok()

    @api.model
    def _get_move_hash_domain(self, common_domain=False, force_hash=False):
        # EXTENDS account: an annulled invoice stays in the signature chain, so cancelled moves are signed too.
        domain = super()._get_move_hash_domain(common_domain, force_hash)
        if self.env.company.account_fiscal_country_id.code == 'PT':
            domain = domain.map_conditions(
                lambda condition: Domain('state', 'in', ('posted', 'cancel'))
                if (condition.field_expr, condition.operator, condition.value) == ('state', '=', 'posted')
                else condition,
            )
            # Signed when issued (`_l10n_pt_issue`), not when posted.
            return domain & (
                Domain('l10n_pt_document_number', '!=', False)
                | Domain('move_type', 'not in', self.get_sale_types(include_receipts=True))
            )
        return domain

    def _get_integrity_hash_fields(self):
        if not self._l10n_pt_is_signed_for_at():
            return super()._get_integrity_hash_fields()
        return ['invoice_date', 'l10n_pt_hashed_on', 'amount_total_signed', 'move_type', 'name', 'l10n_pt_document_number']

    def _calculate_hashes(self, previous_hash=None):
        if not self._l10n_pt_is_signed_for_at():
            return super()._calculate_hashes(previous_hash=previous_hash)
        # Core chains the full hash ($version$signature); the signature is chained bare.
        return self._l10n_pt_sign(pt_hash_utils.split_inalterable_hash(previous_hash)[1])

    def button_hash(self):
        for move in self:
            if move.l10n_pt_at_series_missing_at_code:
                raise UserError(self.env._(
                    "The AT Series '%(series)s' is missing the AT Validation Code. "
                    "Please register the series with the Autoridade Tributária before sending or printing.",
                    series=move.l10n_pt_at_series_id.display_name,
                ))
        return super().button_hash()

    @api.model
    def _l10n_pt_compute_missing_hashes(self):
        # sudo: the chain holds every issued document of the companies, whatever the user may read.
        all_moves = self.sudo().search([
            ('move_type', 'in', self.get_sale_types(include_receipts=True)),
            ('state', 'in', ('posted', 'cancel')),
            ('l10n_pt_document_number', '!=', False),
            ('inalterable_hash', '=', False),
            ('country_code', '=', 'PT'),
            ('company_id', 'child_of', self.env.companies.root_id.ids),
        ], order='sequence_prefix,sequence_number')
        all_moves.button_hash()
