import re
from collections import defaultdict
from datetime import datetime

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import frozendict, html2plaintext
from odoo.tools.misc import formatLang

from odoo.addons.l10n_fr_pdp.models.account_edi_proxy_user import STATUS_TO_PROCESS_CONDITION_CODE_PDP
from odoo.addons.l10n_fr_pdp.models.account_edi_xml_ubl_21_fr import CPRO_CUSTOMIZATION_ID, EN16931_CUSTOMIZATION_ID
from odoo.addons.l10n_fr_pdp.models.account_peppol_response import NEW_STATUSES
from odoo.addons.l10n_fr_pdp.models.pdp_flow import FLOW_OPEN_STATES_SELECTION, FLOW_SENT_STATES, FLOW_SENT_STATES_SELECTION
from odoo.addons.l10n_fr_pdp.utils import drom_com_territories

PAID_CODES = frozenset({'ESC', 'RAB', 'REM', 'MPA', 'MEN'})
G1_05_RE = re.compile(r'^(?! )(?!.*  )[A-Za-z0-9+\-_/ ]{1,20}(?<! )$')  # can't start with space, can't have 2 consecutive spaces, max 20 chars, allowed chars are alphanumeric, space, -, _, /, can't end with space
VALID_PDP_TAX_RATES = {0, 0.9, 1.05, 1.75, 2.1, 5.5, 7, 8.5, 9.2, 9.6, 10, 13, 19.6, 20, 20.6}
PDP_TRACKED_FIELDS = {
    'l10n_fr_pdp_last_flow_id',
    'l10n_fr_pdp_status',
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
        string="Sent in French E-Reporting Flows",
        relation='sent_account_move__pdp_flow',
        column1='move_id',
        column2='flow_id',
        copy=False,
    )
    l10n_fr_pdp_last_flow_id = fields.Many2one(
        comodel_name='l10n.fr.pdp.reports.flow',
        string="Last French E-Reporting Flow",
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

    l10n_fr_pdp_late_payment_penalties_rate = fields.Float(
        string="Late Payment Penalties Rate",
        default=10.0,
        digits=(16, 2),
        copy=False,
        readonly=True,
        help="Late payment penalties rate that applied when the invoice was posted.",
    )

    show_chorus_pro_fields = fields.Boolean(compute='_compute_show_chorus_pro_fields')
    buyer_reference = fields.Char(help="'Code de Service' in Chorus PRO.")
    contract_reference = fields.Char(help="'Numéro de Marché' in Chorus PRO.")
    purchase_order_reference = fields.Char(help="'Engagement Juridique' in Chorus PRO.")

    @api.depends('pdp_is_sent')
    def _compute_show_reset_to_draft_button(self):
        # EXTEND 'account' to hide the reset to draft button for sent PDP invoices
        super()._compute_show_reset_to_draft_button()
        relevant_moves = self.filtered(
            lambda move: move.pdp_is_sent and move.is_sale_document(include_receipts=True)
        )
        relevant_moves.show_reset_to_draft_button = False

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
                if move.currency_id.is_zero(amount):
                    amount = 0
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
                and move.partner_id.commercial_partner_id.with_company(move.company_id).l10n_fr_is_pdp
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
        collected_amounts = self._pdp_get_paid_lifecycle_amounts()
        return -self.direction_sign * sum(amount for _percent, amount in collected_amounts.items())

    def _pdp_get_paid_lifecycle_amounts(self):
        self.ensure_one()
        paid_responses = self.peppol_response_ids.filtered(
            lambda r: r.response_code == 'PD' and r.pdp_flow_number == '2' and r.pdp_ppf_state != 'error'
        )
        collected_amounts = {}
        for response in paid_responses:
            for payment_info in (response.pdp_payment_info or []):
                percent_string = payment_info.get('tax_percent')
                if percent_string and payment_info.get('type_code') in PAID_CODES and payment_info.get('currency', '').upper() == 'EUR':
                    percent = float(percent_string)
                    collected_amounts[percent] = float(collected_amounts.get(percent, 0)) + float(payment_info.get('amount', 0))
        return collected_amounts

    def _get_peppol_move_state_responses(self):
        # EXTENDS account_peppol: only keep the regular Peppol responses, see `_pdp_get_response_status` for flow 2
        return super()._get_peppol_move_state_responses().filtered(lambda r: not r.pdp_flow_number)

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
        if not self.peppol_message_uuid or not self.pdp_is_sent:
            return False
        tax_extract_responses = self.peppol_response_ids.filtered(lambda l: l.pdp_flow_number == '1' and l.peppol_state == 'done')
        if not tax_extract_responses and self.partner_id.commercial_partner_id.routing_scheme == '0225':
            return 'in_progress'
        states = set(tax_extract_responses.mapped('response_code'))
        # We prioritize 500 (admissible / 'AB') over 501 (inadmissible 'RE') in case we get both.
        # This is because sometimes there is an error during the sending after the PPF received the message.
        # Then they send us a 500 / 'admissible' while the PPF message is still "processing" on IAP side.
        if 'refused' in states:
            state = 'error'
        elif 'AP' in states:
            state = 'done'
        elif 'AB' in states:
            state = 'sent'
        elif 'RE' in states:
            state = 'error'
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
            'PMT': self.env._("In the event of late payment, a flat-rate fee of €40 for collection costs will be charged (Articles L.441-10 and D.441-5 of the Code de commerce)."),
            'PMD': self._l10n_fr_pdp_get_late_payment_penalty_note(),
            'AAB': html2plaintext(payment_term.note) if payment_term.early_discount else self.env._("No discount for early payment."),
        }

    @api.model
    def _get_ubl_cii_builder_from_xml_tree(self, tree):
        # Extends account_edi_ubl_cii
        customization_id = tree.findtext('{*}CustomizationID')
        if customization_id == CPRO_CUSTOMIZATION_ID:
            return self.env['account.edi.xml.ubl_21_fr']
        # Note: The CustomizationID alone is not enough because e.g. SuperPDP just sends `urn:cen.eu:en16931:2017`
        #       but still expects the full French validation.
        company = self.company_id or self.env.company
        if customization_id == EN16931_CUSTOMIZATION_ID and company._get_peppol_proxy_type() == 'pdp':
            return self.env['account.edi.xml.ubl_21_fr']
        return super()._get_ubl_cii_builder_from_xml_tree(tree)

    def action_pdp_open_response_wizard(self, **wizard_kwargs):
        if not (pdp_moves := self.filtered('pdp_can_send_response')):
            raise UserError(self.env._("Cannot send response for any of the journal entries."))
        wizard = self.env['pdp.response.wizard'].create({'move_ids': pdp_moves.ids, **wizard_kwargs})
        return wizard._get_records_action(name=self.env._("Send Response Message"), target='new')

    def _post(self, soft=True):
        res = super()._post(soft)
        pdp_moves = self.filtered(lambda move: move.state == 'posted')
        # The e-reporting chatter message must use the final values in the same transaction.
        # Recompute the chained fields in dependency order before logging it.
        pdp_moves = pdp_moves.with_context(skip_is_manually_modified=True)
        pdp_moves._compute_l10n_fr_pdp_flow_10_operation_type()
        pdp_moves._compute_l10n_fr_pdp_flow_10_report_type()
        pdp_moves._compute_l10n_fr_pdp_has_error()
        pdp_moves._compute_l10n_fr_pdp_last_flow_id()
        pdp_moves._compute_l10n_fr_pdp_status()
        for company, moves in self.filtered('pdp_can_send_response').grouped('company_id').items():
            company.account_peppol_edi_user._pdp_send_response(moves, 'AP')
        res._l10n_fr_pdp_set_late_payment_penalties_rate()
        return res

    def _l10n_fr_pdp_is_late_payment_penalties_applicable(self):
        self.ensure_one()
        return (
            self.state == 'posted'
            and self.is_sale_document(include_receipts=False)
            and self.company_id.l10n_fr_pdp_late_payment_penalties_applicable
        )

    def _l10n_fr_pdp_set_late_payment_penalties_rate(self):
        moves_by_company_and_period = {}
        periods_by_company = {}
        for move in self:
            if not move._l10n_fr_pdp_is_late_payment_penalties_applicable():
                continue
            period_start = move.company_id._l10n_fr_pdp_get_semester_start(move.invoice_date)
            key = (move.company_id, period_start)
            moves_by_company_and_period.setdefault(key, self.env['account.move'])
            moves_by_company_and_period[key] |= move
            periods_by_company.setdefault(move.company_id, set()).add(period_start)

        rates_by_company = {
            company: company._l10n_fr_pdp_get_late_payment_penalties_rates(period_starts)
            for company, period_starts in periods_by_company.items()
        }

        for (company, period_start), moves in moves_by_company_and_period.items():
            rate = rates_by_company[company].get(period_start)
            if rate is None:
                rate = company.l10n_fr_pdp_manual_late_payment_penalties_rate
                moves.l10n_fr_pdp_late_payment_penalties_rate = rate
                formatted_rate = formatLang(self.env, rate, digits=0 if rate.is_integer() else 2)
                warning = self.env._(
                    "The late payment penalty rate could not be updated. "
                    "The current rate of %(rate)s%% was used. If necessary, reset "
                    "the invoice to draft and adjust the rate manually in the Accounting "
                    "settings, or contact Odoo Support.",
                    rate=formatted_rate,
                )
                for move in moves:
                    move._message_log(body=warning)
            else:
                moves.l10n_fr_pdp_late_payment_penalties_rate = rate

    def _l10n_fr_pdp_get_late_payment_penalty_note(self):
        self.ensure_one()
        rate = self.l10n_fr_pdp_late_payment_penalties_rate
        formatted_rate = formatLang(self.env, rate, digits=0 if rate.is_integer() else 2)
        return self.env._(
            "Late payment penalties at an annual rate of %(rate)s%% are applied "
            "if the payment is made after the due date.",
            rate=formatted_rate,
        )

    def _track_execute(self, track_init_values, trackings, track_records=None):
        filtered_trackings = {}
        for rec_id, (changes, tracking_values) in trackings.items():
            changes = set(changes)
            if changes & PDP_TRACKED_FIELDS:
                move = self.browse(rec_id).exists()
                if move:
                    move._l10n_fr_pdp_message_log_ereporting_status()
            filtered_trackings[rec_id] = (
                changes - PDP_TRACKED_FIELDS,
                [tv for tv in tracking_values if tv.get('field_name') not in PDP_TRACKED_FIELDS],
            )
        super()._track_execute(track_init_values, filtered_trackings, track_records=track_records)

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
            flow_label = self.env._("None")
        body = (
            Markup('<ul>')
            + Markup('<li><span class="fw-bold">') + self.env._("E-reporting Flow:")
            + Markup('</span> ') + flow_label + Markup('</li>')
            + Markup('<li><span class="fw-bold">') + self.env._("E-reporting Status:")
            + Markup('</span> ') + status_label + Markup('</li>')
        )
        if (errors := (
            self.l10n_fr_pdp_last_flow_id.state == 'error'
            and [self.env._("Last Flow is in error")]
            or self._get_l10n_fr_pdp_errors()
        )):
            error_lines = Markup('').join(
                Markup('<li>') + error.lstrip('- ') + Markup('</li>')
                for error in errors
                if error
            )
            body += (
                Markup('<li><span class="fw-bold">') + self.env._("E-reporting Errors:")
                + Markup('</span><ul>') + error_lines + Markup('</ul></li>')
            )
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
            elif tagret_move.is_sale_document(include_receipts=True):
                move.l10n_fr_pdp_flow_10_operation_type = 'sale'
            else:
                move.l10n_fr_pdp_flow_10_operation_type = None

    @api.depends(
        'date',
        'company_id',
        'commercial_partner_id',
        'l10n_fr_pdp_flow_10_operation_type',
        'line_ids.matched_credit_ids.credit_move_id',
        'line_ids.matched_credit_ids.credit_move_id.move_id.pdp_is_sent',
        'line_ids.matched_debit_ids.debit_move_id',
        'line_ids.matched_debit_ids.debit_move_id.move_id.pdp_is_sent',
        'move_type',
        'pdp_is_sent',
        'state',
    )
    def _compute_l10n_fr_pdp_flow_10_report_type(self):
        for move in self:
            if move.state != 'draft' and move.pdp_is_sent:
                if move.l10n_fr_pdp_sent_in_flow_ids and move.l10n_fr_pdp_flow_10_report_type:
                    # The previous e-report must be rectified before clearing its scope.
                    self.env['l10n.fr.pdp.reports.flow']._get_open_flow_and_create_if_needed(move)
                move.l10n_fr_pdp_flow_10_report_type = None
                continue
            if (
                move.state == 'draft'
                or not move.company_id.l10n_fr_f10_enable_reporting
                or not move.company_id._pdp_get_flow_10_start_date()
                or move.date < move.company_id._pdp_get_flow_10_start_date()
                or not move._l10n_fr_pdp_get_transaction_type()  # is b2bi or b2c
                or move._l10n_fr_pdp_is_exempt_from_reporting()
            ):
                move.l10n_fr_pdp_flow_10_report_type = None
                continue
            is_purchase = move._l10n_fr_pdp_is_purchase()
            is_sale = not is_purchase and move.is_sale_document(include_receipts=True)
            if is_purchase or is_sale:
                move.l10n_fr_pdp_flow_10_report_type = 'transaction'
            elif move.move_type == 'entry':
                if move._l10n_fr_pdp_get_matched_transactions():
                    move.l10n_fr_pdp_flow_10_report_type = 'payment'
                else:
                    if move.l10n_fr_pdp_sent_in_flow_ids and move.l10n_fr_pdp_flow_10_report_type:
                        # payment was sent but is not linked to an invoice anymore, must create rectificative flow
                        self.env['l10n.fr.pdp.reports.flow']._get_open_flow_and_create_if_needed(move)
                    move.l10n_fr_pdp_flow_10_report_type = None
            else:
                move.l10n_fr_pdp_flow_10_report_type = None

    # TODO master: remove with l10n_fr_pdp_error_message.
    def _compute_l10n_fr_pdp_error_message(self):
        for move in self:
            if move.l10n_fr_pdp_last_flow_id.state == 'error':
                move.l10n_fr_pdp_error_message = self.env._('Last Flow is in error')
                continue
            errors = move._get_l10n_fr_pdp_errors()
            move.l10n_fr_pdp_error_message = '- ' + '\n- '.join(errors) if errors else None

    @api.depends(
        'commercial_partner_id',
        'commercial_partner_id.routing_endpoint',
        'commercial_partner_id.routing_scheme',
        'commercial_partner_id.peppol_supported_documents',
    )
    def _compute_show_chorus_pro_fields(self):
        for move in self:
            if move.commercial_partner_id:
                move.show_chorus_pro_fields = (
                    self.env['account.edi.xml.ubl_bis3']._is_customer_behind_chorus_pro(move.commercial_partner_id)
                    or self.env['account.edi.xml.ubl_21_fr']._pdp_is_b2g(move.commercial_partner_id)
                )
            else:
                move.show_chorus_pro_fields = False

    # -------------------------------------------------------------------------
    # Business Methods
    # -------------------------------------------------------------------------

    def _l10n_fr_pdp_get_matched_transactions(self):
        """If self is a payment move, this method returns the transactions it's paying."""
        self.ensure_one()
        if self.move_type != 'entry':
            return

        return self._get_reconciled_amls().move_id.filtered(
            lambda move: not move.pdp_is_sent and move.l10n_fr_pdp_flow_10_report_type == 'transaction' and (
                move._is_downpayment()
                or any(tax.tax_exigibility == 'on_payment' for tax in move.invoice_line_ids.tax_ids)
            )
        )

    def _l10n_fr_pdp_is_purchase(self):
        self.ensure_one()
        return self.is_purchase_document(include_receipts=False)  # Purchase receipts are not in Flow10 scope as they do not have VAT to report.

    def _l10n_fr_pdp_is_exempt_from_reporting(self):
        # CGI art. 290 I: operations exempt under art. 261 to 261 E are not reported.
        self.ensure_one()
        lines = self.invoice_line_ids.filtered(lambda line: line.display_type == 'product')
        return bool(lines) and all(
            line.tax_ids and all(
                tax.country_code == 'FR'
                and tax.ubl_cii_tax_category_code == 'E'
                and (tax.ubl_cii_tax_exemption_reason_code or '').startswith(
                    ('VATEX-FR-CGI261', 'VATEX-EU-132', 'VATEX-EU-135')
                )
                for tax in line.tax_ids.flatten_taxes_hierarchy()
            )
            for line in lines
        )

    def _get_l10n_fr_pdp_errors(self, lazy=False):
        """Return the list of validation errors for this move in the context of PDP reporting."""
        self.ensure_one()
        if self.state != 'posted' or self.l10n_fr_pdp_flow_10_report_type == 'payment':  # all the checks concerns transactions properties
            return []

        def check():
            if not self.company_id.partner_id._l10n_fr_pdp_get_siren():
                yield self.env._("The company SIREN is missing or invalid.")

            if transaction_type == 'b2bi':
                partner_identifier = self.commercial_partner_id._l10n_fr_pdp_get_flow_10_identifier()[1]
                if not partner_identifier:
                    if self.commercial_partner_id.country_id in self.env.ref('base.europe').country_ids:
                        yield self.env._("The partner VAT number is required for EU e-reporting.")
                    else:
                        yield self.env._("The partner identifier required for Flow 10 is missing.")
                try:
                    self.commercial_partner_id._check_vat()
                except ValidationError:
                    yield self.env._("Invalid partner VAT (%(vat)s).", vat=self.commercial_partner_id.vat)
                # G2.19 limits Flow 10 VAT identifiers to 18 characters.
                for partner in (self.company_id.partner_id, self.commercial_partner_id):
                    if len(partner.vat or '') > 18:
                        yield self.env._(
                            "VAT number for %s must not exceed 18 characters.",
                            partner.display_name,
                        )
                yield from self._l10n_fr_pdp_get_missing_exemption_code_errors()

            for move in (self + self._l10n_fr_pdp_get_referenced_documents()):
                if not move or move.move_type == 'entry':
                    continue
                ref_move = self.env._(" in referenced move %s", move.name) if move != self else ""
                if not move.name or not G1_05_RE.match(move.name):
                    yield self.env._("Move name is not valid%s.", ref_move)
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
                        yield self.env._(
                            "Tax %(tax)s is not supported by French e-reporting%(ref_move)s.",
                            tax=tax.display_name,
                            ref_move=ref_move,
                        )
                if transaction_type == 'b2bi':
                    partner_country_code = move.commercial_partner_id.country_id.code
                    if not partner_country_code or len(partner_country_code) != 2 or not partner_country_code.isalpha():
                        yield self.env._("Partner country code must contain two letters%s.", ref_move)

                    if not move.partner_shipping_id.street:
                        yield self.env._("Missing address street (line 1)%s.", ref_move)
                    if not move.partner_shipping_id.city:
                        yield self.env._("Missing address city%s.", ref_move)
                    if not move.partner_shipping_id.zip:
                        yield self.env._("Missing address zip code%s.", ref_move)
                    elif len(move.partner_shipping_id.zip) > 10:
                        yield self.env._("Address zip code must not exceed 10 characters%s.", ref_move)
                    if not move.partner_shipping_id.country_id:
                        yield self.env._("Missing address country%s.", ref_move)
                    else:
                        country_code = move.partner_shipping_id.country_id.code
                        if not country_code or len(country_code) != 2 or not country_code.isalpha():
                            yield self.env._("Address country code must contain two letters%s.", ref_move)

        transaction_type = self._l10n_fr_pdp_get_transaction_type()
        if lazy:
            error = next(check(), False)
            return [error] if error else []
        return list(check())

    def _l10n_fr_pdp_get_missing_exemption_code_errors(self):
        """G1.40: a VAT breakdown reported as exempt (E) requires an exemption reason code."""
        self.ensure_one()
        if self._l10n_fr_pdp_uses_foreign_vat():
            return  # Reported with category S, see _get_tax_summary().
        builder = self.env['pdp.flow.10.xml.builder']
        seller, buyer = builder._get_move_seller_and_buyer(self)
        product_lines = self.invoice_line_ids.filtered(lambda line: line.display_type == 'product')
        vat_taxes = product_lines.tax_ids.flatten_taxes_hierarchy().filtered(lambda tax: tax.amount_type != 'fixed')
        for tax in vat_taxes:
            tax_code, exemption_code, _exemption_reason = builder._get_tax_codes_and_exemption(buyer, seller, tax)
            if tax_code == 'E' and not exemption_code:
                yield self.env._(
                    "Tax %s is reported as exempt in French e-reporting and requires a Tax Exemption Reason Code.",
                    tax.display_name,
                )
        # Lines without any tax have their own VAT breakdown, see _get_tax_summary().
        if any(not line.tax_ids for line in product_lines):
            tax_code, exemption_code, _exemption_reason = builder._get_tax_codes_and_exemption(buyer, seller, False)
            if tax_code == 'E' and not exemption_code:
                yield self.env._(
                    "Lines without tax are reported as exempt in French e-reporting: "
                    "set a tax with a Tax Exemption Reason Code on them.",
                )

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
            self.is_sale_document(include_receipts=True)
            and bool(self.fiscal_position_id.foreign_vat)
            and self.tax_country_id != self.company_id.account_fiscal_country_id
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

    def _need_ubl_cii_xml(self, invoice_edi_format):
        self.ensure_one()
        builder = self.partner_id.commercial_partner_id._get_edi_builder(invoice_edi_format)
        if 'email' not in self.env.context.get('sending_method', []) or invoice_edi_format != 'ubl_21_fr' or builder is None:
            return super()._need_ubl_cii_xml(invoice_edi_format)

        _xml_content, errors = builder._export_invoice(self)
        if errors:
            return False
        return super()._need_ubl_cii_xml(invoice_edi_format)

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
                self.env['l10n.fr.pdp.reports.flow']._get_open_flow_and_create_if_needed(move)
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

    def _get_import_file_type(self, file_data):
        """ Identify UBL files. """
        # EXTENDS 'account'
        if (tree := file_data['xml_tree']) is not None:
            customization_id = tree.findtext('{*}CustomizationID')
            if customization_id == CPRO_CUSTOMIZATION_ID:
                return 'account.edi.xml.ubl_21_fr'
            if self.env.company._get_peppol_proxy_type() == 'pdp' and customization_id == EN16931_CUSTOMIZATION_ID:
                return 'account.edi.xml.ubl_21_fr'
        return super()._get_import_file_type(file_data)
