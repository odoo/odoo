from odoo import fields, models
from odoo.fields import Domain

from odoo.addons.sms_textsms.tools.sms_api import TEXTSMS_BATCH_SIZE


class SmsSms(models.Model):
    _inherit = 'sms.sms'

    failure_type = fields.Selection(
        selection_add=[
            ('textsms_invalid_sender', 'Invalid Sender ID'),
            ('textsms_wrong_credentials', 'TextSMS Wrong Credentials'),
        ],
        ondelete={
            'textsms_invalid_sender': 'set unknown',
            'textsms_wrong_credentials': 'set unknown',
        },
    )

    def _get_send_batch_size(self):
        """ TextSMS accepts a limited number of SMS by request. The queue commits after each
        batch: with one request by batch, a crash cannot send again more than one group.

        The queue calls this method on an empty recordset, before fetching the SMS: check
        those that are waiting, as they may belong to any company. """
        batch_size = super()._get_send_batch_size()
        if self:
            has_textsms = any(sms._get_sms_company().sms_provider == 'textsms' for sms in self)
        else:
            has_textsms = self._has_textsms_in_queue()
        return min(TEXTSMS_BATCH_SIZE, batch_size) if has_textsms else batch_size

    def _has_textsms_in_queue(self):
        """ Find waiting SMS of any TextSMS company, see '_get_sms_company'. """
        companies = self.env['res.company'].sudo().with_context(active_test=False).search([('sms_provider', '=', 'textsms')])
        if not companies:
            return False
        no_message_company = Domain('mail_message_id', '=', False) | Domain('mail_message_id.record_company_id', '=', False)
        textsms_domain = (
            Domain('mail_message_id.record_company_id', 'in', companies.ids)
            | (no_message_company & Domain('record_company_id', 'in', companies.ids))
        )
        if self.env.company in companies:
            textsms_domain |= no_message_company & Domain('record_company_id', '=', False)
        return bool(self.sudo().search_count(
            Domain('state', '=', 'outgoing') & Domain('to_delete', '!=', True) & textsms_domain,
            limit=1,
        ))

    def _handle_call_result_hook(self, results):
        """ Store the TextSMS message ID on existing trackers (as SMS will be deleted), and
        plan the first check of the delivery report. """
        message_id_by_uuid = {
            result['uuid']: result['textsms_message_id']
            for result in results if result.get('textsms_message_id')
        }
        for sms in self.filtered(lambda s: s.uuid in message_id_by_uuid and s.sms_tracker_id):
            sms.sms_tracker_id._set_textsms_message(message_id_by_uuid[sms.uuid], sms._get_sms_company())
        super()._handle_call_result_hook(results)
