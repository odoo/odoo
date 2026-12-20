from types import MappingProxyType

from odoo import api, fields, models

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

    # TODO: remove in master
    @api.model
    def fields_get(self, allfields=None, attributes=None):
        for field_name in ['response_code', 'pdp_ref_response_code']:
            self.env['res.config.settings']._pdp_ensure_selection_value('account.peppol.response', field_name, 'endorsed')
        return super().fields_get(allfields, attributes)

    @api.depends('move_id.peppol_response_ids')
    def _compute_pdp_ppf_state(self):
        for response in self:
            lifecycles = response._get_linked_record().peppol_response_ids.filtered(
                lambda r: r.pdp_flow_number == '6' and r.pdp_ref_uuid == response.peppol_message_uuid
            )
            states = set(lifecycles.mapped('response_code'))
            result = False
            if {'refused', 'RE'} & states:
                result = 'error'
            elif lifecycles:
                result = 'received'
            response.pdp_ppf_state = result
