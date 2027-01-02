import base64
import calendar
import logging
from lxml import etree
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

PDP_INTERFACE_CODE = 'FFE1025A'
PDP_APP_CODE_QUAL = 'PPF262'  # ODOO raccordement EDI QUAL
PDP_APP_CODE_PROD = 'PDP257'  # ODOO raccordement EDI PROD
# ready ──> sent ┬─> completed
#             ^  └─> error ─┐
#             └─────────────┘
FLOW_OPEN_STATES_SELECTION = [
    ('ready', 'Ready'),
]
FLOW_SENT_STATES_SELECTION = [
    ('error', 'Error'),
    ('sent', 'Sent'),
    ('completed', 'Completed'),
]  # once a flow is sent, sent move_id's and xml payload must stay immutable
FLOW_OPEN_STATES = tuple(dict(FLOW_OPEN_STATES_SELECTION))
FLOW_SENT_STATES = tuple(dict(FLOW_SENT_STATES_SELECTION))


class PdpFlow(models.Model):
    _name = 'l10n.fr.pdp.reports.flow'
    _description = 'French PDP Flow'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc'

    name = fields.Char()
    state = fields.Selection(
        selection=FLOW_OPEN_STATES_SELECTION + FLOW_SENT_STATES_SELECTION,
        string="Status",
        required=True,
        default='ready',
    )
    payload_id = fields.Many2one('ir.attachment', string="XML Payload", compute='_compute_payload_attachment')
    transport_status = fields.Char(help="Raw status returned by the PDP transport API.")
    transport_message = fields.Text(help="Additional message or error returned by the PDP transport API.")
    report_type = fields.Selection(
        selection=[('transaction', "Transaction"), ('payment', "Payment")],
        required=True,
        default='transaction',
    )
    operation_type = fields.Selection(
        selection=[('sale', "Sales"), ('purchase', "Acquisitions")],
        required=True,
        default='sale',
        help="Defines whether the flow reports sales or acquisition transactions.",
    )
    transmission_type = fields.Selection(
        selection=[('initial', "Initial"), ('rectificative', "Rectificative")],
        help="Type of flow transmission.",
        compute='_compute_transmission_type',
    )
    initial_flow_id = fields.Many2one(comodel_name='l10n.fr.pdp.reports.flow')
    rectificative_flow_ids = fields.One2many(comodel_name='l10n.fr.pdp.reports.flow', inverse_name='initial_flow_id')
    pdp_flow_id = fields.Char(readonly=True)
    period_start = fields.Date(required=True)
    period_end = fields.Date(required=True)
    due_period_start = fields.Date(required=True)
    due_period_end = fields.Date(required=True)
    periodicity_code = fields.Char()
    company_id = fields.Many2one(
        comodel_name='res.company',
        string="Company",
        required=True,
        default=lambda self: self.env.company,
    )
    move_ids = fields.Many2many(
        comodel_name='account.move',
        help="Invoices/Payments reported in this flow.",
        compute='_compute_move_ids',
    )
    sent_move_ids = fields.Many2many(
        comodel_name='account.move',
        relation='sent_account_move__pdp_flow',
        column1='flow_id',
        column2='move_id',
    )
    error_moves_count = fields.Integer(compute='_compute_move_ids')
    error_move_message = fields.Text(string="Invalid Invoice Details")
    period_status = fields.Selection(
        selection=[
            ('open', "Open"),
            ('grace', "Grace"),
            ('closed', "Closed"),
        ],
        string="Period Status",
        compute='_compute_period_status',
        help="Current status of the reporting period: Open (before grace), Grace (can send), Closed (after deadline).",
    )

    # -------------------------------------------------------------------------
    # Compute Methods
    # -------------------------------------------------------------------------

    @api.depends('company_id', 'period_start', 'period_end', 'report_type', 'operation_type')
    def _compute_move_ids(self):
        # get all the moves for which this is the orignial flow but also all the moves linked to any flow with same scope
        for flow in self:
            flow.move_ids = flow._get_moves()
            flow.error_moves_count = sum(flow.move_ids.mapped('l10n_fr_pdp_has_error'))

    def _compute_payload_attachment(self):
        """Compute the payload attachment record linked to this flow."""
        attachments = self.env['ir.attachment'].search([
            ('res_model', '=', self._name),
            ('res_id', 'in', self.ids),
            ('mimetype', '=', 'application/xml'),
            ('name', 'not like', 'message.%'),
        ], order='id desc')
        attachments_map = {}
        for attachment in attachments:
            attachments_map.setdefault(attachment.res_id, attachment)
        for flow in self:
            flow.payload_id = attachments_map.get(flow.id)

    @api.depends('due_period_start', 'due_period_end')
    def _compute_period_status(self):
        """Compute the current status of the reporting period."""
        today = fields.Date.context_today(self)
        for flow in self:
            if not flow.due_period_start or not flow.due_period_end:
                flow.period_status = False
            elif today < flow.due_period_start:
                flow.period_status = 'open'
            elif today <= flow.due_period_end:
                flow.period_status = 'grace'
            else:
                flow.period_status = 'closed'

    @api.depends('initial_flow_id')
    def _compute_transmission_type(self):
        for flow in self:
            flow.transmission_type = 'rectificative' if flow.initial_flow_id else 'initial'

    # -------------------------------------------------------------------------
    # CRUD Methods
    # -------------------------------------------------------------------------

    @api.ondelete(at_uninstall=False)
    def _ondelete_flow(self):
        if any(flow.state in FLOW_SENT_STATES for flow in self):
            raise UserError(_("You cannot delete sent flows."))

    # -------------------------------------------------------------------------
    # Business Methods - Validation
    # -------------------------------------------------------------------------

    @api.model
    def _get_scope_params_for_move(self, move):
        """ This method returns a flow 10 scope dict for a move
        but it DOES NOT verify if move is eligible for flow 10
        """
        report_type = move.l10n_fr_pdp_flow_10_report_type
        last_sent_flow = move.l10n_fr_pdp_sent_in_flow_ids.sorted('id')[-1:]
        if not report_type and last_sent_flow:
            # The move left the Flow 10 scope after being reported (e.g. the customer got a VAT
            # number). Its RE must target the scope it was reported in, not its current (empty) one.
            return {
                'company_id': last_sent_flow.company_id.id,
                'period_start': last_sent_flow.period_start,
                'period_end': last_sent_flow.period_end,
                'operation_type': last_sent_flow.operation_type,
                'report_type': last_sent_flow.report_type,
            }
        transaction = move if report_type == 'transaction' else move._l10n_fr_pdp_get_matched_transactions()[0]
        period_data = self._get_period_flow_properties(move.company_id, move.date, report_type)
        operation_type = 'purchase' if transaction._l10n_fr_pdp_is_purchase() else 'sale'
        return {
            'company_id': move.company_id.id,
            'period_start': period_data['period_start'],
            'period_end': period_data['period_end'],
            'operation_type': operation_type,
            'report_type': report_type,
        }

    @api.model
    def _get_open_flow_and_create_if_needed(self, move):
        """ This returns a flow that meets the move scope and that is open.
        It creates a new initial flow or a rectificative flow if needed.
        """
        scope_params = self._get_scope_params_for_move(move)
        report_type = scope_params['report_type']
        period_data = self._get_period_flow_properties(move.company_id, move.date, report_type)
        existing_flows = self.search(
            domain=[(key, '=', value) for key, value in scope_params.items()],
            order='id',
        )
        # If last flow is sent, create a new rectificative one.
        is_rectificative = existing_flows and existing_flows[-1].state in FLOW_SENT_STATES

        if not existing_flows or is_rectificative:
            name = ' • '.join([
                f'{period_data["period_start"]} > {period_data["period_end"]}',
                _('Transaction') if report_type == 'transaction' else _('Payment'),
                _('Sale') if scope_params['operation_type'] == 'sale' else _('Purchase'),
                _('Rect.') if is_rectificative else _('Init.'),
            ])
            existing_flows += self.create({
                **scope_params,
                'name': name,
                'due_period_start': period_data['due_period_start'],
                'due_period_end': period_data['due_period_end'],
                'initial_flow_id': existing_flows[0].id if is_rectificative else None,
            })
            existing_flows[-1]._get_moves()._compute_l10n_fr_pdp_last_flow_id()  # update last flow of moves

        return existing_flows[-1]

    # -------------------------------------------------------------------------
    # Business Methods - Payload Building
    # -------------------------------------------------------------------------

    def _build_payload(self, moves=None):
        """Build single XML payload for the entire flow period."""
        invalid_move_states = {None, 'out_of_scope'}
        for flow in self:
            if flow.state not in FLOW_OPEN_STATES + ('error',):
                raise UserError(_("Flow %(name)s has already been sent.", name=flow.name))

            if moves is None:
                moves = flow._get_moves()
            valid_moves = moves.filtered(
                lambda move: move.l10n_fr_pdp_status not in invalid_move_states and not move.l10n_fr_pdp_has_error
            )

            if not flow.initial_flow_id and not valid_moves:
                flow._message_post_once(_("Payload build failed: no valid invoices."))
                continue

            payload = self.env['pdp.flow.10.xml.builder']._build_payload(flow, valid_moves)
            filename = flow._get_tracking_id() + '.xml'

            if flow.payload_id and flow.state != 'error':
                flow.payload_id.unlink()
            flow.payload_id = self.env['ir.attachment'].create({
                'name': filename,
                'datas': payload,
                'res_model': flow._name,
                'res_id': flow.id,
                'type': 'binary',
                'mimetype': 'application/xml',
            })

            # Log build completion
            invalid_count = len(moves) - len(valid_moves)
            if invalid_count:
                flow._message_post_once(_(
                    "Payload built with %(valid)s valid invoice(s) and %(invalid)s error(s).",
                    valid=len(valid_moves),
                    invalid=invalid_count,
                ))
            else:
                flow._message_post_once(_(
                    "Payload built successfully with %(count)s invoice(s).",
                    count=len(valid_moves),
                ))

    def _get_tracking_id(self):
        self.ensure_one()
        tracking_parts = [f'{self.id:x}']
        if send_attempt := self.env.context.get('l10n_fr_pdp_send_attempt'):
            tracking_parts.append(f'_{send_attempt}')
        tracking_parts.extend([
            self.operation_type[0],
            self.report_type[0],
            "R" if self.initial_flow_id else "I",
            self.period_start.strftime("%y%m%d")
        ])
        return ''.join(tracking_parts).upper().zfill(19)

    # -------------------------------------------------------------------------
    # Business Methods - Sending
    # -------------------------------------------------------------------------

    def action_send(self, check_totp=True):
        """Send flow payload to transport gateway. The parameter check totp is no longer useful and will be remove in master """
        for flow in self:
            if flow.state not in FLOW_OPEN_STATES + ('error',):
                continue

            valid_moves_ids = []
            error_moves_ids = []
            flow_moves = flow._get_moves()
            for move in flow_moves:
                if not move.l10n_fr_pdp_status or move.l10n_fr_pdp_status == 'out_of_scope':
                    continue
                if move.l10n_fr_pdp_has_error:
                    error_moves_ids.append(move.id)
                else:
                    valid_moves_ids.append(move.id)

            if flow.initial_flow_id:
                previous_flow = (flow.initial_flow_id + flow.initial_flow_id.rectificative_flow_ids - flow).sorted('id')[-1]
                if previous_flow.state not in FLOW_SENT_STATES:
                    flow._message_post_once(_(
                        "Previous flow %(name)s shoul have been sent.",
                        name=previous_flow.name
                    ))
                    continue
                valid_moves = self.env['account.move'].browse(valid_moves_ids)
                if flow.state != 'error' and flow._is_same_as_flow(previous_flow, valid_moves):
                    # Nothing to rectify: the moves stay reported as they are in the previous flow.
                    valid_moves.l10n_fr_pdp_sent_in_flow_ids += previous_flow
                    previous_flow._message_post_once(_(
                        "The rectificative flow %(name)s was identical to this flow and has been deleted.",
                        name=flow.name,
                    ))
                    flow_url = '/web#id=%s&amp;model=l10n.fr.pdp.reports.flow&amp;view_type=form' % flow.id
                    messages = self.env['mail.message'].search([
                        ('model', '=', 'account.move'),
                        ('res_id', 'in', flow_moves.ids),
                        ('message_type', '=', 'notification'),
                        ('body', 'like', flow_url),
                    ])
                    body = Markup('<p>%s</p><p>%s</p>') % (flow.name, _("Deleted: no changes to report"))
                    for message in messages:
                        self.env['account.move'].browse(message.res_id)._message_update_content(message, body, strict=False)
                    flow.unlink()
                    flow_moves._compute_l10n_fr_pdp_last_flow_id()
                    continue
            elif not valid_moves_ids:
                flow._message_post_once(_("No valid transactions/payments to send."))
                continue

            if flow.state == 'error':
                send_attempt = self.env['ir.attachment'].search_count([
                    ('res_model', '=', flow._name),
                    ('res_id', '=', flow.id),
                    ('mimetype', '=', 'application/xml'),
                    ('name', 'not like', 'message.%'),
                ])
                flow = flow.with_context(l10n_fr_pdp_send_attempt=max(1, send_attempt))
            flow._build_payload(flow_moves)

            response = flow._send_to_proxy()
            flow.write({
                'pdp_flow_id': response['flow_id'].split('_')[-1],
                'state': 'sent',
                'transport_status': False,
                'transport_message': False,
            })

            # Post audit messages on sent moves
            if flow.state in FLOW_SENT_STATES:
                valid_moves = self.env['account.move'].browse(valid_moves_ids)
                flow._post_sent_message_on_moves(valid_moves)
                valid_moves.l10n_fr_pdp_sent_in_flow_ids += flow

            # Log send result
            flow._message_post_once(_(
                "Flow sent: status %(status)s, (message uuid %(transport)s).",
                status=flow.state,
                transport=response['uuid'],
            ))

            # create rectificative flow for error moves that must still be send
            if error_moves_ids:
                error_move = self.env['account.move'].browse(error_moves_ids[0])
                self._get_open_flow_and_create_if_needed(error_move)

        return True

    def _post_sent_message_on_moves(self, moves):
        """Post audit message on successfully sent moves."""
        self.ensure_one()
        flow_link = Markup('<a href="/web#id=%s&amp;model=l10n.fr.pdp.reports.flow&amp;view_type=form">%s</a>') % (self.id, self.name)
        body = _("E-reports %s sent", flow_link)
        for move in moves:
            move.message_post(body=body, subtype_xmlid='mail.mt_note')

    def _get_pdp_proxy_user(self):
        self.ensure_one()
        proxy_user = self.company_id.account_peppol_edi_user
        if not proxy_user:
            raise UserError(_(
                "No active PDP proxy user is configured for company %(company)s.",
                company=self.company_id.display_name,
            ))
        return proxy_user

    def _send_to_proxy(self):
        self.ensure_one()
        if not self.payload_id:
            raise UserError(_("The flow payload is missing. Build the payload before sending."))
        proxy_user = self._get_pdp_proxy_user()
        payload_doc = {
            'flow_number': 10,
            'filename': self.payload_id.name,
            'ubl': self.payload_id.datas.decode(),
            'external_ref': self._get_tracking_id(),
        }

        result = proxy_user._call_peppol_proxy(
            proxy_user._get_peppol_proxy_endpoint('1/send_document'),
            {'documents': [payload_doc]},
        )
        ppf_messages = result.get('ppf_messages') or []
        if not ppf_messages:
            raise UserError(_("The PDP proxy did not return a flow tracking identifier."))

        proxy_message = ppf_messages[0]
        return {
            'uuid': proxy_message.get('uuid'),
            'flow_id': proxy_message.get('flow_id'),
        }

    # -------------------------------------------------------------------------
    # Business Methods - Deadline Window
    # -------------------------------------------------------------------------

    @api.model
    def _get_period_flow_properties(self, company_id, date, report_type):
        """
        This method returns a dict with start/end dates for the period and due period.
        Where period is the time frame in which the revelvant move are, and the due period
        is the time window in which the report must be send. Sometimes the due period is only one day.
        This depends on the report type and the company perdiodicity.
                               +----------------------------------------------------+-----------------------------------+
                               | transactions flow                                  | payment flow                      |
                               +---------------------+------------------------------+-----------+-----------------------+
                               | period              | due                          | period    | due                   |
        +----------------------+---------------------+------------------------------+-----------+-----------------------+
        | normal_monthly       | Decade:             | 10 days after end of period: | monthly   | 10th of next month    |
        |                      | from day 1 to 10,   | 20th,                        |           |                       |
        |                      | 11 to 20,           | end of month                 |           |                       |
        |                      | 20 to end of month  | 10th of next month           |           |                       |
        +----------------------+---------------------+------------------------------+-----------+-----------------------+
        | normal_quarterly     | monthly             | 10th of next month           | monthly   | 10th of next month    |
        +----------------------+---------------------+------------------------------+-----------+-----------------------+
        | simplified_monthly   | monthly             | between 25th and 30th        | monthly   | between 25th and 30th |
        |                      |                     | of next month                |           | of next month         |
        +----------------------+---------------------+------------------------------+-----------+-----------------------+
        | simplified_bimonthly | bimonthly           | between 25th and 30th        | bimonthly | between 25th and 30th |
        |                      |                     | of next month                |           | of next month         |
        +----------------------+---------------------+------------------------------+-----------+-----------------------+

        """

        def get_monthly_period(date):
            return date.replace(day=1), date.replace(day=last_month_day)

        def get_next_10th_due(date):
            return date.replace(day=10, month=date.month % 12 + 1, year=date.year + (date.month // 12))

        def get_end_of_month_window_after(date):
            month = date.month % 12 + 1
            year = date.year + (date.month // 12)
            return date.replace(
                day=25,
                month=month,
                year=year
            ), date.replace(
                day=min(30, calendar.monthrange(year, month)[1]),
                month=month,
                year=year
            )

        last_month_day = calendar.monthrange(date.year, date.month)[1]

        if company_id.l10n_fr_pdp_periodicity == 'normal_monthly':
            if report_type == 'transaction':
                if date.day <= 10:
                    period_start, period_end = date.replace(day=1), date.replace(day=10)
                    due_period_start = due_period_end = date.replace(day=20)
                elif date.day <= 20:
                    period_start, period_end = date.replace(day=11), date.replace(day=20)
                    due_period_start = due_period_end = date.replace(day=last_month_day)
                else:
                    period_start, period_end = date.replace(day=21), date.replace(day=last_month_day)
                    due_period_start = due_period_end = date.replace(day=10, month=date.month % 12 + 1, year=date.year + (date.month // 12))
            else:
                period_start, period_end = get_monthly_period(date)
                due_period_start = due_period_end = get_next_10th_due(date)
        elif company_id.l10n_fr_pdp_periodicity == 'normal_quarterly':
            period_start, period_end = get_monthly_period(date)
            due_period_start = due_period_end = get_next_10th_due(date)
        elif company_id.l10n_fr_pdp_periodicity == 'simplified_monthly':
            period_start, period_end = get_monthly_period(date)
            due_period_start, due_period_end = get_end_of_month_window_after(period_end)
        else:  # simplified_bimonthly
            period_start = date.replace(month=date.month - (date.month - 1) % 2, day=1)
            period_end = date.replace(
                month=period_start.month + 1,
                day=calendar.monthrange(date.year, period_start.month + 1)[1]
            )
            due_period_start, due_period_end = get_end_of_month_window_after(period_end)

        return {
            'period_start': period_start,
            'period_end': period_end,
            'due_period_start': due_period_start,
            'due_period_end': due_period_end,
        }

    # -------------------------------------------------------------------------
    # Business Methods - Utilities
    # -------------------------------------------------------------------------

    def _message_post_once(self, body, subtype='mail.mt_note'):
        """Post message if it differs from the last one to avoid chatter spam."""
        self.ensure_one()
        last_body = self.message_ids[:1].body if self.message_ids else None
        if last_body == body:
            return
        self.message_post(body=body, subtype_xmlid=subtype)

    def _log_cron_event(self, message):
        """Post message to flow chatter."""
        for flow in self:
            flow._message_post_once(message)

    def _get_moves(self):
        self.ensure_one()
        if self.state in FLOW_SENT_STATES:
            return self.sent_move_ids
        moves = self.env['account.move'].search_fetch(
                domain=[
                    ('company_id', '=', self.company_id.id),
                    ('date', '>=', self.period_start),
                    ('date', '<=', self.period_end),
                    ('state', '=', 'posted'),
                    ('l10n_fr_pdp_flow_10_report_type', '=', self.report_type),
                    ('l10n_fr_pdp_flow_10_operation_type', '=', self.operation_type),
                ],
                field_names=['l10n_fr_pdp_status'],
                order='id',
            )
        # To prevent computing all moves linked to a partner when a change is made to a partner,
        # the l10n_fr_pdp_has_error compute does not depends on all fields that might influance it's value.
        # This triggers a compute on moves that matter.
        moves._compute_l10n_fr_pdp_has_error()
        return moves

    def _is_same_as_flow(self, flow, moves):
        """ Return whether reporting `moves` in this flow would send the same content as the last payload of `flow`. """
        self.ensure_one()

        def get_report_content(raw_payload):
            # The header always differs (id, issue date time, IN/RE type code): only compare the reported data.
            return [etree.tostring(node) for node in etree.fromstring(raw_payload) if node.tag != 'ReportDocument']

        payload = self.env['pdp.flow.10.xml.builder']._build_payload(self, moves)
        return get_report_content(base64.b64decode(payload)) == get_report_content(flow.payload_id.raw)

    # -------------------------------------------------------------------------
    # Actions
    # -------------------------------------------------------------------------

    def action_build_payload_manual(self):
        """Manual trigger for payload building."""
        if any(flow.state == 'error' for flow in self):
            raise UserError(_("Rejected flows are rebuilt when resent."))
        self._build_payload()
        _logger.info('Manual payload build triggered for flows: %s', self.ids)
        return True

    def action_send_from_ui(self):
        """Send flow from UI with error checking."""
        ctx = dict(self.env.context)
        today = fields.Date.context_today(self)
        for flow in self:
            if flow.error_moves_count and not (ctx.get('ignore_error_invoices') or today == flow.due_period_end):
                raise UserError(_(
                    "This flow still contains invoices with validation errors. "
                    "Fix them or use the 'Send without invalid invoices' button.",
                ))
        _logger.info('Manual transport submission triggered for flows: %s', self.ids)
        self.with_context(ctx).action_send()
        if not self.exists():
            # Identical rectificative flows are deleted when sent.
            return self.env['ir.actions.act_window']._for_xml_id('l10n_fr_pdp.l10n_fr_pdp_reports_action_flows')
        return True

    def action_view_error_moves(self):
        """Open list view of invalid invoices."""
        error_moves = self._get_moves().filtered('l10n_fr_pdp_has_error')
        return self._get_moves_action(error_moves, _("Invalid Invoices"))

    def action_open_send_wizard(self):
        """Open send wizard if errors exist, otherwise send directly."""
        self.ensure_one()
        if not self.error_moves_count:
            return self.action_send_from_ui()
        view = self.env.ref('l10n_fr_pdp.l10n_fr_pdp_view_send_wizard_form', raise_if_not_found=False)
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'l10n.fr.pdp.reports.send.wizard',
            'view_mode': 'form',
            'view_id': view.id if view else False,
            'target': 'new',
            'context': {'default_flow_id': self.id},
        }

    def action_view_moves(self):
        """Open list view of related invoices."""
        return self._get_moves_action(self._get_moves(), _("Related Invoices"))

    def _get_moves_action(self, moves, name):
        """Return an action opening the given moves in the e-reporting list view."""
        ereporting_view = self.env.ref("l10n_fr_pdp.l10n_fr_pdp_list_view_move_ereporting", raise_if_not_found=False)
        view = ereporting_view.id if ereporting_view else False
        return moves._get_records_action(
            name=name,
            views=[(view, 'list'), (False, 'form')],
            domain=[('id', 'in', moves.ids)],
            context={'create': False, 'group_by': ['move_type'], 'expand': True, 'l10n_fr_pdp_flow_id': self.id},
        )

    def action_view_initial(self):
        return self.initial_flow_id._get_records_action()

    # -------------------------------------------------------------------------
    # Cron
    # -------------------------------------------------------------------------

    def _cron_update_and_send_flows(self):
        companies = self.env['res.company'].search([
            ('l10n_fr_f10_enable_reporting', '=', True),
        ])
        for company in companies:
            _logger.info('Running PDP flow handler cron for company %s', company.id)
            try:
                self._cron_process_company(company)
            except Exception:
                _logger.exception('Failed to handle PDP flows for company %s', company.id)

    def _cron_process_company(self, company):
        today = fields.Date.today()
        sudo_ready_flows = self.sudo().search([
            ('company_id', '=', company.id),
            ('state', '=', 'ready'),
            '|',
            ('initial_flow_id', '!=', None),
            ('due_period_start', '>=', today),
            ('due_period_end', '<=', today),
        ])
        for flow in sudo_ready_flows:
            try:
                if flow.transmission_type == 'initial':
                    if today < flow.due_period_start:
                        continue
                    if not flow._get_moves():
                        # Nothing to report anymore for the period (e.g. its moves were cancelled).
                        flow.unlink()
                        continue
                    if flow.error_moves_count and today < flow.due_period_end:
                        continue
                else:
                    # RE flows: send immediately when ready (no deadline constraint)
                    if flow.state != 'ready' or flow.error_moves_count:
                        continue
                flow.with_company(flow.company_id).sudo().action_send(check_totp=False)
                if not flow.exists():
                    continue
                flow._log_cron_event(
                    _("Flow automatically sent by cron (status: %(status)s). %(extra)s",
                      status=flow.transport_status or flow.state,
                      extra=_("Invalid invoices were excluded.") if flow.error_moves_count else ""),
                )
            except Exception:
                _logger.exception('Failed to send Flow 10 %s', flow.name)
