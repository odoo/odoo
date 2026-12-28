# Part of Odoo. See LICENSE file for full copyright and licensing details.
import hashlib
import json
import logging

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_is_zero, float_round, html2plaintext

from .account_tax import VAT_SPECIAL_POLICY_NAMES
from .l10n_cn_edi_document import (
    BUREAU_STATES,
    FILES_GRACE,
    POLL_ORDER,
    RED_FORM_ACTIVE_STATES,
    RED_FORM_REASONS,
    SUBMISSION_GRACE,
)
from odoo.addons.l10n_cn_edi_yunshui.tools import (
    INVOICE_KIND,
    L10nCnEdiProviderUnreachable,
)
from odoo.addons.phone_validation.tools.phone_validation import phone_format

INVOICE_TYPE_CODES = [
    ('01', '01 Digital Special Invoice (数电专票)'),
    ('02', '02 Digital General Invoice (数电普票)'),
]

EDI_STATES = [
    ('not_sent', 'Not Sent'),
    ('waiting_login', 'Waiting for Login'),
    ('sent', 'Sent'),
    ('issued', 'Issued'),
    ('failed', 'Failed'),
]

_logger = logging.getLogger(__name__)

# The bureau's 发票行性质 (line nature).
LINE_NORMAL, LINE_DISCOUNT, LINE_DISCOUNTED = '0', '1', '2'
# In the API's list, but no longer in use.
OLD_TAX_RATES = {'0.04', '0.11', '0.17'}
# 0.015 and 0.02 are reduced rates (减按): not in the API's list, but Yunshui issues them.
TAX_RATES = {'0', '0.01', '0.015', '0.02', '0.03', '0.04', '0.05', '0.06', '0.09', '0.11', '0.13', '0.17'}


def _amount(value):
    # To the cent, and never "-0.00".
    return f"{float_round(value, 2) or 0.0:.2f}"


def _row_amounts(net, tax):
    return {'sumPrice': _amount(net), 'tax': _amount(tax), 'amount': _amount(net + tax)}


def _net_and_tax(base_line):
    tax_details = base_line['tax_details']
    return (
        tax_details['total_excluded'] + tax_details['delta_total_excluded'],
        sum(tax_data['tax_amount'] for tax_data in tax_details['taxes_data']),
    )


def _decimal(value):
    # Quantities and unit prices: at most 13 decimals and 16 characters.
    decimals = min(13, 15 - len(f"{value:.0f}"))
    return f"{value:.{decimals}f}".rstrip('0').rstrip('.')


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_cn_edi_state = fields.Selection(
        selection=EDI_STATES,
        string="E-Fapiao Status",
        default='not_sent',
        copy=False,
    )
    l10n_cn_edi_invoice_type_code = fields.Selection(
        selection=INVOICE_TYPE_CODES,
        string="Fapiao Type",
        compute='_compute_l10n_cn_edi_invoice_type_code',
        store=True,
        readonly=False,
        precompute=True,
        required=True,
        help="Type of e-Fapiao to issue: '01' for special (专票) or '02' for general (普票).",
    )
    l10n_cn_edi_fapiao_no = fields.Char(string="Fapiao No.", copy=False, index='btree_not_null')
    l10n_cn_edi_fapiao_date = fields.Datetime(string="Fapiao Date", copy=False)
    l10n_cn_edi_xml_id = fields.Many2one(comodel_name='ir.attachment', string="Fapiao XML", compute='_compute_l10n_cn_edi_files')
    l10n_cn_edi_pdf_url = fields.Char(string="Fapiao PDF", compute='_compute_l10n_cn_edi_files')
    l10n_cn_edi_ofd_url = fields.Char(string="Fapiao OFD", compute='_compute_l10n_cn_edi_files')
    l10n_cn_edi_red_form_reason = fields.Selection(
        selection=RED_FORM_REASONS,
        string="Red Form Reason",
        compute='_compute_l10n_cn_edi_red_form_reason',
        store=True,
        readonly=False,
    )
    l10n_cn_edi_document_ids = fields.One2many(
        comodel_name='l10n_cn_edi.document',
        inverse_name='move_id',
        string="E-Fapiao Documents",
    )
    l10n_cn_edi_red_form_required = fields.Boolean(compute='_compute_l10n_cn_edi_red_form_required')
    l10n_cn_edi_date_warning = fields.Char(
        string="Date Consistency Warning",
        compute='_compute_l10n_cn_edi_date_warning',
    )
    l10n_cn_buyer_bank_id = fields.Many2one(
        comodel_name='res.partner.bank',
        string="Customer Bank Account",
        compute='_compute_l10n_cn_buyer_bank_id',
        store=True,
        readonly=False,
        domain="[('partner_id', '=', commercial_partner_id)]",
        help="The customer's bank account to be printed on the e-Fapiao.",
    )
    l10n_cn_edi_red_form_uuid = fields.Char(
        string="Red Form UUID",
        compute='_compute_l10n_cn_edi_latest_red_form',
        compute_sudo=True,
    )
    l10n_cn_edi_red_form_number = fields.Char(
        string="Red Form Number",
        compute='_compute_l10n_cn_edi_latest_red_form',
        compute_sudo=True,
    )
    l10n_cn_edi_red_form_status = fields.Selection(
        selection=[
            ('draft', 'Draft'),
            ('red_form_pending', 'Red Form Pending'),
            ('red_form_confirmed', 'Red Form Confirmed'),
            ('failed', 'Failed'),
            ('cancelled', 'Cancelled'),
        ],
        string="Red Form Status",
        compute='_compute_l10n_cn_edi_latest_red_form',
        compute_sudo=True,
    )
    l10n_cn_edi_red_form_bureau_state = fields.Selection(
        selection=BUREAU_STATES,
        string="Red Form Tax Bureau State",
        compute='_compute_l10n_cn_edi_latest_red_form',
        compute_sudo=True,
    )
    l10n_cn_edi_red_form_amount_untaxed = fields.Float(
        string="Inbound Credit Price",
        compute='_compute_l10n_cn_edi_latest_red_form',
        compute_sudo=True,
    )
    l10n_cn_edi_red_form_amount_tax = fields.Float(
        string="Inbound Credit Tax",
        compute='_compute_l10n_cn_edi_latest_red_form',
        compute_sudo=True,
    )

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type='form', **options):
        # EXTENDS 'base'
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return key + ('CN' in self.env.companies.account_fiscal_country_id.mapped('code'),)

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        # EXTENDS 'base'
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'list' and 'CN' not in self.env.companies.account_fiscal_country_id.mapped('code'):
            for node in arch.xpath("//field[@name='l10n_cn_edi_state']"):
                node.set('column_invisible', '1')
        return arch, view

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------

    @api.depends('l10n_cn_edi_red_form_required')
    def _compute_hide_post_button(self):
        super()._compute_hide_post_button()
        for move in self:
            if move.l10n_cn_edi_red_form_required:
                move.hide_post_button = True

    @api.depends('l10n_cn_edi_document_ids.red_form_reason', 'l10n_cn_edi_document_ids.state')
    def _compute_l10n_cn_edi_red_form_reason(self):
        for move in self:
            latest_doc = move.l10n_cn_edi_document_ids.filtered(
                lambda doc: doc.kind == 'red_form' and doc.state not in ('failed', 'cancelled'),
            ).sorted('id', reverse=True)[:1]
            # Without a red form, the reason is the user's to choose.
            move.l10n_cn_edi_red_form_reason = latest_doc.red_form_reason if latest_doc else move.l10n_cn_edi_red_form_reason

    @api.depends(
        'country_code', 'move_type', 'state', 'l10n_cn_edi_state', 'amount_untaxed', 'amount_tax',
        'reversed_entry_id.l10n_cn_edi_fapiao_no', 'reversed_entry_id.l10n_cn_edi_document_ids.state',
    )
    def _compute_l10n_cn_edi_red_form_required(self):
        for move in self:
            move.l10n_cn_edi_red_form_required = bool(
                move.country_code == 'CN'
                and move.move_type == 'out_refund'
                and move.state == 'draft'
                and move.reversed_entry_id.l10n_cn_edi_fapiao_no
                and move.l10n_cn_edi_state != 'issued'
                # A credit note of a red form the customer raised carries that red fapiao.
                and not move._l10n_cn_edi_matching_inbound_red_form(),
            )

    @api.depends('reversed_entry_id.l10n_cn_edi_fapiao_no', 'l10n_cn_edi_state')
    def _compute_alerts(self):
        # EXTENDS 'account'
        super()._compute_alerts()

    def _get_alerts(self):
        # EXTENDS 'account'
        alerts = super()._get_alerts()
        if (
            self.country_code == 'CN'
            and self.move_type == 'out_refund'
            and self.state == 'draft'
            and self.l10n_cn_edi_state != 'issued'
            and not self.reversed_entry_id.l10n_cn_edi_fapiao_no
            and self.company_id._l10n_cn_edi_is_ready()
        ):
            # Only a red fapiao lowers the VAT the bureau has on record.
            alerts['l10n_cn_edi_credit_note_without_fapiao'] = {
                'level': 'warning',
                'message': self.env._(
                    "No red fapiao will be issued for this credit note: it isn't linked to an invoice with an issued fapiao. "
                    "If the sale has a fapiao, create the credit note from that invoice (Credit Note button) instead.",
                ),
            }
        return alerts

    @api.depends(
        'l10n_cn_edi_fapiao_no', 'reversed_entry_id', 'l10n_cn_edi_document_ids.fapiao_no',
        'l10n_cn_edi_document_ids.xml_id', 'l10n_cn_edi_document_ids.pdf_url', 'l10n_cn_edi_document_ids.ofd_url',
    )
    def _compute_l10n_cn_edi_files(self):
        for move in self:
            # The red form the other party raised, whose red fapiao the credit note carries, stays on the invoice.
            documents = move.l10n_cn_edi_document_ids | move.reversed_entry_id.l10n_cn_edi_document_ids
            document = documents.filtered(lambda doc: doc.fapiao_no and doc.fapiao_no == move.l10n_cn_edi_fapiao_no)[:1]
            move.l10n_cn_edi_xml_id = document.xml_id
            move.l10n_cn_edi_pdf_url = document.pdf_url
            move.l10n_cn_edi_ofd_url = document.ofd_url

    @api.depends('invoice_date', 'l10n_cn_edi_fapiao_date', 'l10n_cn_edi_fapiao_no', 'l10n_cn_edi_state', 'state', 'move_type', 'country_code')
    def _compute_l10n_cn_edi_date_warning(self):
        today = fields.Date.context_today(self)
        for move in self:
            move.l10n_cn_edi_date_warning = False
            if (
                move.country_code == 'CN'
                and move.move_type == 'out_invoice'
                and move.state == 'posted'
                and move.l10n_cn_edi_state not in ('sent', 'issued')
                and move.invoice_date
                and move.invoice_date != today
            ):
                # The fapiao is dated the day it is issued.
                move.l10n_cn_edi_date_warning = self.env._(
                    "The Invoice Date isn't today, but the fapiao will be dated the day it's issued. If they should match, reset to draft and change the Invoice Date.",
                )
            elif (
                move.move_type == 'out_refund'
                and move.l10n_cn_edi_fapiao_no
                and move.invoice_date
                and move.l10n_cn_edi_fapiao_date
                and move.invoice_date != fields.Datetime.context_timestamp(move, move.l10n_cn_edi_fapiao_date).date()
            ):
                move.l10n_cn_edi_date_warning = self.env._(
                    "The Invoice Date is different from the Fapiao Date (the day the fapiao was issued). "
                    "Check that this is what you want.",
                )

    @api.depends('fiscal_position_id')
    def _compute_l10n_cn_edi_invoice_type_code(self):
        for move in self:
            move.l10n_cn_edi_invoice_type_code = next(
                (code for code, fiscal_position in move._l10n_cn_edi_fiscal_positions().items()
                 if fiscal_position and fiscal_position == move.fiscal_position_id),
                move.l10n_cn_edi_invoice_type_code or '02',
            )

    @api.onchange('l10n_cn_edi_invoice_type_code')
    def _onchange_l10n_cn_edi_invoice_type_code(self):
        if fiscal_position := self._l10n_cn_edi_fiscal_positions().get(self.l10n_cn_edi_invoice_type_code):
            self.fiscal_position_id = fiscal_position

    def _l10n_cn_edi_fiscal_positions(self):
        """The fiscal positions of l10n_cn that map the taxes to each fapiao type."""
        chart_template = self.env['account.chart.template'].with_company(self.company_id)
        return {
            '01': chart_template.ref('l10n_cn_fp_special', raise_if_not_found=False),
            '02': chart_template.ref('l10n_cn_fp_other', raise_if_not_found=False),
        }

    @api.depends('commercial_partner_id')
    def _compute_l10n_cn_buyer_bank_id(self):
        for move in self:
            move.l10n_cn_buyer_bank_id = move.commercial_partner_id.bank_ids[:1]

    @api.depends(
        'l10n_cn_edi_document_ids.kind',
        'l10n_cn_edi_document_ids.state',
        'l10n_cn_edi_document_ids.bureau_state',
        'l10n_cn_edi_document_ids.red_form_uuid',
        'l10n_cn_edi_document_ids.red_form_number',
        'l10n_cn_edi_document_ids.amount_untaxed',
        'l10n_cn_edi_document_ids.amount_tax',
    )
    def _compute_l10n_cn_edi_latest_red_form(self):
        for move in self:
            # A red fapiao of our own carries the red form the bureau recorded for it.
            latest = move.l10n_cn_edi_document_ids.filtered(
                lambda doc: doc.kind == 'red_form' or doc.red_form_uuid,
            ).sorted('id', reverse=True)[:1]
            move.l10n_cn_edi_red_form_uuid = latest.red_form_uuid
            move.l10n_cn_edi_red_form_number = latest.red_form_number
            move.l10n_cn_edi_red_form_status = latest.state if latest.kind == 'red_form' else False
            move.l10n_cn_edi_red_form_bureau_state = latest.bureau_state
            move.l10n_cn_edi_red_form_amount_untaxed = latest.amount_untaxed
            move.l10n_cn_edi_red_form_amount_tax = latest.amount_tax

    # ------------------------------------------------------------------
    # CRUD and lifecycle guards
    # ------------------------------------------------------------------

    def _l10n_cn_edi_has_active_red_form(self):
        self.ensure_one()
        return any(doc.state in RED_FORM_ACTIVE_STATES for doc in self.l10n_cn_edi_document_ids)

    def _l10n_cn_edi_check_red_lock(self):
        """Refuse to change a draft credit note whose red fapiao is requested or issued."""
        if any(
            move.move_type == 'out_refund'
            and move.state == 'draft'
            and (move.l10n_cn_edi_state in ('sent', 'issued') or move._l10n_cn_edi_has_active_red_form())
            for move in self
        ):
            raise UserError(self.env._("This credit note can't be changed: its red fapiao is being issued or already issued."))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_active_red_forms(self):
        for move in self:
            if move._l10n_cn_edi_has_active_red_form():
                raise UserError(self.env._("This document can't be deleted: it has a red form that is pending or confirmed."))
            if (
                move.move_type == 'out_refund'
                and move.state == 'draft'
                and move.l10n_cn_edi_state in ('sent', 'issued')
            ):
                raise UserError(self.env._("This credit note can't be deleted: its red fapiao is being issued or already issued."))

    def write(self, vals):
        protected_fields = {
            'invoice_line_ids', 'line_ids', 'partner_id', 'l10n_cn_edi_invoice_type_code', 'l10n_cn_buyer_bank_id',
            'invoice_date', 'currency_id', 'narration',
        }
        if protected_fields & vals.keys():
            self._l10n_cn_edi_check_red_lock()
        return super().write(vals)

    def _post(self, soft=True):
        # EXTENDS 'account'
        for move in self.filtered(lambda move: move.move_type == 'out_refund' and move.l10n_cn_edi_state != 'issued'):
            if doc := move._l10n_cn_edi_matching_inbound_red_form():
                move._l10n_cn_edi_carry_red_form(doc)
        for move in self.filtered(lambda move: move.move_type == 'out_refund'):
            if move.l10n_cn_edi_red_form_required:
                raise UserError(self.env._("This credit note can only be confirmed once its red fapiao is issued. Click Issue Red Fapiao: the credit note is confirmed automatically when the red fapiao is issued."))
            if move._l10n_cn_edi_red_amount_mismatch():
                raise UserError(self.env._(
                    "This credit note no longer matches its red fapiao %(fapiao)s. Set its amounts back to those of the red fapiao.",
                    fapiao=move.l10n_cn_edi_fapiao_no or move.l10n_cn_edi_red_form_number,
                ))
        return super()._post(soft=soft)

    def button_cancel(self):
        # EXTENDS 'account'
        if any(move.l10n_cn_edi_state in ('sent', 'issued') or move._l10n_cn_edi_has_active_red_form() for move in self):
            raise UserError(self.env._("This document can't be cancelled: its fapiao or red form is being issued or already issued. To reverse an invoice, create a credit note and issue its red fapiao."))
        return super().button_cancel()

    def button_draft(self):
        # EXTENDS 'account'
        if any(move.l10n_cn_edi_state in ('sent', 'issued') or move._l10n_cn_edi_has_active_red_form() for move in self):
            raise UserError(self.env._(
                "This document can't be reset to draft: its fapiao or red form is being issued or already issued. "
                "To correct an invoice, create a credit note, issue its red fapiao, then create a new invoice.",
            ))
        return super().button_draft()

    def _reverse_moves(self, default_values_list=None, cancel=False):
        # EXTENDS 'account'
        reversals = super()._reverse_moves(default_values_list=default_values_list, cancel=cancel)
        for reversal in reversals.filtered(lambda move: move.l10n_cn_edi_state != 'issued'):
            doc = reversal._l10n_cn_edi_inbound_red_form()
            if not doc:
                continue
            if reversal._l10n_cn_edi_matches_red_form(doc):
                reversal._l10n_cn_edi_carry_red_form(doc)
            else:
                reversal.message_post(body=self.env._(
                    "This credit note doesn't match the customer's red form %(number)s (%(untaxed)s + tax %(tax)s), "
                    "so it isn't linked to red fapiao %(red_fapiao)s. Change the credit note to exactly these amounts "
                    "and confirm it: the red fapiao is then linked automatically.",
                    number=doc.red_form_number,
                    untaxed=abs(doc.amount_untaxed),
                    tax=abs(doc.amount_tax),
                    red_fapiao=doc.fapiao_no,
                ))
        return reversals

    # ------------------------------------------------------------------
    # Red forms the other party raised
    # ------------------------------------------------------------------

    def _l10n_cn_edi_inbound_red_form(self):
        """
        The confirmed red form the other party raised on this credit note's invoice, unless
        another credit note already carries its red fapiao."""
        self.ensure_one()
        invoice = self.reversed_entry_id
        if invoice.move_type not in ('in_invoice', 'out_invoice'):
            return self.env['l10n_cn_edi.document']
        carried = set((invoice.reversal_move_ids - self._origin).mapped('l10n_cn_edi_fapiao_no'))
        return invoice.l10n_cn_edi_document_ids.filtered(
            lambda doc: doc.state == 'red_form_confirmed' and doc.fapiao_no not in carried,
        )[:1]

    def _l10n_cn_edi_matches_red_form(self, doc):
        """Whether this credit note credits what the customer's red form ``doc`` reverses."""
        self.ensure_one()
        if self.move_type != 'out_refund' or not (doc.amount_untaxed or doc.amount_tax):
            return True
        return not (
            self.company_currency_id.compare_amounts(abs(doc.amount_untaxed), self._l10n_cn_edi_amount_on_fapiao('amount_untaxed'))
            or self.company_currency_id.compare_amounts(abs(doc.amount_tax), self._l10n_cn_edi_amount_on_fapiao('amount_tax'))
        )

    def _l10n_cn_edi_amount_on_fapiao(self, field):
        """Return this credit note's ``field`` in CNY at the rate of the fapiao it reverses, not at its own."""
        original = self.reversed_entry_id
        if self.currency_id == self.company_currency_id or not original[field]:
            return abs(self[f'{field}_signed'])
        return abs(original[f'{field}_signed']) * self[field] / original[field]

    def _l10n_cn_edi_matching_inbound_red_form(self):
        self.ensure_one()
        doc = self._l10n_cn_edi_inbound_red_form()
        return doc if doc and self._l10n_cn_edi_matches_red_form(doc) else doc.browse()

    def _l10n_cn_edi_carry_red_form(self, doc):
        self.write({
            'l10n_cn_edi_fapiao_no': doc.fapiao_no,
            'l10n_cn_edi_fapiao_date': doc.fapiao_date,
            'l10n_cn_edi_state': 'issued',
            'l10n_cn_edi_red_form_reason': doc.red_form_reason,
        })
        doc.xml_id.res_id = self.id

    def _l10n_cn_edi_red_amount_mismatch(self):
        """Whether this credit note credits another amount than the red fapiao it carries or awaits."""
        self.ensure_one()
        doc = (
            self.l10n_cn_edi_document_ids.filtered(lambda doc: doc.state in RED_FORM_ACTIVE_STATES)[:1]
            or self.reversed_entry_id.l10n_cn_edi_document_ids.filtered(
                lambda doc: doc.fapiao_no and doc.fapiao_no == self.l10n_cn_edi_fapiao_no,
            )[:1]
        )
        return not self._l10n_cn_edi_matches_red_form(doc)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_l10n_cn_edi_request_red_form(self):
        """Request a red letter confirmation form for a draft credit note of an issued invoice."""
        self.ensure_one()
        self.check_access('write')
        if self.move_type != 'out_refund':
            raise UserError(self.env._("A red fapiao can only be issued from a credit note."))
        if self.state != 'draft':
            raise UserError(self.env._("Issue Red Fapiao only works on a draft credit note. Reset the credit note to draft first."))
        # Read before touching the documents: they drive the reason's compute.
        reason = self.l10n_cn_edi_red_form_reason
        if not reason:
            raise UserError(self.env._("Select a Red Form Reason (E-Fapiao tab), then click Issue Red Fapiao again."))
        if self.l10n_cn_edi_state in ('sent', 'issued'):
            raise UserError(self.env._("The red fapiao for this credit note is already issued or still being issued. Don't request it again."))
        original_move = self.reversed_entry_id
        if not original_move.l10n_cn_edi_fapiao_no:
            raise UserError(self.env._("The original invoice has no issued fapiao, so there's nothing to reverse. Create the credit note from an invoice that has an issued fapiao."))
        if inbound := original_move.l10n_cn_edi_document_ids.filtered(lambda doc: doc.state in RED_FORM_ACTIVE_STATES)[:1]:
            raise UserError(self.env._(
                "The customer already raised red form %(number)s for fapiao %(fapiao)s. Confirm or reject it on the invoice instead of issuing another red fapiao.",
                number=inbound.red_form_number,
                fapiao=original_move.l10n_cn_edi_fapiao_no,
            ))
        other_credit_notes = original_move.reversal_move_ids - self
        if waiting := other_credit_notes.filtered(
            lambda move: move.l10n_cn_edi_state == 'sent'
            or any(doc.state == 'red_form_pending' for doc in move.l10n_cn_edi_document_ids),
        ):
            raise UserError(self.env._(
                "%(credit_notes)s is already waiting for its red fapiao on fapiao %(fapiao)s. Wait until it's issued, or revoke it, before requesting another one.",
                credit_notes=", ".join(waiting.mapped('name')),
                fapiao=original_move.l10n_cn_edi_fapiao_no,
            ))
        credited = other_credit_notes.filtered(lambda move: move.l10n_cn_edi_state == 'issued')
        if credited and original_move.currency_id.compare_amounts(sum(credited.mapped('amount_total')), original_move.amount_total) >= 0:
            raise UserError(self.env._(
                "Fapiao %(fapiao)s is already reversed by %(credit_notes)s. No other red fapiao can be issued for it.",
                credit_notes=", ".join(credited.mapped('name')),
                fapiao=original_move.l10n_cn_edi_fapiao_no,
            ))
        client = self.company_id._l10n_cn_edi_get_client()
        client.ensure_ready()
        if client.get_session_state() != 'ok':
            return self.company_id._l10n_cn_edi_action_login()
        doc = self._l10n_cn_edi_get_document('red_form')
        if doc.state in RED_FORM_ACTIVE_STATES:
            raise UserError(self.env._("A red form is already requested for this credit note."))
        # The reason first: the move reads it back from its red form.
        doc.write({'state': 'draft', 'error_message': False, 'red_form_reason': reason, 'yunshui_username': client.username})
        try:
            result = client.request_red_form(doc)
        except UserError as e:
            # Not raised: that would also roll back what the provider recorded, like a forced relogin.
            doc.write({'state': 'failed', 'error_message': str(e)})
            self.l10n_cn_edi_state = 'failed'
            self.message_post(body=self.env._("The red fapiao request failed. Fix the following, then click Issue Red Fapiao again: %(error)s", error=e))
            return None
        doc.write({
            'red_form_uuid': result['uuid'],
            'state': 'red_form_pending',
            'amount_untaxed': result.get('amount_untaxed') or doc.amount_untaxed,
            'amount_tax': result.get('amount_tax') or doc.amount_tax,
        })
        doc._l10n_cn_edi_apply_red_form_result(result)
        return None

    def action_l10n_cn_edi_cancel_red_form(self):
        """Withdraw the red form of this credit note, while the customer hasn't answered it."""
        self.ensure_one()
        self.check_access('write')
        doc = self.l10n_cn_edi_document_ids.filtered(lambda doc: doc.kind == 'red_form' and doc.state == 'red_form_pending')[:1]
        if not doc:
            return None
        client = self.company_id._l10n_cn_edi_get_client()
        if client.get_session_state() != 'ok':
            return self.company_id._l10n_cn_edi_action_login()
        try:
            client.operate_red_form(doc, 'revoke')
        except UserError as e:
            raise UserError(self.env._("The red form couldn't be revoked: %(error)s", error=e))
        doc.write({'state': 'cancelled', 'bureau_state': '08', 'error_message': self.env._("Revoked in Odoo.")})
        self.message_post(body=self.env._("Red form %(number)s revoked. You can now request a new one.", number=doc.red_form_number))
        return None

    def action_l10n_cn_edi_open_file(self):
        self.ensure_one()
        urls = {
            'xml': f'/web/content/{self.l10n_cn_edi_xml_id.id}',
            'pdf': self.l10n_cn_edi_pdf_url,
            'ofd': self.l10n_cn_edi_ofd_url,
        }
        return {'type': 'ir.actions.act_url', 'url': urls[self.env.context['l10n_cn_edi_file']], 'target': 'new'}

    def action_l10n_cn_edi_login(self):
        """Log the drawer back in to the tax bureau, then send this invoice again."""
        self.ensure_one()
        self.check_access('write')
        return self.company_id._l10n_cn_edi_action_login(self)

    def action_l10n_cn_edi_approve_inbound_red_form(self):
        """Approve a red form the other party raised against this vendor bill or invoice."""
        self.ensure_one()
        self.check_access('write')
        doc = self.l10n_cn_edi_document_ids.filtered(lambda d: d.state == 'red_form_pending')[:1]
        if not doc:
            return None
        doc._l10n_cn_edi_check_action_role('confirm')
        client = self.company_id._l10n_cn_edi_get_client()
        if client.get_session_state() != 'ok':
            return self.company_id._l10n_cn_edi_action_login()
        try:
            client.operate_red_form(doc, 'confirm')
        except UserError as e:
            raise UserError(self.env._("The red form couldn't be confirmed: %(error)s", error=e))
        # The bureau issues the red fapiao now; the cron picks up its number.
        doc._l10n_cn_edi_apply_red_form_result({'bureau_state': '04'})
        self.message_post(body=self.env._("Red form confirmed: the tax bureau is issuing the red fapiao."))
        return None

    def action_l10n_cn_edi_reject_inbound_red_form(self):
        """Refuse a red form the other party raised against this vendor bill or invoice."""
        self.ensure_one()
        self.check_access('write')
        doc = self.l10n_cn_edi_document_ids.filtered(lambda d: d.state == 'red_form_pending')[:1]
        if not doc:
            return None
        doc._l10n_cn_edi_check_action_role('reject')
        client = self.company_id._l10n_cn_edi_get_client()
        if client.get_session_state() != 'ok':
            return self.company_id._l10n_cn_edi_action_login()
        try:
            client.operate_red_form(doc, 'reject')
        except UserError as e:
            raise UserError(self.env._("The red form couldn't be rejected: %(error)s", error=e))
        # 05: the buyer refused the seller's form; 06: the seller refused the buyer's.
        bureau_state = '06' if self.move_type == 'out_invoice' else '05'
        doc.write({'state': 'cancelled', 'bureau_state': bureau_state, 'error_message': self.env._("Rejected in Odoo.")})
        self.message_post(body=self.env._("Customer red form %(number)s rejected.", number=doc.red_form_number))
        return None

    # ------------------------------------------------------------------
    # Blue fapiao issuance
    # ------------------------------------------------------------------

    def _l10n_cn_edi_submit_invoice(self, client):
        """Submit the e-Fapiao of this customer invoice. Return an error message, or None."""
        self.ensure_one()
        if self.l10n_cn_edi_state in ('sent', 'issued'):
            return None
        doc = self._l10n_cn_edi_get_document('fapiao')
        doc.yunshui_username = client.username
        try:
            payload = self._l10n_cn_edi_prepare_issue_payload(doc)
            doc._l10n_cn_edi_attach_sent_data(payload)
            result = client.issue(payload)
        except L10nCnEdiProviderUnreachable as e:
            doc._l10n_cn_edi_set_unreachable(e)
            return None
        except UserError as e:
            # Nothing was submitted: leave the invoice retryable.
            self.message_post(body=str(e))
            return str(e)
        return doc._l10n_cn_edi_apply_fapiao_result(result)

    def _l10n_cn_edi_fetch_submitted(self, client):
        """
        Follow up on fapiao just submitted, once per delay of the client; the cron takes over after.

        Return ``{move: error message}`` for those that failed meanwhile.
        """
        errors = {}
        # The poll cron must not update them meanwhile: it skips what is locked here, and what it locked is left to it.
        locked = self.try_lock_for_update(allow_referencing=True)
        for delay in client.result_delays:
            pending = locked.l10n_cn_edi_document_ids.filtered(lambda doc: doc.kind == 'fapiao' and doc.state == 'sent')
            if not pending:
                break
            client.wait(delay)
            for doc in pending:
                try:
                    result = client.query_invoice(doc, just_submitted=True)
                except UserError as e:
                    _logger.warning("E-Fapiao: could not follow up on invoice %s: %s", doc.move_id.name, e)
                    continue
                if error := doc._l10n_cn_edi_apply_fapiao_result(result):
                    errors[doc.move_id] = error
        if any(doc.kind == 'fapiao' and doc.state == 'sent' for doc in self.l10n_cn_edi_document_ids):
            self.env.ref('l10n_cn_edi_yunshui.ir_cron_l10n_cn_edi_poll_invoices')._trigger()
        return errors

    def _l10n_cn_edi_issued_document(self):
        """Return the document of the fapiao Odoo issued for this move, if any."""
        self.ensure_one()
        return self.l10n_cn_edi_document_ids.filtered(
            lambda doc: doc.serial_no and doc.state in ('issued', 'red_form_confirmed'),
        ).sorted('id', reverse=True)[:1]

    @api.model
    def _cron_l10n_cn_edi_poll_invoices(self):
        """Fetch the result of every fapiao the provider hadn't finished issuing, or whose files it didn't have yet."""
        domain = [
            ('kind', '=', 'fapiao'),
            '|',
            ('state', '=', 'sent'),
            '&', '&',
            ('state', '=', 'issued'),
            ('create_date', '>=', fields.Datetime.now() - FILES_GRACE),
            '|', '|', ('pdf_url', '=', False), ('ofd_url', '=', False), ('xml_id', '=', False),
        ]
        docs = self.env['l10n_cn_edi.document'].search(domain, order=POLL_ORDER)
        self.env['ir.cron']._commit_progress(remaining=len(docs))
        grace_start = fields.Datetime.now() - SUBMISSION_GRACE
        for (company, username), company_docs in docs.grouped(lambda doc: (doc.move_id.company_id, doc.yunshui_username or '')).items():
            try:
                if not company._l10n_cn_edi_is_ready():
                    continue
                client = company._l10n_cn_edi_get_client(username)
            except UserError as e:
                _logger.warning("E-Fapiao: could not poll the fapiao of company %s: %s", company.name, e)
                continue
            for doc in company_docs:
                # Locked: its send is following up on it.
                if doc.move_id.try_lock_for_update(allow_referencing=True) and doc.filtered_domain(domain):
                    doc.last_poll_date = fields.Datetime.now()
                    just_submitted = bool(doc.sent_date and doc.sent_date > grace_start)
                    try:
                        with self.env.cr.savepoint():
                            doc._l10n_cn_edi_apply_fapiao_result(doc._l10n_cn_edi_query(client, just_submitted))
                    except UserError as e:
                        _logger.warning("E-Fapiao: could not poll invoice %s: %s", doc.move_id.name, e)
                if not self.env['ir.cron']._commit_progress(1):
                    return

    # ------------------------------------------------------------------
    # Serial numbers
    # ------------------------------------------------------------------

    def _l10n_cn_edi_get_document(self, kind):
        """
        Return the document to send this move's ``kind`` request with.

        That's the move's latest one, retried under the same serial number, unless the
        provider's order is dead: the next attempt then gets a new document.
        """
        self.ensure_one()
        sent = self.l10n_cn_edi_document_ids.filtered(lambda doc: doc.kind == kind and doc.serial_no).sorted('id', reverse=True)
        if sent and sent[0].state not in ('closed', 'cancelled'):
            return sent[0]
        return self.env['l10n_cn_edi.document'].create({
            'move_id': self.id,
            'kind': kind,
            'serial_no': self._l10n_cn_edi_make_serial(attempt=len(sent)),
        })

    def _l10n_cn_edi_make_serial(self, attempt):
        """
        Return the serial number of this move's ``attempt``-th request.

        The same move and attempt always give the same serial, so a retry after a lost
        answer or a rolled back transaction can't issue a second fapiao.

        The hashed database uuid keeps the copies of a database that share a provider
        account apart. Providers take 20 characters at most.
        """
        self.ensure_one()
        prefix = 'R' if self.move_type == 'out_refund' else 'B'
        db_uuid = self.env['ir.config_parameter'].sudo().get_str('database.uuid')
        db_hash = hashlib.sha1(db_uuid.encode(), usedforsecurity=False).hexdigest().upper()
        return f"{prefix}{self.id}_{attempt}_{db_hash}"[:20]

    # ------------------------------------------------------------------
    # Fapiao content
    # ------------------------------------------------------------------

    def _l10n_cn_edi_check_invoice(self):
        """Return why the tax bureau would refuse this invoice's fapiao, checked before contacting it."""
        self.ensure_one()
        errors = []
        if self.company_id.tax_calculation_rounding_method != 'round_per_line':
            errors.append(self.env._(
                "E-Fapiao needs taxes rounded per line. Set Rounding Method to Round per Line in Settings → Accounting → Taxes, then send again.",
            ))
        if reversals := self.reversal_move_ids.filtered(lambda move: move.state == 'posted'):
            errors.append(self.env._(
                "This invoice is already reversed by %(credit_notes)s, so its fapiao can't be issued. If the reversal was a mistake, reset %(credit_notes)s to draft and cancel it first.",
                credit_notes=", ".join(reversals.mapped('name')),
            ))
        if any(line.display_type == 'rounding' for line in self.line_ids):
            errors.append(self.env._(
                "Cash rounding can't be shown on a fapiao. Remove it from the invoice: give the 抹零 as a line discount, or write it off when registering the payment.",
            ))
        payment_term = self.invoice_payment_term_id
        if payment_term.early_discount and payment_term.early_pay_discount_computation != 'excluded':
            errors.append(self.env._(
                "In China a cash discount doesn't reduce VAT. On the payment term, set Reduced tax to Never, then send again.",
            ))
        if self.l10n_cn_edi_invoice_type_code == '01' and not self.commercial_partner_id.vat:
            errors.append(self.env._(
                "A special fapiao (专票) needs the customer's Tax ID. Add it on the contact %(customer)s, then send again.",
                customer=self.commercial_partner_id.name,
            ))
        product_lines = self._l10n_cn_edi_product_lines()
        negative_lines = product_lines.filtered(lambda line: line.price_subtotal < 0)
        for line in product_lines:
            name = line.name or line.product_id.name
            if line.tax_ids and not line.tax_ids._l10n_cn_edi_is_one_rate():
                errors.append(self.env._(
                    "Line %(line)s has more than one tax. A fapiao line can have one tax, or a reduced-rate (减按) group: keep one on the line.",
                    line=name,
                ))
                continue
            if line in negative_lines:
                continue
            if not line.l10n_cn_tax_category_id:
                errors.append(self.env._("Line %(line)s has no Tax Category Code. Set it on the product (General Information tab) or on the invoice line, then send again.", line=name))
            if (rate := line.tax_ids._l10n_cn_edi_rate()) not in TAX_RATES:
                errors.append(self.env._(
                    "Line %(line)s: a %(rate)s%% tax can't be used on a fapiao. Use one of: %(rates)s.",
                    line=name,
                    rate=f"{float(rate) * 100:g}",
                    rates=", ".join(f"{float(tax_rate) * 100:g}%" for tax_rate in sorted(TAX_RATES - OLD_TAX_RATES, key=float)),
                ))
            if not line.price_unit:
                errors.append(self.env._(
                    "Line %(line)s: the unit price can't be 0. For a free gift (赠品), enter its normal price and a 100%% discount.",
                    line=name,
                ))
        if negative_lines and len({(line.tax_ids._l10n_cn_edi_rate(), line.tax_ids.price_include) for line in product_lines}) > 1:
            errors.append(self.env._(
                "A global discount (negative line) can only be sent when all lines have the same tax. "
                "Put the lines with a different tax on a separate invoice.",
            ))
        if len(set(product_lines.tax_ids.mapped('l10n_cn_reduced_tax_code'))) > 1:
            errors.append(self.env._("All lines must have the same reduced rate (减按), or none. Put the lines with a different reduced rate, or with a normal rate, on a separate invoice."))
        buyer_values = self._l10n_cn_edi_prepare_buyer_values()
        limits = {
            'payerName': (100, self.env._("Customer name")),
            'payerAddress': (140, self.env._("Customer address")),
            'bz': (200, self.env._("Terms and Conditions")),
        }
        if too_long := [
            self.env._("%(field)s (at most %(limit)s characters)", field=label, limit=limit)
            for key, (limit, label) in limits.items()
            if len(buyer_values.get(key, '')) > limit
        ]:
            errors.append(self.env._("Some texts are too long for the fapiao: %(fields)s.", fields=", ".join(too_long)))
        return errors

    def _l10n_cn_edi_prepare_issue_payload(self, document):
        """Return the invoiceIssue payload (2.1.1) of this invoice's fapiao, sent with ``document``."""
        self.ensure_one()
        payload = {
            'fpqqlsh': document.serial_no,
            'nsrsbh': self.company_id.vat,
            'invoiceKind': INVOICE_KIND[self.l10n_cn_edi_invoice_type_code],
            'invoiceType': '1',
            'businessType': '1' if self.commercial_partner_id.vat else '0',
            'invoiceAmount': _amount(self.amount_total_signed),
            'sumPrice': _amount(self.amount_untaxed_signed),
            'sumTax': _amount(self.amount_tax_signed),
            'bmbbbh': '50.0',
            'listMark': '0',
            'deliverType': '0',
            **self._l10n_cn_edi_prepare_buyer_values(),
            'invoiceItems': self._l10n_cn_edi_prepare_lines(),
        }
        if document.yunshui_username:
            # Issued by the e-tax account bound to that Yunshui user, which has to be logged in.
            payload['invoicer'] = document.yunshui_username
        if reduced_tax_code := self._l10n_cn_edi_product_lines().tax_ids[:1].l10n_cn_reduced_tax_code:
            payload['jazslxdm'] = reduced_tax_code
        return payload

    def _l10n_cn_edi_prepare_buyer_values(self):
        # The buyer is the legal entity; the address and phone are the invoiced contact's.
        buyer = self.commercial_partner_id
        partner = self.partner_id
        remark = html2plaintext(self.narration or '')
        values = {'payerName': buyer.name or ''}
        if buyer.vat:
            values['payerRegisterNo'] = buyer.vat
        if address := ' '.join(filter(None, [partner.street, partner.street2, partner.city])):
            values['payerAddress'] = address
        if partner.phone:
            phone = phone_format(
                partner.phone,
                partner.country_id.code,
                partner.country_id.phone_code,
                force_format='E164',
                raise_exception=False,
            ) or ''
            if phone.startswith('+86'):
                values['payerPhone'] = phone[3:]
            else:
                # The fapiao only has room for a mainland number; keep the others readable in the remark.
                remark = f"{remark} | Phone: {partner.phone}".strip(' |')
        if 'payerAddress' in values or 'payerPhone' in values:
            values['sfzsgmfdzdh'] = 'Y'
        bank = self.l10n_cn_buyer_bank_id
        if bank.bank_name:
            values['payerBank'] = bank.bank_name
        if bank.account_number:
            # The bureau refuses the spaces and hyphens people type in account numbers.
            values['payerBankaccount'] = bank.sanitized_account_number
        if bank.bank_name or bank.account_number:
            values['sfzsgmfyhzh'] = 'Y'
        values['bz'] = remark
        return values

    def _l10n_cn_edi_product_lines(self):
        return self.invoice_line_ids.filtered(lambda line: line.display_type == 'product')

    def _l10n_cn_edi_dispatch_negative_lines(self, base_lines):
        """The product ``base_lines``, each carrying its share of the negative lines under 'discount_base_lines'."""
        product_lines = self._l10n_cn_edi_product_lines()
        base_lines = [base_line for base_line in base_lines if base_line['record'] in product_lines]
        for base_line in base_lines:
            if base_line['record'].price_subtotal < 0:
                base_line['special_type'] = 'global_discount'
        return self.env['account.tax']._dispatch_global_discount_lines(base_lines, self.company_id)

    def _l10n_cn_edi_line_amounts(self, base_lines):
        """Each product line with its net and tax after its discounts, as the bureau shows it on a red form."""
        amounts = []
        base_lines = self._l10n_cn_edi_dispatch_negative_lines(base_lines)
        self.env['account.tax']._squash_global_discount_lines(base_lines, self.company_id)
        for base_line in base_lines:
            net, tax = _net_and_tax(base_line)
            # A line given away in full has no line on the red form.
            if not float_is_zero(net, precision_digits=2):
                amounts.append((base_line['record'], net, tax))
        return amounts

    def _l10n_cn_edi_prepare_red_lines(self, blue_lines):
        """
        The lines of this credit note's red form, from the bureau's ``blue_lines``: what is left to credit on each line of
        the fapiao it reverses, in the invoice's order. A line credited in full keeps the bureau's line; a partial one
        credits part of its quantity, or, when its price changed, a price cut (销售折让) with no quantity.
        """
        self.ensure_one()
        AccountTax = self.env['account.tax']
        original = self.reversed_entry_id
        # The bureau names each line by the number of its row on the fapiao; a discount row follows its line's row.
        # As they were sent: preparing them again could give other rows after an upgrade.
        sent_data = original._l10n_cn_edi_issued_document().sent_data_id
        items = json.loads(sent_data.raw.content)['invoiceItems'] if sent_data else original._l10n_cn_edi_prepare_lines()
        rows = [index for index, item in enumerate(items, start=1) if item['rowType'] != LINE_DISCOUNT]
        invoice_lines = [
            base_line['record']
            for base_line in original._l10n_cn_edi_dispatch_negative_lines(original._get_rounded_base_and_tax_lines()[0])
        ]
        blue_by_row = {int(blue_line['lzmxxh']): blue_line for blue_line in blue_lines}
        # What is left to credit on each invoice line, in the invoice's order: nothing once a line is fully credited.
        blue_lines = {line: blue_by_row.get(row) for line, row in zip(invoice_lines, rows)}
        base_lines = [self._prepare_product_base_line_for_taxes_computation(line) for line in self._l10n_cn_edi_product_lines()]
        if self.currency_id == original.currency_id:
            for base_line in base_lines:
                # The red reverses the fapiao in CNY at the fapiao's rate, not at the credit note's.
                base_line['rate'] = original.invoice_currency_rate
        AccountTax._add_tax_details_in_base_lines(base_lines, self.company_id)
        AccountTax._round_base_lines_tax_details(base_lines, self.company_id)
        currency = self.company_currency_id
        red_lines = []
        for line, net, tax in self._l10n_cn_edi_line_amounts(base_lines):
            candidates = [
                invoice_line for invoice_line in blue_lines
                if (invoice_line.product_id, invoice_line.name) == (line.product_id, line.name)
            ]
            same_price = [
                invoice_line for invoice_line in candidates
                if (invoice_line.price_unit, invoice_line.discount) == (line.price_unit, line.discount)
            ]
            # Of alike lines at the same price, the first with enough left, else the first one, credited or not; a price
            # cut takes the first one with something left. A global discount can leave alike lines 0.01 apart.
            invoice_line = next(
                (
                    invoice_line for invoice_line in same_price
                    if blue_lines[invoice_line] and currency.compare_amounts(-float(blue_lines[invoice_line]['je']), net) >= 0
                ),
                same_price[0] if same_price else next((invoice_line for invoice_line in candidates if blue_lines[invoice_line]), None),
            )
            blue_line = blue_lines.pop(invoice_line, None)
            if not blue_line:
                raise UserError(self.env._(
                    "Line %(line)s: nothing is left to credit on fapiao %(fapiao)s. Remove the line from the credit note.",
                    line=line.name or line.product_id.name,
                    fapiao=original.l10n_cn_edi_fapiao_no,
                ))
            left_net, left_tax = -float(blue_line['je']), -float(blue_line['se'])
            if currency.compare_amounts(net, left_net) > 0:
                raise UserError(self.env._(
                    "Line %(line)s credits %(amount)s, but only %(left)s is left to credit on fapiao %(fapiao)s. Lower the line amount to %(left)s or less.",
                    line=line.name or line.product_id.name,
                    amount=_amount(net),
                    left=_amount(left_net),
                    fapiao=original.l10n_cn_edi_fapiao_no,
                ))
            if not currency.compare_amounts(net, left_net) and not currency.compare_amounts(tax, left_tax):
                red_lines.append(blue_line)
                continue
            red_line = {**blue_line, 'je': _amount(-net), 'se': _amount(-tax)}
            if (line.price_unit, line.discount) == (invoice_line.price_unit, invoice_line.discount) and line.quantity:
                # The net unit price, so that price x quantity is the amount even on a discounted line.
                red_line['fpspsl'] = _decimal(-line.quantity)
                red_line['fpspdj'] = _decimal(net / line.quantity)
            else:
                red_line['fpspsl'] = red_line['fpspdj'] = ''
            red_lines.append(red_line)
        return red_lines

    def _l10n_cn_edi_prepare_lines(self):
        """
        The fapiao's rows, with the amounts as posted in the company currency (the fapiao is in CNY).

        The bureau has no negative row: a discount is a 折扣行 (rowType '1') right after the 被折扣行 (rowType '2')
        it reduces. A line's own discount and its share of the negative lines make one discount row. A row's tax may
        be 0.01 off round(sumPrice x rate), on as few rows as possible: a full-price row gets the exact tax, and its
        discount row the difference.
        """
        AccountTax = self.env['account.tax']
        base_lines, _tax_lines = self._get_rounded_base_and_tax_lines()
        items = []
        for base_line in self._l10n_cn_edi_dispatch_negative_lines(base_lines):
            line = base_line['record']
            rate = line.tax_ids._l10n_cn_edi_rate()
            net, tax = _net_and_tax(base_line)
            full_net, full_tax = net, tax
            # Unrounded, so that the unit price is the invoice's.
            full_price_line = {**base_line, 'discount': 0.0}
            AccountTax._add_tax_details_in_base_line(full_price_line, self.company_id, rounding_method='round_globally')
            full_price_net = full_price_line['tax_details']['raw_total_excluded']
            if line.discount:
                full_net = float_round(full_price_net, 2)
                full_tax = float_round(full_net * float(rate), 2)
                if line.tax_ids.amount_type == 'group':
                    # A reduced rate's tax isn't the rate's: the group's own, on the full price.
                    full_tax = float_round(sum(tax_data['raw_tax_amount'] for tax_data in full_price_line['tax_details']['taxes_data']), 2)
            discount_net, discount_tax = net - full_net, tax - full_tax
            for discount_base_line in base_line['discount_base_lines']:
                share_net, share_tax = _net_and_tax(discount_base_line)
                discount_net += share_net
                discount_tax += share_tax
            item = {
                'itemName': (line.name or line.product_id.name or '').replace('\n', ' ')[:100],
                'taxRate': rate,
                'itemNo': line.l10n_cn_tax_category_id.code,
            }
            if line.tax_ids.l10n_cn_free_tax_mark:
                # 2.1.1 #83: a zero-rate mark goes without the policy fields.
                item['zeroRateFlag'] = line.tax_ids.l10n_cn_free_tax_mark
            elif line.tax_ids.l10n_cn_vat_special_policy:
                item['yhzcbs'] = 'Y'
                item['zzstsgl'] = VAT_SPECIAL_POLICY_NAMES[line.tax_ids.l10n_cn_vat_special_policy]
            is_discounted = not float_is_zero(discount_net, precision_digits=2) or not float_is_zero(discount_tax, precision_digits=2)
            row = {**item, 'rowType': LINE_DISCOUNTED if is_discounted else LINE_NORMAL, **_row_amounts(full_net, full_tax)}
            if line.quantity:
                row['quantity'] = _decimal(line.quantity)
                if self.currency_id != self.company_currency_id:
                    # Odoo converts the rounded amount: the price converted from the invoice's can be more than 0.01 off it.
                    full_price_net = full_net
                row['price'] = _decimal(full_price_net / line.quantity)
            if line.product_uom_id.name:
                row['unit'] = line.product_uom_id.name
            items.append(row)
            if is_discounted:
                items.append({**item, 'rowType': LINE_DISCOUNT, **_row_amounts(discount_net, discount_tax)})
        return items
