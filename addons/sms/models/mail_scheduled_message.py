import json

from odoo import _, api, fields, models
from odoo.tools import html2plaintext


class MailScheduledMessage(models.Model):
    _inherit = 'mail.scheduled.message'

    send_method = fields.Selection(
        selection=[
            ('email', 'Email'),
            ('sms', 'SMS'),
        ],
        string="Send Method",
        default='email',
        required=True
    )

    def _post_message_send(self, record):
        self.ensure_one()

        if self.send_method == 'sms':
            return self.env['sms.composer']._action_send_sms_comment_record(
                record=record,
                body=html2plaintext(self.body, include_references=False) if isinstance(self.body, str) else self.body,
                subtype_id=self.env['ir.model.data']._xmlid_to_res_id('mail.mt_note') if self.is_note else False,
                **{k: v for k, v in json.loads(self.notification_parameters or '{}').items() if k in self._sms_notification_parameters_whitelist()},
            )

        return super()._post_message_send(record)

    @api.model
    def _sms_notification_parameters_whitelist(self):
        """ Parameters that can be used when posting the scheduled SMS. """
        return {'number_field', 'sms_numbers'}

    def open_edit_form(self):
        self.ensure_one()

        if self.send_method == 'sms':
            return {
                'name': _('Edit Scheduled SMS'),
                'type': 'ir.actions.act_window',
                'res_model': 'sms.composer',
                'view_mode': 'form',
                'views': [(False, 'form')],
                'target': 'new',
                'context': {
                    'default_mail_scheduled_message_id': self.id,
                    'default_body': html2plaintext(self.body) if isinstance(self.body, str) else self.body,
                    'dialog_size': 'medium',
                },
            }

        return super().open_edit_form()
