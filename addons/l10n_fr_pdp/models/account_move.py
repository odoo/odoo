import re
from collections import defaultdict
from datetime import datetime

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import frozendict, html2plaintext

from odoo.addons.l10n_fr_pdp.models.account_edi_proxy_user import STATUS_TO_PROCESS_CONDITION_CODE_PDP
from odoo.addons.l10n_fr_pdp.models.account_edi_xml_ubl_21_fr import PDP_CUSTOMIZATION_ID, CPRO_CUSTOMIZATION_ID
from odoo.addons.l10n_fr_pdp.models.account_peppol_response import NEW_STATUSES
from odoo.addons.l10n_fr_pdp.models.pdp_flow import FLOW_OPEN_STATES_SELECTION, FLOW_SENT_STATES, FLOW_SENT_STATES_SELECTION
from odoo.addons.l10n_fr_pdp.utils import drom_com_territories

PAID_CODES = frozenset({'ESC', 'RAB', 'REM', 'MPA', 'MEN'})
G1_05_RE = re.compile(r'^(?! )(?!.*  )[A-Za-z0-9+\-_/ ]{1,20}(?<! )$')  # can't start with space, can't have 2 consecutive spaces, max 20 chars, allowed chars are alphanumeric, space, -, _, /, can't end with space
# G1.05 and TT-30 allow 35 characters in the current Flow 10 specifications.
G1_05_REFERENCE_RE = re.compile(r'^(?! )(?!.*  )[A-Za-z0-9+\-_/ ]{1,35}(?<! )$')
VALID_PDP_TAX_RATES = {0, 0.9, 1.05, 1.75, 2.1, 5.5, 7, 8.5, 9.2, 9.6, 10, 13, 19.6, 20, 20.6}
PDP_TRACKED_FIELDS = {
    'l10n_fr_pdp_last_flow_id',
    'l10n_fr_pdp_status',
}

STUDIO_CONTRACT_REFERENCE_FIELD = 'x_studio_peppol_contract_document_reference_id'
STUDIO_INVOICE_PERIOD_START_FIELD = 'x_studio_peppol_invoice_period_start_date'
STUDIO_INVOICE_PERIOD_END_FIELD = 'x_studio_peppol_invoice_period_end_date'
STUDIO_INVOICE_PREVIOUS_DATE_FIELD = 'x_studio_peppol_invoice_previous_date'
STUDIO_CREDIT_NOTE_REFERENCE_FIELDS = {
    STUDIO_CONTRACT_REFERENCE_FIELD,
    STUDIO_INVOICE_PERIOD_START_FIELD,
    STUDIO_INVOICE_PERIOD_END_FIELD,
    STUDIO_INVOICE_PREVIOUS_DATE_FIELD,
}


class AccountMove(models.Model):
    _inherit = 'account.move'

    peppol_move_state = fields.Selection(
        string="E-Invoicing Status",
        selection_add=[
            ('PD', "With Payments"),
            *[(status, lt._source) for status, lt in NEW_STATUSES.items()],
        ],
    )
    pdp_ppf_move_state = fields.Selection(
        selection=[
            ('in_progress', 'In Progress'),
            ('sent', 'Sent'),
            ('done', 'Done'),
            ('error', 'Error'),
        ],
        compute='_compute_pdp_ppf_state',
        store=True,
        string='PPF Invoice Status',
        copy=False,
    )
    pdp_lifecycle_residual = fields.Monetary(
        string='Lifecycle Residual',
        compute='_compute_pdp_lifecycle_residual',
        store=True,
        copy=False,
        help="Technical field indicating the amount of collected money we have still to report to the PPF via a lifecycle."
    )
    pdp_ppf_lifecycle_state = fields.Selection(
        selection=[
            ('in_progress', 'In Progress'),
            ('sent', 'Sent'),
            ('done', 'Done'),
            ('error', 'Error'),
        ],
        compute='_compute_pdp_ppf_state',
        store=True,
        string='PPF Lifeycle Status',
        copy=False,
    )
    pdp_can_send_response = fields.Boolean(compute='_compute_pdp_can_send_response')
    pdp_is_sent = fields.Boolean(compute='_compute_pdp_is_sent')
    pdp_uses_pdp = fields.Boolean(compute='_compute_pdp_uses_pdp')
    l10n_fr_pdp_sent_in_flow_ids = fields.Many2many(
        comodel_name='l10n.fr.pdp.reports.flow',
        string="Sent in PDP Flows",
        relation='sent_account_move__pdp_flow',
        column1='move_id',
        column2='flow_id',
        copy=False,
    )
    l10n_fr_pdp_last_flow_id = fields.Many2one(
        comodel_name='l10n.fr.pdp.reports.flow',
        string="Last PDP Flow",
        compute='_compute_l10n_fr_pdp_last_flow_id',
        store=True,
        copy=False,
        tracking=True,
    )
    l10n_fr_pdp_status = fields.Selection(
        selection=[
            ('out_of_scope', "Out of scope"),
            ('pending', "Pending"),
            ('error', "Error"),
        ] + FLOW_OPEN_STATES_SELECTION + FLOW_SENT_STATES_SELECTION,
        string="E-Reporting Status",
        compute='_compute_l10n_fr_pdp_status',
        store=True,
        copy=False,
        tracking=True,
    )
    # TODO master: remove this obsolete technical field. Kept in stable for upgrade safety.
    l10n_fr_pdp_display_info = fields.Boolean(related='company_id.l10n_fr_f10_enable_reporting')
    l10n_fr_pdp_flow_10_report_type = fields.Selection(  # This field dictates if a move has to be reported or not.
        selection=[('transaction', 'Transaction'), ('payment', 'Payment')],
        compute='_compute_l10n_fr_pdp_flow_10_report_type',
        store=True,
        copy=False,
    )
    l10n_fr_pdp_flow_10_operation_type = fields.Selection(
        selection=[('sale', 'Sale'), ('purchase', 'Purchase')],
        compute='_compute_l10n_fr_pdp_flow_10_operation_type',
        store=True,
        copy=False,
    )
    # TODO master: remove this obsolete technical field. Kept in stable for upgrade safety.
    l10n_fr_pdp_error_message = fields.Text(
        string="Flow 10 blocking errors",
        compute='_compute_l10n_fr_pdp_error_message',
    )
    l10n_fr_pdp_has_error = fields.Boolean(
        compute='_compute_l10n_fr_pdp_has_error',
        store=True,
        readonly=True,
        copy=False,
    )

    # TODO: remove in master
    @api.model
    def fields_get(self, allfields=None, attributes=None):
        self.env['res.config.settings']._pdp_ensure_selection_value('account.move', 'peppol_move_state', 'endorsed')
        return super().fields_get(allfields, attributes)

    @api.depends(
        'line_ids.matched_debit_ids.debit_move_id',
        'line_ids.matched_credit_ids.credit_move_id',
        'peppol_message_uuid',
        'peppol_response_ids',
        'pdp_ppf_move_state',
        'payment_state',
    )
    def _compute_pdp_lifecycle_residual(self):
        for move in self:
            already_sent = move._pdp_get_paid_lifecycle_total_amount()
            is_relevant = already_sent or (
                (move.pdp_ppf_move_state in ['sent', 'done'] or move.pdp_is_sent)
                and move.is_sale_document(include_receipts=True)
                and move.payment_state in ['paid', 'partial']
                and move.currency_id.name == 'EUR'
            )
            amount = 0
            if is_relevant:
                amount = move._pdp_get_paid_amount() - already_sent
            move.pdp_lifecycle_residual = amount

    @api.depends('peppol_response_ids', 'peppol_response_ids.peppol_state')
    def _compute_peppol_move_state(self):
        super()._compute_peppol_move_state()
        for move in self:
            # Handle sale and purchase documents in case we sent / received the document.
            if move.peppol_move_state != 'error' and (response_status := move._pdp_get_response_status()):
                move.peppol_move_state = response_status

    @api.depends('peppol_message_uuid', 'peppol_move_state', 'peppol_response_ids', 'peppol_response_ids.peppol_state', 'peppol_response_ids.response_code')
    def _compute_pdp_ppf_state(self):
        for move in self:
            processed = move.peppol_move_state and move.peppol_move_state not in ('ready', 'to_send', 'processing', 'error')
            move.pdp_ppf_move_state = move._pdp_get_tax_extract_state() if processed and move.is_sale_document(include_receipts=False) else False
            move.pdp_ppf_lifecycle_state = move._pdp_get_lifecycle_state() if processed else False

    @api.depends('peppol_move_state', 'peppol_message_uuid')
    def _compute_pdp_can_send_response(self):
        for move in self:
            move.pdp_can_send_response = (
                bool(move.peppol_message_uuid)
                and move.peppol_is_sent
                and move.company_id._get_peppol_proxy_type() == 'pdp'
                and move.partner_id._get_pdp_receiver_identification_info()[0] == 'pdp'
            )

    @api.depends('pdp_can_send_response')
    def _compute_peppol_can_send_response(self):
        # EXTENDS account_peppol_response to avoid sending the same response through 2 channels
        super()._compute_peppol_can_send_response()
        for move in self:
            move.peppol_can_send_response = (
                move.peppol_can_send_response
                and not move.pdp_can_send_response
            )

    @api.depends('company_id')
    def _compute_pdp_uses_pdp(self):
        for move in self:
            move.pdp_uses_pdp = move.company_id._get_peppol_proxy_type() == 'pdp'

    @api.depends('peppol_is_sent', 'pdp_uses_pdp', 'move_type')
    def _compute_pdp_is_sent(self):
        for move in self:
            move.pdp_is_sent = move.peppol_is_sent and move.pdp_uses_pdp

    def _pdp_get_reconciled_amls(self):
        self.ensure_one()
        counterpart_move_type = 'out_invoice' if self.move_type == 'out_refund' else 'out_refund'
        return self._get_reconciled_amls().filtered(lambda l: l.move_id.move_type != counterpart_move_type)

    def _pdp_get_payment_date(self):
        reconciled_amls = self._pdp_get_reconciled_amls()
        if not reconciled_amls:
            return None
        return max(aml.date for aml in reconciled_amls)

    def _pdp_get_paid_amount(self):
        reconciled_amls = self._pdp_get_reconciled_amls()
        return self.direction_sign * sum(reconciled_amls.mapped('balance'))

    def _pdp_get_paid_lifecycle_total_amount(self):
        self.ensure_one()
        paid_responses = self.peppol_response_ids.filtered(
            lambda r: r.response_code == 'PD' and r.pdp_flow_number == '2' and r.pdp_ppf_state != 'error'
        )
        payment_infos = [
            payment_info for response in paid_responses for payment_info in (response.pdp_payment_info or [])
            if payment_info.get('type_code') in PAID_CODES and payment_info.get('currency', '').upper() == 'EUR'
        ]
        return sum(float(info.get('amount', '0')) for info in payment_infos)

    def _pdp_get_response_status(self):
        """Return the PDP response status of the message"""
        self.ensure_one()
        # Non-PDP messages do not have a response status
        if not self.peppol_message_uuid:
            return None

        # Take the latest response status if we have any
        response_message = self.peppol_response_ids.filtered(lambda r: r.pdp_flow_number == '2' and r.peppol_state == 'done')
        latest_response = response_message.sorted(
            lambda l: (STATUS_TO_PROCESS_CONDITION_CODE_PDP.get(l.response_code, '0'), l.pdp_issue_date or datetime.min, l.id), reverse=True
        )[:1]
        return latest_response.response_code

    def _pdp_get_tax_extract_state(self):
        self.ensure_one()
        if not self.peppol_message_uuid or not self.peppol_is_sent:
            return False
        tax_extract_responses = self.peppol_response_ids.filtered(lambda l: l.pdp_flow_number == '1' and l.peppol_state == 'done')
        if not tax_extract_responses:
            return 'in_progress'
        states = set(tax_extract_responses.mapped('response_code'))
        if {'refused', 'RE'} & states:
            state = 'error'
        elif 'AP' in states:
            state = 'done'
        elif 'AB' in states:
            state = 'sent'
        else:
            state = False
        return state

    def _pdp_get_lifecycle_state(self):
        self.ensure_one()
        if not self.peppol_message_uuid or not self.peppol_is_sent:
            return False
        current_status_responses = self.peppol_response_ids.filtered(lambda l: l.pdp_flow_number == '6')
        if not current_status_responses:
            return 'in_progress' if self.is_sale_document(include_receipts=False) else False
        states = set(current_status_responses.mapped('response_code'))
        if {'refused', 'RE'} & states:
            return 'error'
        return 'sent'

    def _l10n_fr_pdp_get_default_notes(self):
        self.ensure_one()
        # Mandatory / default notes for French e-invoicing [BR-FR-05]
        # Only add them for French companies
        if not self.company_id._peppol_is_french_company():
            return {}
        payment_term = self.invoice_payment_term_id
        return {
            'PMT': _("In the event of late payment, a flat-rate fee of €40 for collection costs will be charged (Articles L.441-10 and D.441-5 of the Code de commerce)."),
            'PMD': _("Late payment penalties at an annual rate of 10% are applied if the payment is made after the due date."),
            'AAB': html2plaintext(payment_term.note) if payment_term.early_discount else _("No discount for early payment."),
        }

    @api.model
    def _get_ubl_cii_builder_from_xml_tree(self, tree):
        # Extends account_edi_ubl_cii
        customization_id = tree.findtext('{*}CustomizationID')
        # Note: The CustomizationID alone is not enough because e.g. SuperPDP just sends `urn:cen.eu:en16931:2017`
        #       but still expects the full French validation.
        if customization_id == CPRO_CUSTOMIZATION_ID:
            return self.env['account.edi.xml.ubl_21_fr']
        if customization_id == PDP_CUSTOMIZATION_ID:
            receiver_endpoint_node = tree.find('./{*}AccountingCustomerParty/{*}Party/{*}EndpointID')
            if receiver_endpoint_node is not None and receiver_endpoint_node.get('schemeID') == '0225':
                return self.env['account.edi.xml.ubl_21_fr']
        return super()._get_ubl_cii_builder_from_xml_tree(tree)

    def action_pdp_open_response_wizard(self, **wizard_kwargs):
        if not (pdp_moves := self.filtered('pdp_can_send_response')):
            raise UserError(_("Cannot send response for any of the journal entries."))
        wizard = self.env['pdp.response.wizard'].create({'move_ids': pdp_moves.ids, **wizard_kwargs})
        return wizard._get_records_action(name=_("Send Response Message"), target='new')

    def write(self, vals):
        res = super().write(vals)
        if STUDIO_CREDIT_NOTE_REFERENCE_FIELDS.intersection(vals):
            # Optional Studio fields cannot be declared in @api.depends, as databases may not have them.
            # Recheck only reported, posted refunds when their reference changes.
            reported_refunds = self.filtered(
                lambda move: move.state == 'posted'
                and move.move_type in {'out_refund', 'in_refund'}
                and move.l10n_fr_pdp_flow_10_report_type == 'transaction'
            )
            if reported_refunds:
                reported_refunds._compute_l10n_fr_pdp_has_error()
        return res

    def _post(self, soft=True):
        res = super(AccountMove, self.with_context(l10n_fr_pdp_skip_ereporting_tracking=True))._post(soft)
        pdp_moves = self.filtered(lambda move: move.state == 'posted')
        # The e-reporting chatter message must use the final values in the same transaction.
        # Recompute the chained fields in dependency order before logging it.
        pdp_moves = pdp_moves.with_context(skip_is_manually_modified=True)
        pdp_moves._compute_l10n_fr_pdp_flow_10_operation_type()
        pdp_moves._compute_l10n_fr_pdp_flow_10_report_type()
        pdp_moves._compute_l10n_fr_pdp_has_error()
        pdp_moves._compute_l10n_fr_pdp_last_flow_id()
        pdp_moves._compute_l10n_fr_pdp_status()
        for move in pdp_moves:
            if not move.l10n_fr_pdp_flow_10_report_type:
                continue
            move._l10n_fr_pdp_message_log_ereporting_status()
        for company, moves in self.filtered('pdp_can_send_response').grouped('company_id').items():
            company.account_peppol_edi_user._pdp_send_response(moves, 'AP')
        return res

    def _message_track(self, fields_iter, initial_values_dict):
        tracked_fields = set(fields_iter)
        pdp_fields = tracked_fields & PDP_TRACKED_FIELDS
        if not pdp_fields:
            return super()._message_track(fields_iter, initial_values_dict)

        tracking = super()._message_track(tracked_fields - pdp_fields, initial_values_dict)
        if self.env.context.get('l10n_fr_pdp_skip_ereporting_tracking'):
            return tracking
        for move in self:
            initial_values = initial_values_dict.get(move.id, {})
            if any(
                field_name in initial_values and initial_values[field_name] != move[field_name]
                for field_name in pdp_fields
            ):
                move._l10n_fr_pdp_message_log_ereporting_status()
        return tracking

    def _l10n_fr_pdp_message_log_ereporting_status(self):
        self.ensure_one()
        if self.l10n_fr_pdp_status in {False, 'out_of_scope'}:
            return

        status_selection = self._fields['l10n_fr_pdp_status']._description_selection(self.env)
        status_label = dict(status_selection)[self.l10n_fr_pdp_status]
        flow = self.l10n_fr_pdp_last_flow_id
        if flow:
            flow_label = (
                Markup('<a href="/web#id=') + str(flow.id)
                + Markup('&amp;model=l10n.fr.pdp.reports.flow&amp;view_type=form">')
                + flow.display_name
                + Markup('</a>')
            )
        else:
            flow_label = _("None")
        body = Markup(
            '<ul>'
            '<li><span class="fw-bold">%s</span> %s</li>'
            '<li><span class="fw-bold">%s</span> %s</li>'
        ) % (
            _("E-reporting Flow:"), flow_label,
            _("E-reporting Status:"), status_label,
        )
        if (errors := (
            self.l10n_fr_pdp_last_flow_id.state == 'error'
            and [_("Last Flow is in error")]
            or self._get_l10n_fr_pdp_errors()
        )):
            error_lines = Markup('').join(
                Markup('<li>') + error.lstrip('- ') + Markup('</li>')
                for error in errors
                if error
            )
            body += Markup(
                '<li><span class="fw-bold">%s</span><ul>%s</ul></li>'
            ) % (_("E-reporting Errors:"), error_lines)
        body += Markup('</ul>')
        # Avoid logging a message with a "random" user
        author_id = self.env.ref('base.partner_root').id if self.env.user.share else None
        self._message_log(body=body, author_id=author_id)

    def button_cancel(self):
        res = super().button_cancel()
        status = None
        if all(move.is_sale_document(include_receipts=True) for move in self):
            status = 'cancelled'
        if all(move.is_purchase_document(include_receipts=True) for move in self):
            status = 'refused'
        if status and self.filtered('pdp_can_send_response') and (action := self.action_pdp_open_response_wizard(status=status)):
            return action

        return res

    # -------------------------------------------------------------------------
    # Compute Methods
    # -------------------------------------------------------------------------

    @api.depends(
        'commercial_partner_id',
        'company_id',
        'date',
        'l10n_fr_pdp_flow_10_operation_type',
        'l10n_fr_pdp_flow_10_report_type',
        'l10n_fr_pdp_has_error',
        'line_ids.matched_credit_ids.credit_move_id',
        'line_ids.matched_debit_ids.debit_move_id',
        'move_type',
    )
    def _compute_l10n_fr_pdp_last_flow_id(self):
        scopes_moves_map = defaultdict(list)
        Flow = self.env['l10n.fr.pdp.reports.flow']
        for move in self:
            if move.l10n_fr_pdp_flow_10_report_type:
                scopes_moves_map[frozendict(Flow._get_scope_params_for_move(move))].append(move.id)
            else:
                move.l10n_fr_pdp_last_flow_id = None
        for scope, move_ids in dict(scopes_moves_map).items():
            moves = self.browse(move_ids)
            domain = [(key, '=', value) for key, value in scope.items()]
            last_flow = Flow.search(
                domain=domain,
                order='id desc',
                limit=1,
            )
            if not last_flow or (
                last_flow.state in FLOW_SENT_STATES
                and any(not scope_move.l10n_fr_pdp_sent_in_flow_ids for scope_move in moves)
            ):
                last_flow = Flow._get_open_flow_and_create_if_needed(moves[0])
            moves.l10n_fr_pdp_last_flow_id = last_flow

    @api.depends(
        'commercial_partner_id',
        'company_id',
        'date',
        'l10n_fr_pdp_flow_10_report_type',
        'l10n_fr_pdp_has_error',
        'l10n_fr_pdp_last_flow_id',
        'l10n_fr_pdp_last_flow_id.state',
        'line_ids.matched_credit_ids.credit_move_id',
        'line_ids.matched_debit_ids.debit_move_id',
        'move_type',
        'state',
    )
    def _compute_l10n_fr_pdp_status(self):
        today = fields.Date.context_today(self)
        for move in self:
            if move.state == 'draft':
                move.l10n_fr_pdp_status = None
            elif not move.l10n_fr_pdp_flow_10_report_type:
                move.l10n_fr_pdp_status = 'out_of_scope'
            elif move.l10n_fr_pdp_has_error:
                move.l10n_fr_pdp_status = 'error'
            elif not move.l10n_fr_pdp_last_flow_id:
                move.l10n_fr_pdp_status = None
            elif move.l10n_fr_pdp_last_flow_id.period_end >= today:
                move.l10n_fr_pdp_status = 'pending'
            else:
                move.l10n_fr_pdp_status = move.l10n_fr_pdp_last_flow_id.state

    @api.depends(
        'company_id',
        'commercial_partner_id',
        'l10n_fr_pdp_flow_10_report_type',
        'line_ids.matched_credit_ids.credit_move_id',
        'line_ids.matched_debit_ids.debit_move_id',
        'move_type',
        'name',
        'state',
    )
    def _compute_l10n_fr_pdp_has_error(self):
        # To prevent computing all moves linked to a partner when a change is made to a partner,
        # the l10n_fr_pdp_has_error compute does not depends on all fields that might influance it's value.
        for move in self:
            move.l10n_fr_pdp_has_error = bool(move._get_l10n_fr_pdp_errors(lazy=True))

    @api.depends(
        'company_id',
        'commercial_partner_id',
        'line_ids.matched_credit_ids.credit_move_id',
        'line_ids.matched_debit_ids.debit_move_id',
        'state',
    )
    def _compute_l10n_fr_pdp_flow_10_operation_type(self):
        for move in self:
            if move.state == 'draft' or not move.company_id.l10n_fr_f10_enable_reporting:
                move.l10n_fr_pdp_flow_10_operation_type = None
                continue
            matched = move._l10n_fr_pdp_get_matched_transactions()
            tagret_move = matched[0] if matched else move
            if tagret_move._l10n_fr_pdp_is_purchase():
                move.l10n_fr_pdp_flow_10_operation_type = 'purchase'
            elif tagret_move._l10n_fr_pdp_is_sale():
                move.l10n_fr_pdp_flow_10_operation_type = 'sale'
            else:
                move.l10n_fr_pdp_flow_10_operation_type = None

    @api.depends(
        'date',
        'company_id',
        'commercial_partner_id',
        'l10n_fr_pdp_flow_10_operation_type',
        'line_ids.matched_credit_ids.credit_move_id',
        'line_ids.matched_debit_ids.debit_move_id',
        'move_type',
        'state',
    )
    def _compute_l10n_fr_pdp_flow_10_report_type(self):
        for move in self:
            if (
                move.state == 'draft'
                or not move.company_id.l10n_fr_f10_enable_reporting
                or not move.company_id._pdp_get_flow_10_start_date()
                or move.date < move.company_id._pdp_get_flow_10_start_date()
                or not move._l10n_fr_pdp_get_transaction_type()  # is b2bi or b2c
            ):
                move.l10n_fr_pdp_flow_10_report_type = None
                continue
            is_purchase = move._l10n_fr_pdp_is_purchase()
            is_sale = not is_purchase and move._l10n_fr_pdp_is_sale()
            if is_purchase or is_sale:
                move.l10n_fr_pdp_flow_10_report_type = 'transaction'
            elif move.move_type == 'entry':
                if move._l10n_fr_pdp_get_matched_transactions():
                    move.l10n_fr_pdp_flow_10_report_type = 'payment'
                else:
                    if move.l10n_fr_pdp_sent_in_flow_ids:
                        # payment was sent but is not linked to an invoice anymore, must create rectificative flow
                        self.env['l10n.fr.pdp.reports.flow']._get_open_flow_and_create_if_needed(move)
                    move.l10n_fr_pdp_flow_10_report_type = None
            else:
                move.l10n_fr_pdp_flow_10_report_type = None

    # TODO master: remove with l10n_fr_pdp_error_message.
    def _compute_l10n_fr_pdp_error_message(self):
        for move in self:
            if move.l10n_fr_pdp_last_flow_id.state == 'error':
                move.l10n_fr_pdp_error_message = _('Last Flow is in error')
                continue
            errors = move._get_l10n_fr_pdp_errors()
            move.l10n_fr_pdp_error_message = '- ' + '\n- '.join(errors) if errors else None

    # -------------------------------------------------------------------------
    # Business Methods
    # -------------------------------------------------------------------------

    def _l10n_fr_pdp_get_matched_transactions(self):
        """If self is a payment move, this method returns the transactions it's paying."""
        self.ensure_one()
        if self.move_type != 'entry':
            return

        return self._get_reconciled_amls().move_id.filtered(
            lambda move: move.l10n_fr_pdp_flow_10_report_type == 'transaction' and (
                move._is_downpayment()
                or any(tax.tax_exigibility == 'on_payment' for tax in move.invoice_line_ids.tax_ids)
            )
        )

    def _l10n_fr_pdp_is_sale(self):
        self.ensure_one()
        return self.is_sale_document(include_receipts=True)

    def _l10n_fr_pdp_is_purchase(self):
        self.ensure_one()
        return self.is_purchase_document(include_receipts=False)  # Purchase receipts are not in Flow10 scope as they do not have VAT to report.

    def _get_l10n_fr_pdp_errors(self, lazy=False):
        """Return the list of validation errors for this move in the context of PDP reporting."""
        self.ensure_one()
        if self.state != 'posted' or self.l10n_fr_pdp_flow_10_report_type != 'transaction':
            return []

        def check():
            # B2C transactions are aggregated without preceding-document references.
            if transaction_type == 'b2bi' and (reference_error := self._l10n_fr_pdp_get_credit_note_reference_error()):
                yield reference_error

            if transaction_type == 'b2bi' and self.move_type in {'out_refund', 'in_refund'} and not self.reversed_entry_id:
                reference_data = self._l10n_fr_pdp_get_credit_note_reference_data()
                if reference_data['type'] != 'invalid' and not G1_05_REFERENCE_RE.fullmatch(reference_data['reference']):
                    yield _("The previous document reference does not meet the Flow 10 format requirements.")
                if reference_data['type'] == 'historical' and not 2000 <= reference_data['invoice_previous_date'].year <= 2099:
                    yield _("The previous invoice date must be between 2000 and 2099 for Flow 10.")
                if reference_data['type'] == 'global_discount' and not all(
                    2000 <= reference_data[field_name].year <= 2099 for field_name in ('period_start', 'period_end')
                ):
                    yield _("The global discount invoice period dates must be between 2000 and 2099 for Flow 10.")
                if reference_data['type'] == 'global_discount' and reference_data['period_end'] < reference_data['period_start']:
                    yield _("The global discount invoice period end date must not be before its start date.")

            if not self.company_id.partner_id._l10n_fr_pdp_get_siren():
                yield _("The company SIREN is missing or invalid.")

            if transaction_type == 'b2bi':
                partner_identifier = self.commercial_partner_id._l10n_fr_pdp_get_flow_10_identifier()[1]
                if not partner_identifier:
                    if self.commercial_partner_id.country_id in self.env.ref('base.europe').country_ids:
                        yield _("The partner VAT number is required for EU e-reporting.")
                    else:
                        yield _("The partner identifier required for Flow 10 is missing.")
                try:
                    self.commercial_partner_id.check_vat()
                except ValidationError:
                    yield _("Invalid partner VAT (%(vat)s).", vat=self.commercial_partner_id.vat)
                # G2.19 limits Flow 10 VAT identifiers to 18 characters.
                for partner in (self.company_id.partner_id, self.commercial_partner_id):
                    if len(partner._l10n_fr_pdp_get_normalized_vat(partner.vat, partner.country_id.code) or '') > 18:
                        yield _(
                            "VAT number for %s must not exceed 18 characters.",
                            partner.display_name,
                        )

            for move in (self + self._l10n_fr_pdp_get_referenced_documents()):
                if not move or move.move_type == 'entry':
                    continue
                ref_move = _(" in referenced move %s", move.name) if move != self else ""
                if not move.name or not G1_05_RE.match(move.name):
                    yield _("Move name is not valid%s.", ref_move)
                for tax in move.invoice_line_ids.tax_ids.flatten_taxes_hierarchy():
                    if tax.amount_type == 'fixed' and tax.amount >= 0 and not tax.price_include:
                        continue  # An additional fixed charge is an amount, not a VAT percentage.
                    is_valid_foreign_rate = (
                        tax.amount_type == 'percent'
                        and 0 <= tax.amount <= 100
                        and (
                            tax._l10n_fr_pdp_is_oss()
                            or move._l10n_fr_pdp_uses_foreign_vat()
                        )
                    )
                    # Reject other fixed taxes even if their amount matches an allowed VAT rate.
                    if tax.amount_type == 'fixed' or (tax.amount not in VALID_PDP_TAX_RATES and not is_valid_foreign_rate):
                        yield _(
                            "Tax %(tax)s is not supported by French e-reporting%(ref_move)s.",
                            tax=tax.display_name,
                            ref_move=ref_move,
                        )
                if transaction_type == 'b2bi':
                    partner_country_code = move.commercial_partner_id.country_id.code
                    if not partner_country_code or len(partner_country_code) != 2 or not partner_country_code.isalpha():
                        yield _("Partner country code must contain two letters%s.", ref_move)

                    if not move.partner_shipping_id.street:
                        yield _("Missing address street (line 1)%s.", ref_move)
                    if not move.partner_shipping_id.city:
                        yield _("Missing address city%s.", ref_move)
                    if not move.partner_shipping_id.zip:
                        yield _("Missing address zip code%s.", ref_move)
                    elif len(move.partner_shipping_id.zip) > 10:
                        yield _("Address zip code must not exceed 10 characters%s.", ref_move)
                    if not move.partner_shipping_id.country_id:
                        yield _("Missing address country%s.", ref_move)
                    else:
                        country_code = move.partner_shipping_id.country_id.code
                        if not country_code or len(country_code) != 2 or not country_code.isalpha():
                            yield _("Address country code must contain two letters%s.", ref_move)

        transaction_type = self._l10n_fr_pdp_get_transaction_type()
        if lazy:
            error = next(check(), False)
            return [error] if error else []
        return list(check())

    def _l10n_fr_pdp_get_referenced_documents(self):
        self.ensure_one()
        referenced = self.reversed_entry_id
        if 'debit_origin_id' in self._fields:
            referenced += self.debit_origin_id
        return referenced

    def _l10n_fr_pdp_uses_foreign_vat(self):
        """Return whether this move uses the company's foreign tax registration."""
        self.ensure_one()
        return (
            self._l10n_fr_pdp_is_sale()
            and bool(self.fiscal_position_id.foreign_vat)
            and self.tax_country_id != self.company_id.account_fiscal_country_id
        )

    def _l10n_fr_pdp_get_studio_field_value(self, field_name, field_types):
        self.ensure_one()
        field = self._fields.get(field_name)
        return self[field_name] if field and field.type in field_types else False

    def _l10n_fr_pdp_set_studio_field_value(self, field_name, field_types, value):
        self.ensure_one()
        field = self._fields.get(field_name)
        if value and field and field.type in field_types:
            self[field_name] = value

    def _l10n_fr_pdp_get_credit_note_reference_data(self):
        self.ensure_one()
        reference = self._l10n_fr_pdp_get_studio_field_value(
            STUDIO_CONTRACT_REFERENCE_FIELD,
            {'char', 'text'},
        )
        invoice_previous_date = self._l10n_fr_pdp_get_studio_field_value(
            STUDIO_INVOICE_PREVIOUS_DATE_FIELD,
            {'date'},
        )
        period_start = self._l10n_fr_pdp_get_studio_field_value(
            STUDIO_INVOICE_PERIOD_START_FIELD,
            {'date'},
        )
        period_end = self._l10n_fr_pdp_get_studio_field_value(
            STUDIO_INVOICE_PERIOD_END_FIELD,
            {'date'},
        )

        if reference and invoice_previous_date and not period_start and not period_end:
            reference_type = 'historical'
        elif reference and period_start and period_end and not invoice_previous_date:
            reference_type = 'global_discount'
        else:
            reference_type = 'invalid'

        return {
            'type': reference_type,
            'reference': reference,
            'invoice_previous_date': invoice_previous_date,
            'period_start': period_start,
            'period_end': period_end,
        }

    def _l10n_fr_pdp_get_credit_note_reference_error(self):
        self.ensure_one()
        if (
            self.move_type not in {'out_refund', 'in_refund'}
            or self.reversed_entry_id
            or self._l10n_fr_pdp_get_credit_note_reference_data()['type'] != 'invalid'
        ):
            return False
        field_labels = self.env['ir.model.fields'].get_field_string(self._name)
        return _(
            "A standalone credit note must use Studio field %(reference_field)s with either "
            "%(previous_date_field)s for a historical invoice, or %(period_start_field)s and "
            "%(period_end_field)s for a global discount.",
            reference_field=field_labels.get(STUDIO_CONTRACT_REFERENCE_FIELD) or _("Peppol contract document reference ID"),
            previous_date_field=field_labels.get(STUDIO_INVOICE_PREVIOUS_DATE_FIELD) or _("Peppol Invoice Previous Date"),
            period_start_field=field_labels.get(STUDIO_INVOICE_PERIOD_START_FIELD) or _("Peppol Invoice period Start Date"),
            period_end_field=field_labels.get(STUDIO_INVOICE_PERIOD_END_FIELD) or _("Peppol Invoice period End Date"),
        )

    def _l10n_fr_pdp_get_transaction_type(self):
        """Classify invoice for PDP reporting: b2c, b2bi, or False (domestic B2B)."""
        self.ensure_one()

        if matched_moves := self._l10n_fr_pdp_get_matched_transactions():
            # if payment, get matched move transaction type
            move = matched_moves[0]
        else:
            move = self

        company_country_code = move.company_id.account_fiscal_country_id.code
        partner_country_code = move.commercial_partner_id.country_id.code
        partner_vat = move.commercial_partner_id.vat
        operation_type = move.l10n_fr_pdp_flow_10_operation_type

        if not operation_type:
            return None

        # partner has no vat -> b2c, if is sale, else no VAT has to be reported
        if operation_type == 'sale' and (not partner_vat or len(partner_vat) == 1):
            return 'b2c'

        if not partner_country_code:
            partner_country_code = move.commercial_partner_id and self.env['res.country'].search(
                [('code', '=', move.commercial_partner_id._deduce_country_code())],
                limit=1,
            ).code
            if not partner_country_code:
                return None

        company_territory_type = drom_com_territories.get_territory_type(company_country_code)
        partner_territory_type = drom_com_territories.get_territory_type(partner_country_code)
        # One party outside French territories => International
        if not partner_territory_type or not company_territory_type:
            return 'b2bi'

        # all companies are in e-invoicing zones
        if {company_territory_type, partner_territory_type}.issubset(drom_com_territories.E_INVOICING_ZONES):
            return None  # b2b

        # All other cases: International
        return 'b2bi'

    def button_draft(self):
        for move in self:
            # Keep the sent moves of a rejected flow so it can be corrected and resent.
            if (
                move.l10n_fr_pdp_sent_in_flow_ids
                and move.state == 'posted'
                and move.l10n_fr_pdp_last_flow_id.state != 'error'
            ):
                # Ensure the RE flow exists for the move period. This must happen before clearing
                # l10n_fr_pdp_sent_in_flow_ids: a move that left the Flow 10 scope gets its RE scope
                # from the last flow it was sent in.
                # Flows are created by the system: an invoicing user may reset the move but only
                # has read access on them, hence the sudo.
                self.env['l10n.fr.pdp.reports.flow'].sudo()._get_open_flow_and_create_if_needed(move)
                # A move out of the Flow 10 scope won't be part of the RE, even if posted again.
                # Keep it in the sent moves of the previous flow, so the RE differs from it and
                # its removal is transmitted.
                if not move.l10n_fr_pdp_flow_10_report_type:
                    continue
                # When a flow is sent it compares the moves it sends vs the moves of the previous
                # flow to avoid sending the data twice if it's strictly the same.
                # Setting "l10n_fr_pdp_sent_in_flow_ids" to None will ensure the move is not already
                # considered as sent in previous flow, and allow the current flow to be sent even if
                # it's the only diffrence between the 2 flows.
                move.l10n_fr_pdp_sent_in_flow_ids = False
        return super().button_draft()
