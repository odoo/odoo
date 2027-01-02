from datetime import datetime
from types import MappingProxyType

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)

NEW_STATUSES = MappingProxyType({
    'submitted': _lt('Submitted'),  # required by PPF
    'made_available': _lt('Made Available'),  # required by Peppol
    'refused': _lt('Refused'),  # required by Peppol and PPF; used for PPF messages
    'cancelled': _lt('Cancelled'),
    # Added for Chorus Pro:
    'sent': _lt('Sent'),
    'suspended': _lt('Suspended'),
    'completed': _lt('Completed'),
    'in_hand': _lt('In Hand'),
    'partially_approved': _lt('Partially Approved'),
    'contested': _lt('Contested'),
    'payment_sent': _lt('Payment Sent'),
    'endorsed': _lt('Endorsed'),
    'routing_error': _lt('Routing Error'),
    'direct_payment_requested': _lt('Direct Payment Requested'),
    'factored': _lt('Factored'),
    'factored_confidential': _lt('Factored Confidentially'),
    'payee_account_changed': _lt('Payee Account Changed'),
    'not_factored': _lt('Not Factored'),
})

PDP_STATUSES = MappingProxyType({
    'AB': _lt('Received'),  # required by Peppol and PPF; used for PPF messages
    'AP': _lt('Approved'),  # used for PPF messages
    'PD': _lt('Payment'),  # required by PPF
    'RE': _lt('Rejected'),  # required by Peppol and PPF; used for PPF messages
    **NEW_STATUSES,
})

PEPPOL_TO_PDP_STATUS = MappingProxyType({
    'AB': 'received',
    'AP': 'approved',
    'PD': 'paid',
    'RE': 'rejected',
})

SALE_RESPONSE_STATUSES = ('PD', 'cancelled', 'completed')
PURCHASE_RESPONSE_STATUSES = ('refused', 'AP', 'suspended')
REASON_REQUIRING_STATUSES = frozenset({'refused', 'suspended'})
STATUS_TO_REQUIRED_MOVE_STATE = MappingProxyType({
    'AP': 'posted',
    'cancelled': 'cancel',
    'refused': 'cancel',
})


class AccountPeppolResponse(models.Model):
    _inherit = 'account.peppol.response'

    response_code = fields.Selection(
        selection_add=[(status, lt._source) for status, lt in NEW_STATUSES.items()],
        ondelete={value: 'cascade' for value in NEW_STATUSES},
    )
    pdp_ref_response_code = fields.Selection(
        string="Original Response Code",
        selection=[(status, lt._source) for status, lt in PDP_STATUSES.items()],
    )
    pdp_flow_number = fields.Selection(
        string="Flow Number",
        selection=[
            ('1', 'Tax Extract'),
            ('2', 'Status'),
            ('6', 'Mandatory Status'),
            ('10', 'Report'),
        ],
    )
    pdp_issue_date = fields.Datetime(string="Issue Date")
    pdp_status_info = fields.Text(string="Status Info")
    pdp_payment_info = fields.Json(string="Payment Info")
    pdp_ref_uuid = fields.Char('Referenced UUID')
    pdp_ppf_state = fields.Selection(
        selection=[
            ('sent', 'Sent'),
            ('received', 'received'),
            ('error', 'Error'),
        ],
        compute='_compute_pdp_ppf_state',
        string='PPF Status',
        store=True,
    )
    pdp_can_resend = fields.Boolean(compute='_compute_pdp_can_resend')

    # TODO: remove in master
    @api.model
    def fields_get(self, allfields=None, attributes=None):
        for field_name in ['response_code', 'pdp_ref_response_code']:
            self.env['res.config.settings']._pdp_ensure_selection_value('account.peppol.response', field_name, 'endorsed')
        return super().fields_get(allfields, attributes)

    @api.depends('move_id.peppol_response_ids')
    def _compute_pdp_ppf_state(self):
        for response in self:
            lifecycles = response.move_id.peppol_response_ids.filtered(
                lambda r: r.pdp_flow_number == '6' and r.pdp_ref_uuid and r.pdp_ref_uuid == response.peppol_message_uuid
            )
            states = set(lifecycles.mapped('response_code'))
            # Without a PPF lifecycle, keep the status of the sending to the PPF.
            result = response.pdp_ppf_state
            if {'refused', 'RE'} & states:
                result = 'error'
            elif lifecycles:
                result = 'received'
            response.pdp_ppf_state = result

    @api.depends('move_id.state', 'move_id.peppol_response_ids.peppol_state', 'pdp_ppf_state')
    def _compute_pdp_can_resend(self):
        for response in self:
            move = response.move_id
            status = response.response_code
            if move.is_sale_document(include_receipts=True):
                sendable_statuses = SALE_RESPONSE_STATUSES
            else:
                sendable_statuses = PURCHASE_RESPONSE_STATUSES
            if status == 'PD':
                # Several payments can be reported, and a payment refused by the PPF is sent again by the cron.
                is_outdated = response.pdp_ppf_state == 'error'
            else:
                is_outdated = any(
                    other.pdp_flow_number == '2'
                    and other.peppol_state != 'error'
                    and other.response_code != 'PD'
                    and other.response_code in sendable_statuses
                    and other._pdp_get_sending_order() > response._pdp_get_sending_order()
                    for other in move.peppol_response_ids
                )
            response.pdp_can_resend = (
                response.peppol_state == 'error'
                and response.pdp_flow_number == '2'
                and status in sendable_statuses
                and move.state == STATUS_TO_REQUIRED_MOVE_STATE.get(status, move.state)
                and move.pdp_can_send_response
                and not is_outdated
            )

    def _pdp_get_sending_order(self):
        self.ensure_one()
        return self.pdp_issue_date or datetime.min, self._origin.id

    def action_pdp_resend(self):
        self.ensure_one()
        if not self.pdp_can_resend:
            raise UserError(self.env._("This response cannot be sent again."))

        move = self.move_id
        if self.response_code in REASON_REQUIRING_STATUSES:
            # The reason code is not stored on the response: the user has to select it again.
            return move.action_pdp_open_response_wizard(status=self.response_code, note=self.pdp_status_info)

        info = {'note': self.pdp_status_info, 'payments': self.pdp_payment_info}
        edi_user = move.company_id.account_peppol_edi_user.with_company(move.company_id)
        transmission_values = edi_user._pdp_transmit_response(
            move,
            self.response_code,
            {move.peppol_message_uuid: {key: value for key, value in info.items() if value}},
        )
        # Update this response instead of creating another one: each 'Paid' response counts in the reported payments.
        # The PPF status belongs to the previous sending.
        self.write({**transmission_values[move], 'pdp_ppf_state': False})
        if self.peppol_state != 'error':
            return True
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'danger',
                'message': self.env._("The response could not be sent. The reason is in the chatter of %s.", move.display_name),
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
